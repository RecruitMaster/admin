# Admin contact availability filter

Adds “Все / Есть контакты / Нет контактов” to the admin Users search form. A user has contacts when at least one value displayed in the Contacts column is present: phone (also used for opted-in WhatsApp), Telegram username, MAX URL or a public contact email different from the account email. The login email alone and a WhatsApp flag without a number do not qualify. Empty/whitespace values do not qualify; legacy text that is displayed without a link still counts as a saved contact.

The predicate runs in the existing database query before total count and pagination, and combines with text search and role. “Нет контактов” is the exact negation of the same predicate. Filters survive pagination; a new search starts from page 1. Reset clears all search controls.

## Install

Use `scripts/releases/admin-contact-filter-install.txt` with the existing SSH workflow:

```
bash /tmp/admin-contact-filter-install.txt --check
bash /tmp/admin-contact-filter-install.txt --apply
```

This is an incremental installer for the deployed admin with user search. Do not replace the production checkout with this branch: main may not contain other installed releases. The previous contact display installer remains unchanged.

The installer modifies two existing search files and adds one query helper. No migration or database mutation. It builds in isolation, backs up affected source/build, restarts only the existing admin launcher, and restores on publication/restart failure. Source drift stops installation. Enabled background email processing resumes its existing behavior after restart; the installer makes no SMTP calls and does not change mail settings. Backups contain source/build, not a database dump.

## Validation

- TypeScript build on the admin fixture including the contact display release.
- Actual TypeORM SQL generation checked for quoted aliases, parameterized name/role search and contact predicate composition.
- Filter input validation (including duplicate/object inputs), pagination, UI selection/reset and scoped/idempotent patch checks.
- Installer simulations: read-only check, compile failure, restart rollback, success, repeat no-op, backend/SMTP preservation.

No live PostgreSQL query or production deployment was performed during these tests. Production source/launcher checks run again with `--check`.

For local tests, set `ADMIN_SOURCE` to a development admin checkout with dependencies, then:

```
python3 scripts/admin-contact-filter/tests/build-fixture.py
npm --prefix scripts/admin-contact-filter/fixture --ignore-scripts run build
node scripts/admin-contact-filter/tests/filter.cjs
python3 scripts/admin-contact-filter/tests/installer.py
```

Rebuild the release with `python3 scripts/admin-contact-filter/integration/build-installer.py`.
