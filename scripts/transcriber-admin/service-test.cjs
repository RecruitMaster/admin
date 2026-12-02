'use strict';
/**
 * Budget parsing and REAL PostgreSQL service tests. Import only the compiled, injected
 * service; never admin App/index, ATS, environment files, OpenAI or real recordings.
 * Requires an explicitly supplied disposable local Unix socket below /tmp/:
 * BUDGET_TEST_PG_SOCKET=/tmp/.../socket BUDGET_TEST_PG_PORT=55434 node scripts/transcriber-admin/service-test.cjs
 * Every database object is created in a random schema and only that schema is dropped.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { Client } = require('pg');
const { DataSource } = require('typeorm');
const compiled = process.env.BUDGET_TEST_BUILD_DIR || path.resolve(__dirname, '../../dist/api/transcriber');
const { TranscriberBudgetService, BudgetError } = require(path.join(compiled, 'budget.service.js'));
const { parseBudgetUsd, formatBudgetUsd } = require(path.join(compiled, 'budget-values.js'));
const socket = process.env.BUDGET_TEST_PG_SOCKET;
assert(
    socket && socket.startsWith('/tmp/'),
    'Set BUDGET_TEST_PG_SOCKET to a disposable local /tmp/ Unix socket directory',
);
const dir = fs.statSync(socket);
assert.equal(dir.uid, process.getuid(), 'Test socket directory must belong to the current user');
assert.equal(dir.mode & 0o077, 0, 'Test socket directory must be private');
const connection = {
    host: socket,
    port: Number(process.env.BUDGET_TEST_PG_PORT || 55434),
    database: 'postgres',
    user: process.env.BUDGET_TEST_PG_USER || 'agent',
};
const schema = 'admin_budget_test_' + randomUUID().replaceAll('-', '');
const root = new Client(connection);
const ids = Object.fromEntries(
    ['admin', 'dev', 'recruiter', 'company', 'other', 'blocked', 'deleted', 'candidate'].map((key) => [
        key,
        randomUUID(),
    ]),
);
let db,
    service,
    passed = 0;
const seen = [],
    allSql = [];
const spy = (target) => ({
    query: async (sql, args) => {
        seen.push({ sql, args });
        allSql.push(sql);
        return target.query(sql, args);
    },
});
async function reset() {
    await db.query('TRUNCATE rm_transcriber_limit,rm_transcriber_ledger,"user"');
    await db.query(
        'UPDATE rm_transcriber_config SET schema_version=1,global_monthly_usd_micros=10000000,default_user_monthly_usd_micros=1000000,updated_at=clock_timestamp(),updated_by=NULL',
    );
    for (const [key, role, status, deleted] of [
        ['admin', 8, 2, false],
        ['dev', 7, 2, false],
        ['recruiter', 2, 2, false],
        ['company', 1, 2, false],
        ['other', 2, 2, false],
        ['blocked', 2, 3, false],
        ['deleted', 2, 2, true],
        ['candidate', 4, 2, false],
    ]) {
        await db.query(
            'INSERT INTO "user"(id,role,status,name,surname,email,deleted_at) VALUES($1,$2,$3,$4,\'Test\',$5,$6)',
            [ids[key], role, status, key, key + '@example.invalid', deleted ? new Date() : null],
        );
    }
    await db.query('INSERT INTO rm_transcriber_limit VALUES($1,2500000),($2,7000000)', [ids.recruiter, ids.other]);
    for (const [who, amount, state, offset] of [
        ['recruiter', 100000, 'reserved', false],
        ['company', 200000, 'committed', false],
        ['recruiter', 900000, 'released', false],
        ['recruiter', 800000, 'committed', true],
    ]) {
        await db.query(
            "INSERT INTO rm_transcriber_ledger(id,user_id,month,amount_usd_micros,state) VALUES($1,$2,(date_trunc('month',now() AT TIME ZONE 'UTC') - $3::interval)::date,$4,$5)",
            [randomUUID(), ids[who], offset ? '1 month' : '0 month', amount, state],
        );
    }
    seen.length = 0;
}
async function test(name, run) {
    await reset();
    await run();
    passed++;
    console.log('PASS ' + name);
}
async function reject(promise, status) {
    await assert.rejects(promise, (error) => error instanceof BudgetError && error.status === status);
}
async function getLimit(id) {
    const rows = await db.query('SELECT monthly_usd_micros FROM rm_transcriber_limit WHERE user_id=$1', [id]);
    return rows.length ? Number(rows[0].monthly_usd_micros) : null;
}
async function unchanged(before) {
    assert.deepEqual(await service.getConfig(ids.admin), before);
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
(async () => {
    await root.connect();
    await root.query('CREATE SCHEMA ' + schema);
    db = new DataSource({
        ...connection,
        type: 'postgres',
        entities: [],
        synchronize: false,
        logging: false,
        extra: { options: '-c search_path=' + schema, max: 10 },
    });
    await db.initialize();
    await db.query(`CREATE TABLE "user"(id uuid PRIMARY KEY,role integer,status integer,name text,surname text,email text,deleted_at timestamptz);
      CREATE TABLE rm_transcriber_config(id smallint PRIMARY KEY,schema_version integer NOT NULL,global_monthly_usd_micros bigint NOT NULL,default_user_monthly_usd_micros bigint NOT NULL,updated_at timestamptz NOT NULL DEFAULT now(),updated_by uuid);
      INSERT INTO rm_transcriber_config VALUES(1,1,10000000,1000000,now(),NULL);
      CREATE TABLE rm_transcriber_limit(user_id uuid PRIMARY KEY,monthly_usd_micros bigint NOT NULL CHECK(monthly_usd_micros BETWEEN 0 AND 10000000000));
      CREATE TABLE rm_transcriber_ledger(id uuid PRIMARY KEY,user_id uuid,month date,amount_usd_micros bigint,state varchar(12));`);
    service = new TranscriberBudgetService({
        ...spy(db),
        transaction: (work) => db.transaction((manager) => work(spy(manager))),
    });

    await test('USD parsing is exact integer arithmetic with six decimal places', async () => {
        for (const [value, expected] of [
            ['0', 0],
            ['0.', 0],
            ['1', 1000000],
            ['0.000001', 1],
            ['1,234567', 1234567],
            [' 2.5 ', 2500000],
            ['10000.000000', 10000000000],
        ])
            assert.equal(parseBudgetUsd(value), expected);
        for (const value of [
            '',
            null,
            undefined,
            1,
            [],
            {},
            '-1',
            'NaN',
            'Infinity',
            '1e3',
            '1.0000001',
            '10000.000001',
            '10001',
            '.1',
            '0x10',
        ])
            assert.equal(parseBudgetUsd(value), null);
        assert.equal(formatBudgetUsd(1234567), '1.234567');
        assert.equal(formatBudgetUsd(0), '0');
        assert.equal(formatBudgetUsd(10000000000), '10000');
    });
    await test('configuration reports only nonreleased current-UTC-month spend', async () => {
        const value = await service.getConfig(ids.admin);
        assert.equal(value.globalMonthlyUsdMicros, 10000000);
        assert.equal(value.defaultUserMonthlyUsdMicros, 1000000);
        assert.equal(value.globalUsedUsdMicros, 300000);
        assert.match(value.revision, /^[0-9a-f]{64}$/);
        assert.equal(value.month, new Date().toISOString().slice(0, 7));
        assert.deepEqual(
            Object.keys(value).sort(),
            [
                'revision',
                'globalMonthlyUsdMicros',
                'defaultUserMonthlyUsdMicros',
                'globalUsedUsdMicros',
                'month',
            ].sort(),
        );
    });
    await test('users are active companies/recruiters with exact override, effective and usage values', async () => {
        const users = await service.users(ids.admin, '');
        assert.deepEqual(users.map((u) => u.id).sort(), [ids.recruiter, ids.company, ids.other].sort());
        const recruiter = users.find((u) => u.id === ids.recruiter);
        assert.equal(recruiter.overrideMicros, 2500000);
        assert.equal(recruiter.effectiveLimitUsdMicros, 2500000);
        assert.equal(recruiter.usedUsdMicros, 100000);
        assert.equal(recruiter.email, 'recruiter@example.invalid');
        const company = users.find((u) => u.id === ids.company);
        assert.equal(company.overrideMicros, null);
        assert.equal(company.effectiveLimitUsdMicros, 1000000);
        assert.equal(company.usedUsdMicros, 200000);
    });
    await test('search treats SQL-like input and wildcard characters as literal data and caps results at 50', async () => {
        assert.equal((await service.users(ids.admin, "' OR 1=1 --")).length, 0);
        const literal = randomUUID();
        await db.query("INSERT INTO \"user\" VALUES($1,2,2,'Literal_%User','Test','literal@example.invalid',NULL)", [
            literal,
        ]);
        assert.deepEqual(
            (await service.users(ids.admin, '_%')).map((u) => u.id),
            [literal],
        );
        for (let i = 0; i < 60; i++)
            await db.query('INSERT INTO "user" VALUES($1,2,2,$2,\'Test\',$3,NULL)', [
                randomUUID(),
                'extra' + i,
                'extra' + i + '@example.invalid',
            ]);
        assert.equal((await service.users(ids.admin, '')).length, 50);
    });
    await test('role 7 and ordinary accounts cannot read or write budgets', async () => {
        for (const who of [ids.dev, ids.recruiter, ids.company, ids.candidate]) {
            await reject(service.getConfig(who), 403);
            await reject(service.users(who, ''), 403);
            await reject(service.saveGlobal(who, { revision: '0'.repeat(64), globalUsd: '5', defaultUsd: '0' }), 403);
            await reject(
                service.saveUser(who, { revision: '0'.repeat(64), userId: ids.recruiter, monthlyUsd: '1' }),
                403,
            );
        }
        assert.equal(await getLimit(ids.recruiter), 2500000);
    });
    await test('a revoked, demoted or deleted admin session loses access immediately', async () => {
        for (const update of ['role=7', 'status=3', 'deleted_at=now()']) {
            await db.query('UPDATE "user" SET role=8,status=2,deleted_at=NULL WHERE id=$1', [ids.admin]);
            const config = await service.getConfig(ids.admin);
            await db.query('UPDATE "user" SET ' + update + ' WHERE id=$1', [ids.admin]);
            await reject(service.getConfig(ids.admin), 403);
            await reject(
                service.saveGlobal(ids.admin, { revision: config.revision, globalUsd: '5', defaultUsd: '0' }),
                403,
            );
        }
    });
    await test('global saves preserve all personal overrides and the billing ledger', async () => {
        const before = await service.getConfig(ids.admin),
            ledger = await db.query('SELECT * FROM rm_transcriber_ledger ORDER BY id');
        const result = await service.saveGlobal(ids.admin, {
            revision: before.revision,
            globalUsd: '5',
            defaultUsd: '0',
        });
        assert.equal(result.globalMonthlyUsdMicros, 5000000);
        assert.equal(result.defaultUserMonthlyUsdMicros, 0);
        assert.notEqual(result.revision, before.revision);
        assert.equal(await getLimit(ids.recruiter), 2500000);
        assert.equal(await getLimit(ids.other), 7000000);
        assert.deepEqual(await db.query('SELECT * FROM rm_transcriber_ledger ORDER BY id'), ledger);
        assert.equal(
            (await db.query('SELECT updated_by FROM rm_transcriber_config WHERE id=1'))[0].updated_by,
            ids.admin,
        );
    });
    await test('personal save touches only the target override and preserves the global/default limits', async () => {
        const before = await service.getConfig(ids.admin);
        const result = await service.saveUser(ids.admin, {
            revision: before.revision,
            userId: ids.recruiter,
            monthlyUsd: '1',
        });
        assert.equal(await getLimit(ids.recruiter), 1000000);
        assert.equal(await getLimit(ids.other), 7000000);
        assert.equal(result.globalMonthlyUsdMicros, before.globalMonthlyUsdMicros);
        assert.equal(result.defaultUserMonthlyUsdMicros, before.defaultUserMonthlyUsdMicros);
        assert.notEqual(result.revision, before.revision);
    });
    await test('a zero personal limit disables access while reset removes only that override', async () => {
        let config = await service.getConfig(ids.admin);
        config = await service.saveUser(ids.admin, {
            revision: config.revision,
            userId: ids.recruiter,
            monthlyUsd: '0',
        });
        let user = (await service.users(ids.admin, 'recruiter@')).find((u) => u.id === ids.recruiter);
        assert.equal(user.overrideMicros, 0);
        assert.equal(user.effectiveLimitUsdMicros, 0);
        await service.saveUser(ids.admin, {
            revision: config.revision,
            userId: ids.recruiter,
            monthlyUsd: '',
            reset: '1',
        });
        user = (await service.users(ids.admin, 'recruiter@')).find((u) => u.id === ids.recruiter);
        assert.equal(user.overrideMicros, null);
        assert.equal(user.effectiveLimitUsdMicros, 1000000);
        assert.equal(await getLimit(ids.other), 7000000);
    });
    await test('bad prices and invalid, inactive or deleted targets roll back without any setting changes', async () => {
        const before = await service.getConfig(ids.admin);
        for (const value of ['-1', '10001', '1e3', '1.0000001', null]) {
            await reject(
                service.saveGlobal(ids.admin, { revision: before.revision, globalUsd: value, defaultUsd: '0' }),
                400,
            );
            await unchanged(before);
        }
        for (const who of [ids.blocked, ids.deleted, ids.candidate, randomUUID(), 'bad-id']) {
            await reject(service.saveUser(ids.admin, { revision: before.revision, userId: who, monthlyUsd: '1' }), 400);
            await unchanged(before);
        }
        await reject(
            service.saveUser(ids.admin, {
                revision: before.revision,
                userId: ids.recruiter,
                monthlyUsd: '1',
                reset: '0',
            }),
            400,
        );
        await unchanged(before);
    });
    await test('stale forms are refused and concurrent submissions accept exactly one write', async () => {
        const before = await service.getConfig(ids.admin);
        const results = await Promise.allSettled([
            service.saveGlobal(ids.admin, { revision: before.revision, globalUsd: '5', defaultUsd: '0' }),
            service.saveUser(ids.admin, { revision: before.revision, userId: ids.recruiter, monthlyUsd: '1' }),
        ]);
        assert.equal(results.filter((r) => r.status === 'fulfilled').length, 1);
        const failed = results.find((r) => r.status === 'rejected').reason;
        assert(failed instanceof BudgetError);
        assert.equal(failed.status, 409);
        assert.equal(await getLimit(ids.other), 7000000);
        await reject(
            service.saveGlobal(ids.admin, { revision: before.revision, globalUsd: '100', defaultUsd: '5' }),
            409,
        );
    });
    await test('revision detects external override changes even without a timestamp update', async () => {
        const before = await service.getConfig(ids.admin);
        await db.query('UPDATE rm_transcriber_limit SET monthly_usd_micros=3333333 WHERE user_id=$1', [ids.other]);
        await reject(
            service.saveGlobal(ids.admin, { revision: before.revision, globalUsd: '5', defaultUsd: '0' }),
            409,
        );
        assert.equal(await getLimit(ids.other), 3333333);
    });
    await test('writes wait for the same common config row lock as ATS reservations', async () => {
        const before = await service.getConfig(ids.admin);
        const runner = db.createQueryRunner();
        await runner.connect();
        await runner.startTransaction();
        try {
            await runner.query('SELECT * FROM rm_transcriber_config WHERE id=1 FOR UPDATE');
            let completed = false;
            const saving = service
                .saveUser(ids.admin, { revision: before.revision, userId: ids.recruiter, monthlyUsd: '1' })
                .then((v) => {
                    completed = true;
                    return v;
                });
            await sleep(25);
            assert.equal(completed, false);
            assert.equal(await getLimit(ids.recruiter), 2500000);
            await runner.query(
                "INSERT INTO rm_transcriber_ledger VALUES($1,$2,date_trunc('month',now() AT TIME ZONE 'UTC')::date,10000,'reserved')",
                [randomUUID(), ids.recruiter],
            );
            await runner.commitTransaction();
            const result = await saving;
            assert.equal(result.globalUsedUsdMicros, 310000);
            assert.equal(await getLimit(ids.recruiter), 1000000);
        } finally {
            if (runner.isTransactionActive) await runner.rollbackTransaction();
            await runner.release();
        }
    });
    await test('global config lock is acquired before account checks in every write transaction', async () => {
        const config = await service.getConfig(ids.admin);
        seen.length = 0;
        await service.saveUser(ids.admin, { revision: config.revision, userId: ids.recruiter, monthlyUsd: '1' });
        const lock = seen.findIndex((e) => e.sql.includes('rm_transcriber_config') && e.sql.includes('FOR UPDATE'));
        const auth = seen.findIndex((e) => e.sql.includes('FROM "user"'));
        assert(lock >= 0 && auth > lock);
    });
    await test('unknown schema versions and incompatible column types fail closed with 503', async () => {
        await db.query('UPDATE rm_transcriber_config SET schema_version=2 WHERE id=1');
        await reject(service.getConfig(ids.admin), 503);
        await db.query('UPDATE rm_transcriber_config SET schema_version=1 WHERE id=1');
        await db.query(
            'ALTER TABLE rm_transcriber_limit ALTER COLUMN monthly_usd_micros TYPE numeric USING monthly_usd_micros::numeric',
        );
        await reject(service.getConfig(ids.admin), 503);
        await db.query(
            'ALTER TABLE rm_transcriber_limit ALTER COLUMN monthly_usd_micros TYPE bigint USING monthly_usd_micros::bigint',
        );
    });
    await test('database errors contain only a safe BudgetError, never connection values or raw SQL', async () => {
        const broken = new TranscriberBudgetService({
            query: async () => {
                throw new Error('SECRET DATABASE PASSWORD / SQL / TOKEN');
            },
            transaction: async (work) =>
                work({
                    query: async () => {
                        throw new Error('SECRET DATABASE PASSWORD / SQL / TOKEN');
                    },
                }),
        });
        await assert.rejects(
            broken.getConfig(ids.admin),
            (error) =>
                error instanceof BudgetError &&
                error.status === 503 &&
                !error.message.includes('SECRET') &&
                !('cause' in error),
        );
    });
    for (const sql of allSql)
        assert(
            !/rm_transcriber_recording|\bUPDATE\s+"user"|\bDELETE\s+FROM\s+rm_transcriber_ledger|\bTRUNCATE\b/i.test(
                sql,
            ),
            'The budget service must never touch recordings, roles or the ledger',
        );
    console.log(
        `${passed} admin budget service tests passed (real PostgreSQL; no production data or provider requests).`,
    );
})()
    .catch((error) => {
        console.error(error);
        process.exitCode = 1;
    })
    .finally(async () => {
        if (db?.isInitialized) await db.destroy();
        try {
            await root.query('DROP SCHEMA IF EXISTS ' + schema + ' CASCADE');
        } finally {
            await root.end();
        }
    });
