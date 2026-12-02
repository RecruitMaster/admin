import { createHash } from 'node:crypto';
import { MAX_BUDGET_USD_MICROS, parseBudgetUsd } from './budget-values';

export type BudgetQuery = { query(sql: string, parameters?: any[]): Promise<any> };
export type BudgetDatabase = BudgetQuery & {
    transaction<T>(work: (manager: BudgetQuery) => Promise<T>): Promise<T>;
};
export type TranscriberBudgetConfig = {
    revision: string;
    globalMonthlyUsdMicros: number;
    defaultUserMonthlyUsdMicros: number;
    globalUsedUsdMicros: number;
    month: string;
};
export type TranscriberBudgetUser = {
    id: string;
    name: string;
    surname: string;
    email: string;
    overrideMicros: number | null;
    usedUsdMicros: number;
    effectiveLimitUsdMicros: number;
};
export class BudgetError extends Error {
    constructor(
        readonly status: number,
        message: string,
    ) {
        super(message);
        this.name = 'BudgetError';
    }
}

type ConfigRow = {
    schema_version: number;
    global_monthly_usd_micros: unknown;
    default_user_monthly_usd_micros: unknown;
    revision_stamp: string;
};
type LimitRow = { user_id: string; monthly_usd_micros: unknown };
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SCHEMA_COLUMNS: Record<string, Record<string, string>> = {
    rm_transcriber_config: {
        id: 'smallint',
        schema_version: 'integer',
        global_monthly_usd_micros: 'bigint',
        default_user_monthly_usd_micros: 'bigint',
        updated_at: 'timestamp with time zone',
        updated_by: 'uuid',
    },
    rm_transcriber_limit: { user_id: 'uuid', monthly_usd_micros: 'bigint' },
    rm_transcriber_ledger: { user_id: 'uuid', month: 'date', amount_usd_micros: 'bigint', state: 'character varying' },
};
const UNAVAILABLE = 'Лимиты транскрибатора пока недоступны. Проверьте установку сервиса и повторите позже.';

/** Server-side integration for the existing admin session. Never imports/boots ATS or OpenAI. */
export class TranscriberBudgetService {
    constructor(private readonly db: BudgetDatabase) {}

    private async safe<T>(work: () => Promise<T>): Promise<T> {
        try {
            return await work();
        } catch (error) {
            if (error instanceof BudgetError) throw error;
            throw new BudgetError(503, UNAVAILABLE);
        }
    }
    private id(value: unknown): string {
        if (typeof value !== 'string' || !UUID.test(value))
            throw new BudgetError(400, 'Некорректный идентификатор пользователя');
        return value.toLowerCase();
    }
    private number(value: unknown, maximum = Number.MAX_SAFE_INTEGER): number {
        if ((typeof value !== 'number' && typeof value !== 'string') || !/^\d+$/.test(String(value)))
            throw new BudgetError(503, UNAVAILABLE);
        const amount = Number(value);
        if (!Number.isSafeInteger(amount) || amount < 0 || amount > maximum) throw new BudgetError(503, UNAVAILABLE);
        return amount;
    }
    private amount(value: unknown): number {
        const parsed = parseBudgetUsd(value);
        if (parsed === null)
            throw new BudgetError(400, 'Введите сумму от 0 до 10 000 USD, до шести знаков после запятой');
        return parsed;
    }
    private async authorize(m: BudgetQuery, adminId: string) {
        const rows = await m.query('SELECT id FROM "user" WHERE id=$1 AND role=8 AND status=2 AND deleted_at IS NULL', [
            this.id(adminId),
        ]);
        if (rows.length !== 1)
            throw new BudgetError(403, 'Управление лимитами доступно только действующему администратору');
    }
    private async schema(m: BudgetQuery) {
        const rows = await m.query(
            `SELECT table_name,column_name,data_type FROM information_schema.columns
            WHERE table_schema=current_schema() AND table_name=ANY($1::text[])`,
            [Object.keys(SCHEMA_COLUMNS)],
        );
        for (const [table, columns] of Object.entries(SCHEMA_COLUMNS))
            for (const [column, type] of Object.entries(columns)) {
                if (
                    !rows.some(
                        (row: any) => row.table_name === table && row.column_name === column && row.data_type === type,
                    )
                )
                    throw new BudgetError(503, UNAVAILABLE);
            }
    }
    private async config(m: BudgetQuery, lock: '' | 'update' | 'share' = ''): Promise<ConfigRow> {
        const rows = await m.query(`SELECT schema_version,global_monthly_usd_micros,default_user_monthly_usd_micros,
            extract(epoch FROM updated_at)::text AS revision_stamp FROM rm_transcriber_config WHERE id=1${lock ? ` FOR ${lock.toUpperCase()}` : ''}`);
        if (rows.length !== 1 || rows[0].schema_version !== 1 || typeof rows[0].revision_stamp !== 'string')
            throw new BudgetError(503, UNAVAILABLE);
        this.number(rows[0].global_monthly_usd_micros, MAX_BUDGET_USD_MICROS);
        this.number(rows[0].default_user_monthly_usd_micros, MAX_BUDGET_USD_MICROS);
        return rows[0];
    }
    private async limits(m: BudgetQuery): Promise<LimitRow[]> {
        const rows: LimitRow[] = await m.query(
            'SELECT user_id,monthly_usd_micros FROM rm_transcriber_limit ORDER BY user_id',
        );
        for (const row of rows) {
            if (!UUID.test(row.user_id)) throw new BudgetError(503, UNAVAILABLE);
            this.number(row.monthly_usd_micros, MAX_BUDGET_USD_MICROS);
        }
        return rows;
    }
    private revision(config: ConfigRow, limits: LimitRow[]) {
        return createHash('sha256')
            .update(
                JSON.stringify({
                    schema: config.schema_version,
                    stamp: config.revision_stamp,
                    global: this.number(config.global_monthly_usd_micros),
                    default: this.number(config.default_user_monthly_usd_micros),
                    limits: limits.map((row) => [row.user_id, this.number(row.monthly_usd_micros)]),
                }),
            )
            .digest('hex');
    }
    private checkRevision(value: unknown, config: ConfigRow, limits: LimitRow[]) {
        if (typeof value !== 'string' || !/^[0-9a-f]{64}$/.test(value))
            throw new BudgetError(400, 'Обновите страницу настроек перед сохранением');
        if (value !== this.revision(config, limits))
            throw new BudgetError(409, 'Лимиты уже изменились. Обновите страницу и повторите сохранение');
    }
    private async snapshot(m: BudgetQuery, config: ConfigRow): Promise<TranscriberBudgetConfig> {
        const limits = await this.limits(m);
        const [usage] = await m.query(`SELECT to_char(date_trunc('month',now() AT TIME ZONE 'UTC'),'YYYY-MM') AS month,
            coalesce(sum(amount_usd_micros) FILTER(WHERE state<>'released'),0)::text AS used
            FROM rm_transcriber_ledger WHERE month=date_trunc('month',now() AT TIME ZONE 'UTC')::date`);
        return {
            revision: this.revision(config, limits),
            globalMonthlyUsdMicros: this.number(config.global_monthly_usd_micros),
            defaultUserMonthlyUsdMicros: this.number(config.default_user_monthly_usd_micros),
            globalUsedUsdMicros: this.number(usage.used),
            month: usage.month,
        };
    }

    async getConfig(adminId: string): Promise<TranscriberBudgetConfig> {
        return this.safe(() =>
            this.db.transaction(async (m) => {
                await this.authorize(m, adminId);
                await this.schema(m);
                return this.snapshot(m, await this.config(m, 'share'));
            }),
        );
    }
    async users(adminId: string, q: unknown): Promise<TranscriberBudgetUser[]> {
        return this.safe(() =>
            this.db.transaction(async (m) => {
                await this.authorize(m, adminId);
                await this.schema(m);
                if (typeof q !== 'string' || q.length > 100)
                    throw new BudgetError(400, 'Поиск должен содержать не более 100 символов');
                const config = await this.config(m, 'share');
                const pattern = '%' + q.trim().replace(/[\\%_]/g, '\\$&') + '%';
                const rows = await m.query(
                    `SELECT u.id,u.name,u.surname,u.email,l.monthly_usd_micros AS override,
                coalesce(spend.used,0)::text AS used FROM "user" u
                LEFT JOIN rm_transcriber_limit l ON l.user_id=u.id
                LEFT JOIN (SELECT user_id,sum(amount_usd_micros) AS used FROM rm_transcriber_ledger
                    WHERE month=date_trunc('month',now() AT TIME ZONE 'UTC')::date AND state<>'released' GROUP BY user_id) spend ON spend.user_id=u.id
                WHERE u.role IN(1,2) AND u.status=2 AND u.deleted_at IS NULL
                    AND concat_ws(' ',u.name,u.surname,u.email,u.id::text) ILIKE $1
                ORDER BY u.surname,u.name,u.id LIMIT 50`,
                    [pattern],
                );
                return rows.map((row: any) => {
                    const overrideMicros =
                        row.override == null ? null : this.number(row.override, MAX_BUDGET_USD_MICROS);
                    return {
                        id: row.id,
                        name: row.name ?? '',
                        surname: row.surname ?? '',
                        email: row.email ?? '',
                        overrideMicros,
                        usedUsdMicros: this.number(row.used),
                        effectiveLimitUsdMicros: overrideMicros ?? this.number(config.default_user_monthly_usd_micros),
                    };
                });
            }),
        );
    }
    async saveGlobal(
        adminId: string,
        input: { revision: unknown; globalUsd: unknown; defaultUsd: unknown },
    ): Promise<TranscriberBudgetConfig> {
        return this.safe(() =>
            this.db.transaction(async (m) => {
                await m.query("SET LOCAL lock_timeout='5s'");
                await m.query("SET LOCAL statement_timeout='15s'");
                const config = await this.config(m, 'update');
                await this.authorize(m, adminId);
                await this.schema(m);
                this.checkRevision(input?.revision, config, await this.limits(m));
                const global = this.amount(input?.globalUsd),
                    perUser = this.amount(input?.defaultUsd);
                await m.query(
                    `UPDATE rm_transcriber_config SET global_monthly_usd_micros=$1,default_user_monthly_usd_micros=$2,
                updated_at=clock_timestamp(),updated_by=$3 WHERE id=1`,
                    [global, perUser, this.id(adminId)],
                );
                return this.snapshot(m, await this.config(m));
            }),
        );
    }
    async saveUser(
        adminId: string,
        input: { revision: unknown; userId: unknown; monthlyUsd: unknown; reset?: unknown },
    ): Promise<TranscriberBudgetConfig> {
        return this.safe(() =>
            this.db.transaction(async (m) => {
                await m.query("SET LOCAL lock_timeout='5s'");
                await m.query("SET LOCAL statement_timeout='15s'");
                const config = await this.config(m, 'update');
                await this.authorize(m, adminId);
                await this.schema(m);
                this.checkRevision(input?.revision, config, await this.limits(m));
                const userId = this.id(input?.userId);
                const users = await m.query(
                    'SELECT id FROM "user" WHERE id=$1 AND role IN(1,2) AND status=2 AND deleted_at IS NULL',
                    [userId],
                );
                if (users.length !== 1) throw new BudgetError(400, 'Активный рекрутер или компания не найдены');
                if (input?.reset !== undefined && input.reset !== '1')
                    throw new BudgetError(400, 'Некорректное действие с личным лимитом');
                if (input.reset === '1') await m.query('DELETE FROM rm_transcriber_limit WHERE user_id=$1', [userId]);
                else
                    await m.query(
                        `INSERT INTO rm_transcriber_limit(user_id,monthly_usd_micros) VALUES($1,$2)
                ON CONFLICT(user_id) DO UPDATE SET monthly_usd_micros=excluded.monthly_usd_micros`,
                        [userId, this.amount(input.monthlyUsd)],
                    );
                await m.query(
                    'UPDATE rm_transcriber_config SET updated_at=clock_timestamp(),updated_by=$1 WHERE id=1',
                    [this.id(adminId)],
                );
                return this.snapshot(m, await this.config(m));
            }),
        );
    }
}
