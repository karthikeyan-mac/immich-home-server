#!/bin/zsh
# Usage: sudo zsh install.sh          install and load the rules
#        sudo zsh install.sh remove   take them out again
set -eu
cd "${0:A:h}"
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }

if [ "${1:-}" = remove ]; then
  rm -f /Library/LaunchDaemons/com.local.pf-immich.plist /etc/pf.immich.conf /etc/pf.anchors/immich
  pfctl -a immich -F rules
  pfctl -f /etc/pf.conf
  echo "removed"
  exit 0
fi

install -m 644 -o root -g wheel pf.immich.anchor /etc/pf.anchors/immich
install -m 644 -o root -g wheel pf.immich.conf /etc/pf.immich.conf
pfctl -nf /etc/pf.immich.conf                # stops here if the rules do not parse
pfctl -E -f /etc/pf.immich.conf
install -m 644 -o root -g wheel com.local.pf-immich.plist /Library/LaunchDaemons/
echo "--- active rules"; pfctl -a immich -sr
echo "--- Immich from this Mac:"; curl -s --max-time 5 http://localhost:2283/api/server/ping; echo
