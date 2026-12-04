#!/bin/bash
# macOS launcher; no administrator permissions required.
cd -- "$(dirname -- "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3 is required. Install it from https://www.python.org/downloads/macos/ then run this launcher again.'
  read -r -p 'Press Enter to close...'
  exit 1
fi
python3 mirror.py "$@"
result=$?
if [ "$result" -ne 0 ]; then read -r -p 'Press Enter to close...'; fi
exit "$result"
