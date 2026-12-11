#!/usr/bin/env bash
set +x
set -euo pipefail
umask 077
case "$#" in
 0) declare -ar RM_ADMIN_CONTACT_FILTER_INSTALL_ARGS=(--apply) ;;
 1)
  case "$1" in
   --check|--apply) declare -ar RM_ADMIN_CONTACT_FILTER_INSTALL_ARGS=("$1") ;;
   *) printf '%s\n' 'Use --check or --apply' >&2; exit 2 ;;
  esac ;;
 *) printf '%s\n' 'Use --check or --apply' >&2; exit 2 ;;
esac
if ! command -v node >/dev/null 2>&1; then
 for init in /root/.nvm/nvm.sh /home/rm/.nvm/nvm.sh; do
  if [[ -r "$init" ]]; then
   set +u
   . "$init"
   nvm use --silent default >/dev/null 2>&1 || true
   set -u
   break
  fi
 done
fi
