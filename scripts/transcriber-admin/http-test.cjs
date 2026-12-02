'use strict';
// Synthetic admin sessions and injected budgets only: no application startup, real database or provider calls.
const assert = require('node:assert/strict');
const path = require('node:path');
const express = require('express');
const session = require('express-session');
const { TranscriberBudgetController } = require('../../dist/api/transcriber/controller');
const { transcriberBudgetRouter } = require('../../dist/api/transcriber/route');
const { BudgetError } = require('../../dist/api/transcriber/budget.service');
const { checkSessionAndSetUser } = require('../../dist/api/auth/auth.middleware');

async function main() {
    let reads = 0;
    let saves = [];
    let blocked = false;
    let saveError = null;
    const revision = 'a'.repeat(64);
    const uid = '11111111-1111-4111-8111-111111111111';
    const budgets = {
        async getConfig() {
            reads++;
            if (blocked) throw new BudgetError(403, 'Доступ запрещён');
            return { revision, globalMonthlyUsdMicros: 5000000, defaultUserMonthlyUsdMicros: 0,
                globalUsedUsdMicros: 72000, month: '2026-12-01' };
        },
        async users() {
            reads++;
            return [{ id: uid, name: '<img src=x onerror=alert(1)>', surname: 'Тест',
                email: 'test+<script>@example.invalid', overrideMicros: 1000000,
                usedUsdMicros: 72000, effectiveLimitUsdMicros: 1000000 }];
        },
        async saveGlobal(id, body) { if (saveError) throw saveError; saves.push({ kind: 'global', id, body }); },
        async saveUser(id, body) { if (saveError) throw saveError; saves.push({ kind: 'user', id, body }); },
    };
    const app = express();
    app.set('view engine', 'ejs');
    app.set('views', path.resolve(__dirname, '../../src/views'));
    app.use(express.static(path.resolve(__dirname, '../../public')));
    app.use(express.urlencoded({ extended: false }));
    app.use(session({ secret: 'synthetic-test-session-secret-only', resave: false, saveUninitialized: false }));
    app.get('/test/login', (req, res) => { req.session.user = { id: uid, name: 'Admin', surname: 'Test' }; res.send('ok'); });
    app.use('/settings/transcriber', checkSessionAndSetUser, transcriberBudgetRouter(new TranscriberBudgetController(budgets)));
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
        response = await request('/settings/transcriber/global', { globalUsd: '5' });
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
                    assert.equal(await page.locator('input[name=globalUsd]').inputValue(), '5');
                    assert.equal(await page.locator('input[name=defaultUsd]').inputValue(), '0');
                    assert.equal(await page.locator('input[name=monthlyUsd]').inputValue(), '1');
                    const layout = await page.evaluate(() => ({ viewport: innerWidth,
                        document: document.documentElement.scrollWidth,
                        overflowing: Array.from(document.querySelectorAll('main *')).filter(el => el.getBoundingClientRect().right > innerWidth + 1).map(el => el.tagName + ':' + el.className).slice(0, 8) }));
                    assert.ok(layout.document <= width + 1, 'Horizontal overflow at ' + width + ': ' + JSON.stringify(layout));
                    await page.screenshot({ path: `/tmp/admin-transcriber-${width}.png`, fullPage: true });
                }
                await context.close();
                console.log('Browser checks passed at 1366, 390 and 375px with JavaScript disabled.');
            } finally { await browser.close(); }
        }
        const form = { csrf, revision, globalUsd: '5', defaultUsd: '0' };
        const trusted = { Origin: 'https://admin.recruitmaster.net' };
        for (const [body, headers] of [
            [{ ...form, csrf: '' }, trusted],
            [{ ...form, csrf: 'b'.repeat(64) }, trusted],
            [form, {}],
            [form, { Origin: 'https://attacker.invalid' }],
            [form, { ...trusted, 'Sec-Fetch-Site': 'cross-site' }],
        ]) {
            response = await request('/settings/transcriber/global', body, headers);
            assert.equal(response.status, 403);
            assert.equal(saves.length, 0);
        }
        response = await request('/settings/transcriber/global', form, trusted);
        assert.equal(response.status, 303);
        assert.equal(response.headers.get('location'), '/settings/transcriber?saved=1');
        assert.deepEqual(saves[0], { kind: 'global', id: uid,
            body: { revision, globalUsd: '5', defaultUsd: '0' } });
        response = await request('/settings/transcriber/user', {
            csrf, revision, userId: uid, monthlyUsd: '0', reset: '1', q: search,
        }, trusted);
        assert.equal(response.status, 303);
        assert.equal(response.headers.get('location'), '/settings/transcriber?saved=1&q=' + encodeURIComponent(search));
        assert.deepEqual(saves[1], { kind: 'user', id: uid, body: { revision, userId: uid, monthlyUsd: '0', reset: '1' } });
        const duplicate = new URLSearchParams(form);
        duplicate.append('revision', revision);
        response = await request('/settings/transcriber/global', duplicate, trusted);
        assert.equal(response.status, 400);
        assert.equal(saves.length, 2);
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
        assert.ok(!forbidden.includes('name="globalUsd"'));
        assert.equal(saves.length, 2);
        console.log('HTTP integration passed: session guard, escaped output, CSRF/origin rejection, scoped forms, stale conflicts and safe failures.');
    } finally { await new Promise(resolve => server.close(resolve)); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
