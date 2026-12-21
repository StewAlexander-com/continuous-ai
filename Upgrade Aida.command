#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
bash setup.sh --upgrade "$@"
result=$?
if [ "$result" -eq 0 ]; then
    for arg in "$@"; do [[ "$arg" == --dry-run ]] && exit 0; done
    exec bash Aida.command
fi
if [ -t 0 ]; then read -r -p "Press Return to close this window..."; fi
exit "$result"
