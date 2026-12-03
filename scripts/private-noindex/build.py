from pathlib import Path

root = Path(__file__).resolve().parents[2]
folder = Path(__file__).parent
source = (folder / 'installer.py').read_text().replace('# POLICY', (folder / 'policy.py').read_text(), 1)
header = '''#!/usr/bin/env bash
set +x
set -euo pipefail
umask 077
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
 for init in "${NVM_DIR:-$HOME/.nvm}/nvm.sh" /root/.nvm/nvm.sh /home/rm/.nvm/nvm.sh; do
  if [[ -r "$init" ]]; then set +u; . "$init"; nvm use --silent default >/dev/null 2>&1 || true; set -u; break; fi
 done
fi
python3 - "$@" <<'PRIVATE_NOINDEX'
'''
output = root / 'scripts/releases/private-pages-noindex-install.txt'
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(header + source + '\nPRIVATE_NOINDEX\n', newline='\n')
print('Packaged admin/auth noindex installer; no credential or diagnostic payload.')
