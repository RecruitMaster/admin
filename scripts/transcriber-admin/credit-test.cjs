'use strict';
// Synthetic admin sessions and injected budgets only: no application startup, real database or provider calls.
const assert = require('node:assert/strict');
const path = require('node:path');
const express = require('express');
const session = require('express-session');
const helmet = require('helmet');
// Keep even database configuration/environment loading outside this offline test.
const databaseModule = require.resolve('../../dist/config/database');
require.cache[databaseModule] = { id: databaseModule, filename: databaseModule, loaded: true,
    exports: { __esModule: true, default: {} } };
const { TranscriberBudgetController } = require('../../dist/api/transcriber/controller');
const { transcriberBudgetRouter } = require('../../dist/api/transcriber/route');
const { BudgetError, TranscriberBudgetService } = require('../../dist/api/transcriber/budget.service');
const { formatBudgetUsd, parseBudgetUsd, formatCreditBalanceFromUsdMicros, formatCreditsFromUsdMicros, parseCreditsToUsdMicros } =
    require('../../dist/api/transcriber/budget-values');
const { checkSessionAndSetUser } = require('../../dist/api/auth/auth.middleware');

function testConversions() {
    assert.equal(formatCreditsFromUsdMicros(1000000), '5');
    assert.equal(parseCreditsToUsdMicros('25'), 5000000);
    assert.equal(formatBudgetUsd(parseCreditsToUsdMicros('25')), '5');
    assert.equal(parseCreditsToUsdMicros('0.000005'), 1);
    assert.equal(parseCreditsToUsdMicros('25.000005'), 5000001);
    assert.equal(parseCreditsToUsdMicros(' 12,345675 '), 2469135);
    assert.equal(parseCreditsToUsdMicros('50000'), 10000000000);
    assert.equal(formatCreditsFromUsdMicros(10000000000), '50000');
    assert.equal(formatCreditsFromUsdMicros(Number.MAX_SAFE_INTEGER), '45035996273.704955');
    assert.equal(formatCreditBalanceFromUsdMicros(995000), '5', '4.975 credits round to 5');
    assert.equal(formatCreditBalanceFromUsdMicros(988000), '4.9', '4.94 credits round to 4.9');
    assert.equal(formatCreditBalanceFromUsdMicros(989999), '4.9', '4.949995 credits stay below the midpoint');
    assert.equal(formatCreditBalanceFromUsdMicros(990000), '5', '4.95 credits round up');
    assert.equal(formatCreditBalanceFromUsdMicros(9999), '0');
    assert.equal(formatCreditBalanceFromUsdMicros(10000), '0.1');
    assert.equal(formatCreditBalanceFromUsdMicros(0), '0');
    assert.equal(formatCreditBalanceFromUsdMicros(Number.MAX_SAFE_INTEGER), '45035996273.7');
    for (const value of [undefined, null, [], ['25'], 25, '', '-1', '+1', '1e2', 'NaN',
        '0.000001', '0.000006', '25.0000000', '50000.000005', '50001', '100000']) {
        assert.equal(parseCreditsToUsdMicros(value), null, 'Invalid credit amount: ' + JSON.stringify(value));
    }
    for (const micros of [0, 1, 2, 99999, 72000, 123456, 999999, 1000000, 1234567, 9999999999, 10000000000]) {
        assert.equal(parseCreditsToUsdMicros(formatCreditsFromUsdMicros(micros)), micros);
        assert.equal(parseBudgetUsd(formatBudgetUsd(micros)), micros, 'Existing USD service parsing is unchanged');
    }
    for (const value of [-1, 0.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
        assert.equal(formatCreditsFromUsdMicros(value), '—');
        assert.equal(formatCreditBalanceFromUsdMicros(value), '—');
    }
    console.log('Exact credit conversion passed: purchasing power, fractions, safe large usage and invalid precision.');
}

async function main() {
    testConversions();
    let reads = 0;
    let saves = [];
    let blocked = false;
    let saveError = null;
    const revision = 'a'.repeat(64);
    const uid = '11111111-1111-4111-8111-111111111111';
    let amounts = { globalMonthlyUsdMicros: 5000000, defaultUserMonthlyUsdMicros: 0,
        globalUsedUsdMicros: 72000, personalLimitUsdMicros: 1000000 };
    const budgets = {
        async getConfig() {
            reads++;
            if (blocked) throw new BudgetError(403, 'Доступ запрещён');
            return { revision, ...amounts, month: '2026-12-01' };
        },
        async users() {
            reads++;
            return [{ id: uid, name: '<img src=x onerror=alert(1)>', surname: 'Тест',
                email: 'test+<script>@example.invalid', overrideMicros: amounts.personalLimitUsdMicros,
                usedUsdMicros: 72000, effectiveLimitUsdMicros: amounts.personalLimitUsdMicros }];
        },
        async saveGlobal(id, body) { if (saveError) throw saveError; saves.push({ kind: 'global', id, body }); },
        async saveUser(id, body) { if (saveError) throw saveError; saves.push({ kind: 'user', id, body }); },
    };
    const app = express();
    app.set('view engine', 'ejs');
    app.set('views', path.resolve(__dirname, '../../src/views'));
    app.use(express.static(path.resolve(__dirname, '../../public')));
    app.use(express.urlencoded({ extended: false }));
    // Match App.ts: native POST Origin depends on the document's Referrer-Policy.
    app.use(helmet({ contentSecurityPolicy: { directives: {
        ...helmet.contentSecurityPolicy.getDefaultDirectives(),
        'script-src': ["'self'", "'unsafe-inline'", 'example.com'],
        'img-src': ["'self'", 'data:', 'https://lk.recruitmaster.net'],
    } } }));
    app.use(session({ secret: 'synthetic-test-session-secret-only', resave: false, saveUninitialized: false }));
    app.get('/test/login', (req, res) => { req.session.user = { id: uid, name: 'Admin', surname: 'Test' }; res.send('ok'); });
    app.use('/settings/transcriber', checkSessionAndSetUser, transcriberBudgetRouter(new TranscriberBudgetController(budgets)));
    let deniedWrites = 0;
    const nonOwner = new TranscriberBudgetService({
        query: async () => { throw new Error('Only injected transactions are allowed'); },
        transaction: async work => work({ query: async (sql) => {
            if (/^\s*(?:UPDATE|INSERT|DELETE)\s/.test(sql)) deniedWrites++;
            if (sql.includes('FROM rm_transcriber_config WHERE id=1')) return [{ schema_version: 1,
                global_monthly_usd_micros: '5000000', default_user_monthly_usd_micros: '0', revision_stamp: '1' }];
            if (sql.includes('FROM "user"')) {
                assert.ok(sql.includes('role=8 AND status=2 AND deleted_at IS NULL'));
                return [];
            }
            if (sql.startsWith('SET LOCAL')) return [];
            throw new Error('Unexpected query in denied-owner fixture');
        } }),
    });
    app.use('/test/non-owner', checkSessionAndSetUser,
        transcriberBudgetRouter(new TranscriberBudgetController(nonOwner)));
    const server = await new Promise(resolve => { const server = app.listen(0, '127.0.0.1', () => resolve(server)); });
    const base = `http://127.0.0.1:${server.address().port}`;
    let cookie = '';
    async function request(url = '/settings/transcriber', body, headers = {}) {
        return fetch(base + url, { method: body ? 'POST' : 'GET', redirect: 'manual',
            headers: { Accept: 'text/html', ...(cookie ? { Cookie: cookie } : {}),
                ...(body ? { 'Content-Type': 'application/x-www-form-urlencoded' } : {}), ...headers },
            ...(body ? { body: body instanceof URLSearchParams ? body : new URLSearchParams(body) } : {}) });
    }
    try {
        let response = await request();
        assert.equal(response.status, 302);
        assert.equal(response.headers.get('location'), '/auth/login');
        assert.equal(reads, 0);
        response = await request('/settings/transcriber/global', { globalCredits: '25' });
        assert.equal(response.status, 403);
        assert.equal(reads, 0);
        response = await request('/test/login');
        cookie = response.headers.get('set-cookie').split(';')[0];
        const search = '"><script>alert(2)</script>';
        response = await request('/settings/transcriber?q=' + encodeURIComponent(search));
        const html = await response.text();
        assert.equal(response.status, 200);
        assert.equal(response.headers.get('cache-control'), 'no-store');
        assert.equal(response.headers.get('x-robots-tag'), 'noindex, nofollow');
        assert.equal(response.headers.get('referrer-policy'), 'same-origin');
        assert.ok(html.includes('name="globalCredits"'));
        assert.ok(html.includes('name="defaultCredits"'));
        assert.ok(html.includes('name="monthlyCredits"'));
        assert.ok(/name="globalCredits"[^>]*value="25"/.test(html));
        assert.ok(/name="defaultCredits"[^>]*value="0"/.test(html));
        assert.ok(/name="monthlyCredits"[^>]*value="5"/.test(html));
        assert.ok(html.includes('0.4 кредитов'));
        assert.ok(html.includes('24.6 кредитов'));
        assert.ok(html.includes('4.6 кредитов'));
        assert.ok(!/\d+\.\d{2,}\s+кредитов/.test(html));
        assert.ok(html.includes('календарный месяц по UTC'));
        assert.ok(html.includes('Ноль запрещает новые расшифровки'));
        const settingsContent = html.match(/<main\b[^>]*>([\s\S]*?)<\/main>/)[1];
        assert.ok(!/\bUSD\b|\$|OpenAI|name="(?:globalUsd|defaultUsd|monthlyUsd)"/.test(settingsContent));
        assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'));
        assert.ok(!html.includes('<script>alert(2)</script>'));
        assert.ok(!html.includes('test+<script>@'));
        assert.ok(html.includes('Вернуть по умолчанию'));
        const csrf = html.match(/name="csrf" value="([a-f0-9]{64})"/)[1];
        if (process.argv.includes('--browser')) {
            const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '/workspace/work/WEB_ATS/node_modules/playwright');
            const browser = await chromium.launch({ executablePath: '/usr/bin/chromium', headless: true, args: ['--no-sandbox'] });
            try {
                const context = await browser.newContext({ javaScriptEnabled: false });
                const split = cookie.indexOf('=');
                await context.addCookies([{ name: cookie.slice(0, split), value: cookie.slice(split + 1), url: base }]);
                const page = await context.newPage();
                for (const width of [1366, 390, 375]) {
                    await page.setViewportSize({ width, height: 950 });
                    await page.goto(base + '/settings/transcriber', { waitUntil: 'networkidle' });
                    assert.equal(await page.locator('h1').textContent(), 'AI-транскрибатор');
                    assert.equal(await page.locator('input[name=globalCredits]').inputValue(), '25');
                    assert.equal(await page.locator('input[name=defaultCredits]').inputValue(), '0');
                    assert.equal(await page.locator('input[name=monthlyCredits]').inputValue(), '5');
                    assert.ok(!(await page.locator('main').innerText()).match(/\d+\.\d{2,}\s+кредитов/));
                    const layout = await page.evaluate(() => ({ viewport: innerWidth,
                        document: document.documentElement.scrollWidth,
                        overflowing: Array.from(document.querySelectorAll('main *')).filter(el => el.getBoundingClientRect().right > innerWidth + 1).map(el => el.tagName + ':' + el.className).slice(0, 8) }));
                    assert.ok(layout.document <= width + 1, 'Horizontal overflow at ' + width + ': ' + JSON.stringify(layout));
                    await page.screenshot({ path: `/tmp/admin-transcriber-credits-${width}.png`, fullPage: true });
                }
                await context.close();
                console.log('Browser checks passed at 1366, 390 and 375px with JavaScript disabled.');
                // A temporary self-signed HTTPS fixture reproduces the real document origin,
                // native redirect chain and Helmet headers. Chromium resolves only this hostname
                // to the loopback test server; no request reaches the real admin or any provider.
                const fs = require('node:fs');
                const os = require('node:os');
                const https = require('node:https');
                const { execFileSync } = require('node:child_process');
                const certdir = fs.mkdtempSync(path.join(os.tmpdir(), 'admin-budget-test-tls-'));
                let secureServer;
                let nativeBrowser;
                try {
                    execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                        '-keyout', certdir + '/key', '-out', certdir + '/cert',
                        '-subj', '/CN=admin.recruitmaster.net', '-days', '1'], { stdio: 'ignore' });
                    secureServer = https.createServer({ key: fs.readFileSync(certdir + '/key'),
                        cert: fs.readFileSync(certdir + '/cert') }, app);
                    await new Promise(resolve => secureServer.listen(0, '127.0.0.1', resolve));
                    nativeBrowser = await chromium.launch({ executablePath: '/usr/bin/chromium', headless: true,
                        args: ['--no-sandbox', '--no-proxy-server',
                            '--host-resolver-rules=MAP admin.recruitmaster.net 127.0.0.1:' + secureServer.address().port] });
                    const native = await nativeBrowser.newContext({ javaScriptEnabled: true, ignoreHTTPSErrors: true });
                    const posts = [];
                    native.on('request', outgoing => {
                        if (outgoing.method() === 'POST') posts.push({ origin: outgoing.headers().origin,
                            referer: outgoing.headers().referer });
                    });
                    await native.route('**/*', route => new URL(route.request().url()).origin ===
                        'https://admin.recruitmaster.net' ? route.continue() : route.abort());
                const formPage = await native.newPage();
                await formPage.goto('https://admin.recruitmaster.net/test/login');
                const settingsReply = await formPage.goto('https://admin.recruitmaster.net/settings/transcriber');
                assert.equal(settingsReply.headers()['referrer-policy'], 'same-origin');
                await formPage.getByLabel('Общий лимит, кредитов в месяц', { exact: true }).fill('30');
                await Promise.all([
                    formPage.waitForURL('https://admin.recruitmaster.net/settings/transcriber?saved=1'),
                    formPage.getByRole('button', { name: 'Сохранить общие лимиты', exact: true }).click(),
                ]);
                assert.equal(saves.length, 1);
                assert.equal(saves[0].body.globalUsd, '6');
                assert.ok(await formPage.getByRole('status').isVisible());
                await formPage.getByLabel('Индивидуальный лимит, кредитов в месяц', { exact: true }).fill('10');
                await Promise.all([
                    formPage.waitForResponse(reply => reply.request().method() === 'POST' && reply.url().endsWith('/user')),
                    formPage.getByRole('button', { name: 'Сохранить лимит', exact: true }).click(),
                ]);
                await formPage.waitForLoadState('networkidle');
                assert.equal(saves.length, 2);
                assert.equal(saves[1].body.monthlyUsd, '2');
                await Promise.all([
                    formPage.waitForResponse(reply => reply.request().method() === 'POST' && reply.url().endsWith('/user')),
                    formPage.getByRole('button', { name: 'Вернуть по умолчанию', exact: true }).click(),
                ]);
                await formPage.waitForLoadState('networkidle');
                assert.equal(saves.length, 3);
                assert.equal(saves[2].body.reset, '1');
                assert.equal(saves[2].body.monthlyUsd, '0');
                assert.equal(posts.length, 3);
                for (const post of posts) {
                    assert.equal(post.origin, 'https://admin.recruitmaster.net');
                    assert.ok(post.referer.startsWith('https://admin.recruitmaster.net/settings/transcriber'));
                }
                    await native.close();
                    saves = [];
                    console.log('Native HTTPS browser forms passed with Helmet and JavaScript enabled: global save, user save and reset.');
                } finally {
                    if (nativeBrowser) await nativeBrowser.close();
                    if (secureServer) await new Promise(resolve => secureServer.close(resolve));
                    fs.rmSync(certdir, { recursive: true, force: true });
                }
            } finally { await browser.close(); }
        }
        const form = { csrf, revision, globalCredits: '25.000005', defaultCredits: '0.000005' };
        const trusted = { Origin: 'https://admin.recruitmaster.net' };
        for (const [body, headers] of [
            [{ ...form, csrf: '' }, trusted],
            [{ ...form, csrf: 'b'.repeat(64) }, trusted],
            [form, {}],
            [form, { Origin: 'null' }],
            [form, { Origin: 'https://attacker.invalid' }],
            [form, { ...trusted, 'Sec-Fetch-Site': 'cross-site' }],
        ]) {
            response = await request('/settings/transcriber/global', body, headers);
            assert.equal(response.status, 403);
            assert.equal(saves.length, 0);
        }
        for (const body of [
            { csrf, revision, globalUsd: '5', defaultUsd: '0' },
            { ...form, globalUsd: '5' },
            { ...form, defaultUsd: '0' },
            { ...form, monthlyUsd: '1' },
            { ...form, globalCredits: '0.000001' },
            { ...form, defaultCredits: '50000.000005' },
        ]) {
            response = await request('/settings/transcriber/global', body, trusted);
            assert.equal(response.status, 400);
            assert.equal(saves.length, 0);
            assert.ok((await response.text()).includes('Обновить настройки'));
        }
        const userForm = { csrf, revision, userId: uid, monthlyCredits: '12.345675' };
        for (const body of [
            { csrf, revision, userId: uid, monthlyUsd: '1' },
            { ...userForm, monthlyUsd: '1' },
            { ...userForm, monthlyUsd: '1', reset: '1' },
            { ...userForm, globalUsd: '5' },
            { ...userForm, monthlyCredits: '0.000001' },
        ]) {
            response = await request('/settings/transcriber/user', body, trusted);
            assert.equal(response.status, 400);
            assert.equal(saves.length, 0);
        }
        response = await request('/test/non-owner');
        assert.equal(response.status, 403);
        response = await request('/test/non-owner/global', form, trusted);
        assert.equal(response.status, 403);
        response = await request('/test/non-owner/user', userForm, trusted);
        assert.equal(response.status, 403);
        assert.equal(deniedWrites, 0);
        response = await request('/settings/transcriber/global', form, trusted);
        assert.equal(response.status, 303);
        assert.equal(response.headers.get('location'), '/settings/transcriber?saved=1');
        assert.deepEqual(saves[0], { kind: 'global', id: uid,
            body: { revision, globalUsd: '5.000001', defaultUsd: '0.000001' } });
        response = await request('/settings/transcriber/user', userForm, trusted);
        assert.equal(response.status, 303);
        assert.deepEqual(saves[1], { kind: 'user', id: uid,
            body: { revision, userId: uid, monthlyUsd: '2.469135' } });
        response = await request('/settings/transcriber/user', {
            csrf, revision, userId: uid, monthlyCredits: 'invalid and ignored for reset', reset: '1', q: search,
        }, trusted);
        assert.equal(response.status, 303);
        assert.equal(response.headers.get('location'), '/settings/transcriber?saved=1&q=' + encodeURIComponent(search));
        assert.deepEqual(saves[2], { kind: 'user', id: uid, body: { revision, userId: uid, monthlyUsd: '0', reset: '1' } });
        response = await request('/settings/transcriber/user', { csrf, revision, userId: uid, reset: '1' }, trusted);
        assert.equal(response.status, 303);
        assert.equal(saves[3].body.monthlyUsd, '0');
        const duplicate = new URLSearchParams(form);
        duplicate.append('revision', revision);
        response = await request('/settings/transcriber/global', duplicate, trusted);
        assert.equal(response.status, 400);
        assert.equal(saves.length, 4);
        const duplicateCredits = new URLSearchParams(form);
        duplicateCredits.append('globalCredits', '25');
        response = await request('/settings/transcriber/global', duplicateCredits, trusted);
        assert.equal(response.status, 400);
        assert.equal(saves.length, 4);
        saveError = new BudgetError(409, 'Настройки изменились. Обновите страницу.');
        response = await request('/settings/transcriber/global?saved=1', form, trusted);
        const stale = await response.text();
        assert.equal(response.status, 409);
        assert.ok(stale.includes('Настройки изменились'));
        assert.ok(!stale.includes('Лимиты сохранены.'));
        saveError = new Error('database password=secret: DO NOT PRINT');
        response = await request('/settings/transcriber/global', form, trusted);
        assert.equal(response.status, 503);
        assert.ok(!(await response.text()).includes('DO NOT PRINT'));
        blocked = true;
        response = await request();
        assert.equal(response.status, 403);
        const forbidden = await response.text();
        assert.ok(forbidden.includes('Доступ запрещён'));
        assert.ok(!forbidden.includes('name="globalCredits"'));
        assert.equal(saves.length, 4);
        blocked = false;
        saveError = null;
        amounts = { globalMonthlyUsdMicros: 995000, defaultUserMonthlyUsdMicros: 988000,
            globalUsedUsdMicros: 1000, personalLimitUsdMicros: 987654 };
        response = await request();
        assert.equal(response.status, 200);
        const preciseHtml = await response.text();
        const inputValue = name => preciseHtml.match(new RegExp(`name="${name}"[^>]*value="([^"]*)"`))[1];
        assert.equal(inputValue('globalCredits'), '4.975');
        assert.equal(inputValue('defaultCredits'), '4.94');
        assert.equal(inputValue('monthlyCredits'), '4.93827');
        assert.ok(preciseHtml.includes('<strong>5 кредитов</strong>'));
        assert.ok(preciseHtml.includes('<strong>4.9 кредитов</strong>'));
        assert.ok(!/\d+\.\d{2,}\s+кредитов/.test(preciseHtml));
        response = await request('/settings/transcriber/global', {
            csrf: inputValue('csrf'), revision: inputValue('revision'),
            globalCredits: inputValue('globalCredits'), defaultCredits: inputValue('defaultCredits'),
        }, trusted);
        assert.equal(response.status, 303);
        assert.equal(parseBudgetUsd(saves[4].body.globalUsd), amounts.globalMonthlyUsdMicros);
        assert.equal(parseBudgetUsd(saves[4].body.defaultUsd), amounts.defaultUserMonthlyUsdMicros);
        response = await request('/settings/transcriber/user', {
            csrf: inputValue('csrf'), revision: inputValue('revision'),
            userId: inputValue('userId'), monthlyCredits: inputValue('monthlyCredits'),
        }, trusted);
        assert.equal(response.status, 303);
        assert.equal(parseBudgetUsd(saves[5].body.monthlyUsd), amounts.personalLimitUsdMicros);
        console.log('Rounded balances passed: one decimal in read-only amounts; untouched global/default/personal forms preserve exact USD budgets.');
        console.log('Credit HTTP integration passed: exact USD storage, legacy-form rejection without writes, reset, role-8 guard, CSRF/origin, escaped output, stale conflicts and safe failures.');
    } finally { await new Promise(resolve => server.close(resolve)); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
