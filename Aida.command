#!/usr/bin/env bash
# Double-click in Finder to open or reopen Aida.
cd "$(dirname "$0")" || exit 1
bash run.sh web "$@"
result=$?
if [ "$result" -ne 0 ] && [ -t 0 ]; then
  read -r -p "Press Return to close this window..."
fi
exit "$result"
