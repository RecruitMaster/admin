import base64,json
from pathlib import Path
root=Path(__file__).resolve().parents[2]
names=['src/api/index.ts','src/views/partials/sidebar.ejs','src/api/vacancies/report.ts','src/api/vacancies/vacancies.route.ts','src/views/vacancies.ejs']
payload={name:('integration' if name in names[:2] else (root/name).read_text()) for name in names}
source=(Path(__file__).parent/'installer.py').read_text().replace('PAYLOAD = {}','PAYLOAD = '+repr(payload),1)
header='''#!/usr/bin/env bash
set -euo pipefail
umask 077
for init in "${NVM_DIR:-$HOME/.nvm}/nvm.sh" /root/.nvm/nvm.sh /home/rm/.nvm/nvm.sh; do
 if [[ -r "$init" ]]; then set +u; . "$init"; nvm use --silent default >/dev/null 2>&1 || true; set -u; break; fi
done
python3 - "$@" <<'VACANCIES_INSTALLER'
'''
(root/'scripts/releases/user-vacancies-install-v3.txt').write_text(header+source+'\nVACANCIES_INSTALLER\n')
