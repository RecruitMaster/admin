# Transcriber budgets in RM admin

Adds **AI-транскрибатор** to the existing sidebar and serves `/settings/transcriber` in `admin.recruitmaster.net`. It uses the existing admin session and database, with a fresh active role-8 check for each read/write. No ATS token is put in the browser. The screen manages the existing transcriber configuration rather than creating another set of budgets.

Installing the section does not change limits, users, recordings, the billing ledger, OAuth/API keys, or the ATS backend. Administrators save budget values explicitly in the form. The OpenAI integration is never called by the installer.

## v2 browser form hotfix

v2 sets `Referrer-Policy: same-origin` only on this section's responses. This allows native browser forms to satisfy the existing strict origin and CSRF checks even when the application-wide Helmet policy is `no-referrer`. Authorization, CSRF validation and budget persistence remain unchanged.

The updater accepts only the exact v1 controller from commit `21598d789f3a12bb9819b40b7de970ee8d0a3a37` (SHA-256 `40f36b3b896cd49e98e413cafa412989c1b73102b6f14bd916e710e13b139e4b`) or identical v2 contents. Unknown modified controllers and all other conflicting files are refused. The original v1 installer artifact remains unchanged.

## Install from Windows PowerShell

Download the pinned `scripts/releases/transcriber-admin-install-v2.txt` from GitHub with **Download raw** in the signed-in browser. Then run:

```powershell
$installer = "$env:USERPROFILE\Downloads\transcriber-admin-install-v2.txt"
scp $installer root@89.108.113.137:/tmp/rm-transcriber-admin-v2.sh
if ($LASTEXITCODE -ne 0) { throw 'Не удалось загрузить файл' }
ssh root@89.108.113.137 "bash /tmp/rm-transcriber-admin-v2.sh"
if ($LASTEXITCODE -ne 0) { throw 'Установка остановлена: смотри сообщение выше' }
```

Open `https://admin.recruitmaster.net/settings/transcriber` and sign in with the existing administrator account. No role changes are made by this release. A recruiter account cannot manage budgets.

For compatibility checks without publication/restarts, use `bash /tmp/rm-transcriber-admin-v2.sh --check` on the server.

## Scope and compatibility

The installer finds exactly one existing online root-run PM2 Express/EJS/TypeORM admin process. It uses only installed build dependencies; there are no package downloads or schema migrations. It stages the current live `src`, preserving independently installed SEO/vacancy/session/privacy work. An embedded TypeScript parser adds one guarded route mount before the general settings mount. EJS validation inserts one sidebar link while retaining every existing entry. Unknown or ambiguous routes and conflicting new-file contents stop before publication.

The current source tree and process identity are checked again after staging. A 0700 backup `.before-admin-transcriber-*` beside the admin directory retains modified sources, a manifest of new files and the prior `dist`. Only the identified admin process restarts. Health checks confirm the login page works and the new page redirects unauthenticated visits to login or returns 403. Failure restores the prior sources/build and restarts that same admin process.

The backup contains private operational source and should remain protected. Rollback of this admin release does not roll back budget changes subsequently saved by an administrator.

## Verification

```bash
npm run build
python3 scripts/transcriber-admin/installer-test.py
node scripts/transcriber-admin/http-test.cjs
BUDGET_TEST_PG_SOCKET=/tmp/disposable-private-pg/socket BUDGET_TEST_PG_PORT=55434 node scripts/transcriber-admin/service-test.cjs
python3 scripts/transcriber-admin/build.py
bash -n scripts/releases/transcriber-admin-install-v2.txt
```

The installer suite exercises source preservation across combined SEO/vacancy installs, renamed/minified router identifiers, duplicate/unprotected-route rejection, sidebar balance, idempotence, check-only mode, scoped publication, rollback after restart failure, concurrent source edits and new-file collision rejection, exact v1-controller upgrade and v2 idempotence. The service suite uses isolated test data only; it must never be pointed at production.

The PostgreSQL suite requires a separately started disposable local cluster with a private Unix socket directory under `/tmp` owned by the current user. It refuses normal production connection settings, creates a random schema and removes that schema after the tests. The HTTP suite injects synthetic sessions and budget data without connecting to a database. Optional `http-test.cjs --browser` checks desktop/mobile forms with Chromium; set `PLAYWRIGHT_MODULE` to the local Playwright module if needed.
