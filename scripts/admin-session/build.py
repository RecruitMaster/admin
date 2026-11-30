from pathlib import Path
root=Path(__file__).resolve().parents[2];folder=Path(__file__).parent
names=['src/App.ts','src/config/session.ts','src/config/admin-session.ts','src/api/auth/auth.middleware.ts']
payload={name:('integration' if name=='src/App.ts' else (root/name).read_text()) for name in names}
source=(folder/'installer.py').read_text().replace('PAYLOAD = {}','PAYLOAD = '+repr(payload),1)
header='''#!/usr/bin/env bash
set -euo pipefail
umask 077
for init in "${NVM_DIR:-$HOME/.nvm}/nvm.sh" /root/.nvm/nvm.sh /home/rm/.nvm/nvm.sh; do
 if [[ -r "$init" ]]; then set +u; . "$init"; nvm use --silent default >/dev/null 2>&1 || true; set -u; break; fi
done
python3 - "$@" <<'ADMIN_SESSION'
'''
(root/'scripts/releases/admin-session-install.txt').write_text(header+source+'\nADMIN_SESSION\n')
