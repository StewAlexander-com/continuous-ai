#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
bash setup.sh --upgrade "$@"
result=$?
if [ "$result" -eq 0 ]; then
    exec bash run.sh web
fi
if [ -t 0 ]; then read -r -p "Press Return to close this window..."; fi
exit "$result"
