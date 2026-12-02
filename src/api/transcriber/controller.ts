import { randomBytes, timingSafeEqual } from 'node:crypto';
import { Request, Response } from 'express';
import AppDataSource from '@/config/database';
import { BudgetError, TranscriberBudgetService } from './budget.service';
import type { TranscriberBudgetConfig } from './budget.service';
import { formatBudgetUsd, formatCreditBalanceFromUsdMicros, formatCreditsFromUsdMicros, parseCreditsToUsdMicros } from './budget-values';

declare module 'express-session' {
    interface SessionData { transcriberBudgetToken?: string; }
}
const HOME = '/settings/transcriber';
const ORIGIN = 'https://admin.recruitmaster.net';

function text(value: unknown): string {
    if (typeof value !== 'string') throw new BudgetError(400, 'Проверьте поля формы.');
    return value;
}
function creditsAsUsd(value: unknown): string {
    const micros = parseCreditsToUsdMicros(text(value));
    if (micros === null) throw new BudgetError(400,
        'Введите лимит от 0 до 50 000 кредитов с шагом 0,000005.');
    return formatBudgetUsd(micros);
}
function rejectLegacyUsdFields(body: Request['body']): void {
    if (['globalUsd', 'defaultUsd', 'monthlyUsd'].some(key => Object.prototype.hasOwnProperty.call(body ?? {}, key)))
        throw new BudgetError(400, 'Форма устарела. Обновите настройки и введите лимиты в кредитах.');
}
function adminId(req: Request): string {
    if (!req.session.user?.id) throw new BudgetError(403, 'Нет доступа к настройкам транскрибатора.');
    return req.session.user.id;
}

export function checkBudgetCsrf(req: Request): void {
    const expected = req.session.transcriberBudgetToken;
    const supplied = req.body?.csrf;
    const origin = req.get('Origin');
    let sameOrigin = origin === ORIGIN;
    if (!origin) {
        try { sameOrigin = new URL(req.get('Referer') || '').origin === ORIGIN; } catch { /* closed */ }
    }
    if (!sameOrigin || req.get('Sec-Fetch-Site') === 'cross-site' ||
        typeof expected !== 'string' || !/^[a-f0-9]{64}$/.test(expected) ||
        typeof supplied !== 'string' || !/^[a-f0-9]{64}$/.test(supplied) ||
        !timingSafeEqual(Buffer.from(expected), Buffer.from(supplied))) {
        throw new BudgetError(403, 'Форма устарела или запрос пришёл с другого сайта. Откройте настройки заново.');
    }
}

/** Uses the admin session and existing budget tables; never calls OpenAI. */
export class TranscriberBudgetController {
    constructor(private readonly budgets = new TranscriberBudgetService(AppDataSource)) {}

    private headers(res: Response): void {
        res.set('Cache-Control', 'no-store');
        res.set('X-Robots-Tag', 'noindex, nofollow');
        // Helmet defaults to no-referrer, which makes native browser form POSTs
        // send Origin: null. Same-origin preserves our strict CSRF origin check
        // without sending referrer information to external sites.
        res.set('Referrer-Policy', 'same-origin');
    }

    private async render(req: Request, res: Response, failure?: unknown) {
        this.headers(res);
        const q = typeof req.query.q === 'string' ? req.query.q : '';
        let config: TranscriberBudgetConfig | null = null;
        let users: Awaited<ReturnType<TranscriberBudgetService['users']>> = [];
        let error = failure instanceof BudgetError ? failure.message : failure ?
            'Не удалось сохранить лимиты. Откройте настройки заново и проверьте результат.' : '';
        let status = failure instanceof BudgetError ? failure.status : failure ? 503 : 200;
        try {
            config = await this.budgets.getConfig(adminId(req));
            users = await this.budgets.users(adminId(req), q);
        } catch (cause) {
            error = cause instanceof BudgetError ? cause.message :
                'Настройки транскрибатора временно недоступны. Попробуйте позже.';
            status = cause instanceof BudgetError ? cause.status : 503;
            config = null;
            users = [];
        }
        if (!req.session.transcriberBudgetToken) req.session.transcriberBudgetToken = randomBytes(32).toString('hex');
        return res.status(status).render('settings-transcriber', {
            config, users, q, error, saved: !error && req.query.saved === '1',
            csrf: req.session.transcriberBudgetToken, credits: formatCreditsFromUsdMicros,
            creditBalance: formatCreditBalanceFromUsdMicros,
        });
    }

    public page = async (req: Request, res: Response) => this.render(req, res);

    public saveGlobal = async (req: Request, res: Response) => {
        this.headers(res);
        try {
            checkBudgetCsrf(req);
            rejectLegacyUsdFields(req.body);
            await this.budgets.saveGlobal(adminId(req), {
                revision: text(req.body.revision), globalUsd: creditsAsUsd(req.body.globalCredits),
                defaultUsd: creditsAsUsd(req.body.defaultCredits),
            });
            return res.redirect(303, HOME + '?saved=1');
        } catch (error) { return this.render(req, res, error); }
    };

    public saveUser = async (req: Request, res: Response) => {
        this.headers(res);
        try {
            checkBudgetCsrf(req);
            rejectLegacyUsdFields(req.body);
            await this.budgets.saveUser(adminId(req), {
                revision: text(req.body.revision), userId: text(req.body.userId),
                monthlyUsd: req.body.reset === '1' ? '0' : creditsAsUsd(req.body.monthlyCredits),
                ...(req.body.reset === '1' ? { reset: '1' as const } : {}),
            });
            const q = typeof req.body.q === 'string' ? req.body.q.slice(0, 100) : '';
            return res.redirect(303, HOME + '?saved=1&q=' + encodeURIComponent(q));
        } catch (error) { return this.render(req, res, error); }
    };
}
