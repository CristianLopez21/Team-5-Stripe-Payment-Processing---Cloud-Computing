#!/usr/bin/env bash
# Empaqueta cada Lambda de src/<fn>/ en build/<fn>.zip (dueño: P1).
#
# Es genérico: no conoce la lógica de ninguna función. Para cada carpeta src/<fn>/ (excepto common):
#   1. copia src/<fn>/ (sin tests ni __pycache__),
#   2. copia src/common/ como paquete `common`,
#   3. instala src/<fn>/requirements.txt (si tiene líneas útiles) dentro de un contenedor
#      python:3.12-slim, para que los binarios sean de Linux aunque el host no tenga pip,
#   4. genera un zip determinista (mismas fuentes -> mismo hash -> Terraform no redepliega).
#
# Uso: scripts/package_lambdas.sh            # todas
#      scripts/package_lambdas.sh payment_api # solo una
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

install_requirements() {
  local req="$1" out="$2"
  if python3 -m pip --version >/dev/null 2>&1; then
    python3 -m pip install --quiet --no-cache-dir --disable-pip-version-check \
      --platform manylinux2014_x86_64 --only-binary=:all: --python-version 3.12 \
      -r "$req" -t "$out" 2>/dev/null || python3 -m pip install --quiet --no-cache-dir -r "$req" -t "$out"
  else
    docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp \
      -v "$req:/req.txt:ro" -v "$out:/out" "$PY_IMAGE" \
      pip install --quiet --no-cache-dir --disable-pip-version-check -r /req.txt -t /out
  fi
}

for fn in "${FUNCS[@]}"; do
  src_dir="$SRC/$fn"
  [[ -d "$src_dir" ]] || { echo "✗ no existe src/$fn" >&2; exit 1; }
  [[ -f "$src_dir/handler.py" ]] || { echo "✗ src/$fn no tiene handler.py" >&2; exit 1; }

  stage="$BUILD/$fn"
  rm -rf "$stage" "$BUILD/$fn.zip"
  mkdir -p "$stage"

  # Código de la función (sin tests ni cachés).
  (cd "$src_dir" && find . -type f \
      ! -path '*/__pycache__/*' ! -path './tests/*' ! -name '*.pyc' ! -name 'requirements*.txt' \
      -exec cp --parents {} "$stage/" \;)

  # Paquete compartido.
  if [[ -d "$SRC/common" ]]; then
    mkdir -p "$stage/common"
    (cd "$SRC/common" && find . -type f ! -path '*/__pycache__/*' ! -name '*.pyc' \
        -exec cp --parents {} "$stage/common/" \;)
  fi

  if has_requirements "$src_dir/requirements.txt"; then
    install_requirements "$src_dir/requirements.txt" "$stage"
  fi

  # Zip determinista: fechas fijas y orden estable.
  find "$stage" -name '__pycache__' -type d -prune -exec rm -rf {} +
  find "$stage" -exec touch -h -t 198001010000 {} +
  (cd "$stage" && find . -type f | LC_ALL=C sort | zip -q -X -@ "$BUILD/$fn.zip")

  echo "✓ build/$fn.zip ($(du -h "$BUILD/$fn.zip" | cut -f1))"
done
