"""Produce a single offline shell installer from reviewed dashboard sources."""
from pathlib import Path

root = Path(__file__).resolve().parents[2]
folder = Path(__file__).parent
names = [
    'src/api/index.ts', 'src/views/partials/sidebar.ejs',
    'src/api/transcriber/budget.service.ts', 'src/api/transcriber/budget-values.ts',
    'src/api/transcriber/controller.ts', 'src/api/transcriber/route.ts',
    'src/views/settings-transcriber.ejs',
]
payload = {name: ('integration' if name in names[:2] else (root/name).read_text()) for name in names}
source = (folder/'installer.py').read_text().replace('PAYLOAD = {}', 'PAYLOAD = ' + repr(payload), 1)
header = '''#!/usr/bin/env bash
set -euo pipefail
umask 077
for init in "${NVM_DIR:-$HOME/.nvm}/nvm.sh" /root/.nvm/nvm.sh /home/rm/.nvm/nvm.sh; do
 if [[ -r "$init" ]]; then set +u; . "$init"; nvm use --silent default >/dev/null 2>&1 || true; set -u; break; fi
done
python3 - "$@" <<'ADMIN_TRANSCRIBER'
'''
output = root/'scripts/releases/transcriber-admin-install-v2.txt'
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(header + source + '\nADMIN_TRANSCRIBER\n')
print('Built ' + str(output.relative_to(root)))
