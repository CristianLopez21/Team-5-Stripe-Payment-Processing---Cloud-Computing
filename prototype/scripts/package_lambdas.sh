#!/usr/bin/env bash
# Packages each Lambda in src/<fn>/ into build/<fn>.zip (owner: P1).
#
# It is generic: it knows nothing about any function's logic. For each src/<fn>/ folder (except common):
#   1. copies src/<fn>/ (without tests or __pycache__),
#   2. copies src/common/ as the `common` package,
#   3. installs src/<fn>/requirements.txt (if it has non-comment lines) ALWAYS inside a
#      python:3.12-slim linux/amd64 container, so the binaries match the Lambda runtime,
#   4. produces a deterministic zip (same sources -> same hash -> Terraform does not redeploy).
#
# Usage: scripts/package_lambdas.sh            # all
#        scripts/package_lambdas.sh payment_api # just one
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/src"
BUILD="$ROOT/build"
PY_IMAGE="python:3.12-slim"

mkdir -p "$BUILD"

if [[ $# -gt 0 ]]; then
  FUNCS=("$@")
else
  FUNCS=()
  for d in "$SRC"/*/; do
    fn="$(basename "$d")"
    [[ "$fn" == "common" ]] && continue
    FUNCS+=("$fn")
  done
fi

has_requirements() {
  [[ -f "$1" ]] && grep -qvE '^\s*(#|$)' "$1"
}

# Always inside the container: this way the binaries are Linux x86_64 / Python 3.12 (the Lambda runtime),
# regardless of the host's Python version or operating system.
install_requirements() {
  local req="$1" out="$2"
  docker run --rm --platform linux/amd64 -u "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$req:/req.txt:ro" -v "$out:/out" "$PY_IMAGE" \
    pip install --quiet --no-cache-dir --disable-pip-version-check -r /req.txt -t /out
}

# Copies a tree excluding caches and tests. tar behaves the same on GNU and BSD/macOS (cp --parents does not).
copy_tree() {
  local from="$1" to="$2"
  mkdir -p "$to"
  (cd "$from" && tar -cf - --exclude='__pycache__' --exclude='*.pyc' --exclude='./tests' \
      --exclude='requirements*.txt' .) | (cd "$to" && tar -xf -)
}

for fn in "${FUNCS[@]}"; do
  src_dir="$SRC/$fn"
  [[ -d "$src_dir" ]] || { echo "✗ src/$fn does not exist" >&2; exit 1; }
  [[ -f "$src_dir/handler.py" ]] || { echo "✗ src/$fn has no handler.py" >&2; exit 1; }

  stage="$BUILD/$fn"
  rm -rf "$stage" "$BUILD/$fn.zip"
  mkdir -p "$stage"

  copy_tree "$src_dir" "$stage"                                    # function code
  [[ -d "$SRC/common" ]] && copy_tree "$SRC/common" "$stage/common" # shared package

  if has_requirements "$src_dir/requirements.txt"; then
    install_requirements "$src_dir/requirements.txt" "$stage"
  fi

  # Deterministic zip: fixed timestamps and stable order.
  find "$stage" -name '__pycache__' -type d -prune -exec rm -rf {} +
  find "$stage" -exec touch -h -t 198001010000 {} +
  (cd "$stage" && find . -type f | LC_ALL=C sort | zip -q -X -@ "$BUILD/$fn.zip")

  echo "✓ build/$fn.zip ($(du -h "$BUILD/$fn.zip" | cut -f1))"
done
