#!/usr/bin/env bash
# Plenum compiler entry point (same commands for every team):
#   ./run.sh --phase lex|parse|sema|ir FILE
# Exit codes: 0 = valid program, 2 = invalid program, 1 = compiler error.
cd "$(dirname "$0")" 2>/dev/null || exit 1
dir="$OLDPWD"

# Pick a real Python 3.10+ (on Windows, "python" may be a Microsoft Store stub).
for py in python3 python py; do
    if command -v "$py" >/dev/null 2>&1 &&
       "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
        # File arguments are relative to where the user ran the script.
        args=()
        for a in "$@"; do
            if [[ "$a" != -* && -e "$dir/$a" ]]; then args+=("$dir/$a"); else args+=("$a"); fi
        done
        "$py" -m plenum "${args[@]}"
        exit $?
    fi
done
echo "run.sh: Python 3.10 or newer was not found" >&2
exit 1
