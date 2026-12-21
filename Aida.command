#!/usr/bin/env bash
# Double-click in Finder to open or reopen Aida.
cd "$(dirname "$0")" || exit 1
# Use the Dock app only when it belongs to this exact installation.
app="$HOME/Applications/Aida.app"
if [[ $# == 0 && -z "${SEEDLING_DB_PATH:-}" && -z "${AIDA_NO_BROWSER:-}" && -d "$app" ]] &&
   [[ "$(/usr/bin/plutil -extract AidaRoot raw "$app/Contents/Info.plist" 2>/dev/null)" == "$(pwd -P)" ]]; then
    /usr/bin/open "$app" && exit 0
fi
bash run.sh web "$@"
result=$?
if [ "$result" -ne 0 ] && [ -t 0 ]; then
  read -r -p "Press Return to close this window..."
fi
exit "$result"
