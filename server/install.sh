#!/usr/bin/env bash
# Build a new private release. Leave the Python environment and running service intact.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
envdir=${FD_ENV:-"$here/.venv"}
: "${FD_RELEASE:?Set FD_RELEASE to a new absolute release directory}"
[[ "$FD_RELEASE" = /* && ! -e "$FD_RELEASE" ]]
py="$envdir/bin/python"
mkdir -p "$(dirname "$FD_RELEASE")"
mkdir "$FD_RELEASE"
if (( $# == 0 )); then
    "$py" -m pip wheel --no-deps --wheel-dir "$FD_RELEASE" "$here"
    set -- "$FD_RELEASE"/flowdive_vllm-*.whl
fi
[[ $# == 1 && -f "$1" && "$1" == *.whl ]]
"$py" -m pip install --no-index --no-deps --no-compile --target "$FD_RELEASE/site" "$1"
cd "$FD_RELEASE"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/site" "$py" -c \
    'from flowdive_vllm.plugin import check_version; check_version()'
echo "Verified $FD_RELEASE"
