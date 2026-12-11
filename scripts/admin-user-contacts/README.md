# Admin user contacts

Adds a Contacts column immediately after account Email in the admin Users table, plus the same contact block (with account Email) above the recruiter-card tabs.

Reads the user's saved phone, WhatsApp flag, Telegram username, MAX URL and distinct public contact email. Contacts remain visible to authorized admins even when the public recruiter profile is hidden. Missing contacts are not invented; legacy malformed values are escaped text without an active link. WhatsApp is shown only when explicitly selected for that phone.

## Installation

Download `scripts/releases/admin-user-contacts-install.txt` and use the existing SSH deployment workflow. The installer expects the deployed admin with the recruiter activity/card route. GitHub main does not contain every prior production installer; do not replace the deployed checkout with this branch.

```
bash /tmp/admin-user-contacts-install.txt --check
bash /tmp/admin-user-contacts-install.txt --apply
```

`--check` performs read-only source/launcher/health checks. `--apply` stages and compiles against the installed sources, backs up the six affected source files and previous build, and restarts only the existing admin PM2 process with its current launcher/environment. Compile failure leaves the deployment untouched; publication/restart failure restores source/build and the launcher. A repeated successful install is a no-op. Unknown source anchors or modified contact modules stop installation instead of overwriting them.

No migration, contact mutation, SMTP call, email configuration change or backend/frontend restart is performed by the installer. The already enabled admin background worker continues its ordinary operation after restart. The backup is source/build only, not a database backup.

## Implementation

- One parameterized SELECT for the current Users page, no per-user contact queries.
- One parameterized SELECT on the already authorized recruiter-card route.
- Explicit contact field selection; optional column lookup tolerates a missing MAX column.
- Shared escaped EJS partial and allowlisted phone/Telegram/MAX links.
- Existing email buttons, search, pagination, account status editing, card tabs and email history remain in place.
- No new endpoint or dependency.

`payload/` contains the reviewable new files. `integration/patch.py` contains only scoped additions to existing controllers/views. `integration/build-installer.py` rebuilds the self-contained release from payload, runtime and main files.

## Verification

Verified on the available admin checkout: TypeScript build and EJS list/card rendering. Tests cover WhatsApp opt-in, empty fields, distinct public email, safe links, HTML escaping and one-query page loading. Scoped integration also passed against reconstructed cumulative card/controller sources with candidate origin, lifecycle, email readiness, drafts, SMTP diagnostics, tabs, KPI and onboarding labels.

Installer simulation verified read-only check, compile failure, restart rollback, successful installation, repeat no-op, and preservation of backend/SMTP settings. No live database or real SMTP messages were used. Production contents are checked again by `--check` before publication.

After installation, refresh admin with Ctrl+F5. Open Users, find an account with saved messengers, and compare the Contacts column and recruiter card with its CRM profile. Empty accounts should show “Контакты не указаны”.

To run the tests against a local admin source checkout with dependencies:

```
export ADMIN_SOURCE=/path/to/admin
python3 scripts/admin-user-contacts/tests/build-fixture.py
npm --prefix scripts/admin-user-contacts/fixture --ignore-scripts run build
node scripts/admin-user-contacts/tests/contacts.cjs
python3 scripts/admin-user-contacts/tests/installer.py
```

The test fixture is a local copy; use a development machine for these commands.
