#!/usr/bin/env bash
# Empaqueta cada Lambda de src/<fn>/ en build/<fn>.zip (dueño: P1).
#
# Es genérico: no conoce la lógica de ninguna función. Para cada carpeta src/<fn>/ (excepto common):
#   1. copia src/<fn>/ (sin tests ni __pycache__),
#   2. copia src/common/ como paquete `common`,
#   3. instala src/<fn>/requirements.txt (si tiene líneas útiles) SIEMPRE dentro de un contenedor
#      python:3.12-slim linux/amd64, para que los binarios coincidan con el runtime de Lambda,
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

# Siempre en el contenedor: así los binarios son de Linux x86_64 / Python 3.12 (el runtime de Lambda),
# sin importar la versión de Python o el sistema operativo del host.
install_requirements() {
  local req="$1" out="$2"
  docker run --rm --platform linux/amd64 -u "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$req:/req.txt:ro" -v "$out:/out" "$PY_IMAGE" \
    pip install --quiet --no-cache-dir --disable-pip-version-check -r /req.txt -t /out
}

# Copia un árbol excluyendo cachés y tests. tar funciona igual en GNU y BSD/macOS (cp --parents no).
copy_tree() {
  local from="$1" to="$2"
  mkdir -p "$to"
  (cd "$from" && tar -cf - --exclude='__pycache__' --exclude='*.pyc' --exclude='./tests' \
      --exclude='requirements*.txt' .) | (cd "$to" && tar -xf -)
}

for fn in "${FUNCS[@]}"; do
  src_dir="$SRC/$fn"
  [[ -d "$src_dir" ]] || { echo "✗ no existe src/$fn" >&2; exit 1; }
  [[ -f "$src_dir/handler.py" ]] || { echo "✗ src/$fn no tiene handler.py" >&2; exit 1; }

  stage="$BUILD/$fn"
  rm -rf "$stage" "$BUILD/$fn.zip"
  mkdir -p "$stage"

  copy_tree "$src_dir" "$stage"                                    # código de la función
  [[ -d "$SRC/common" ]] && copy_tree "$SRC/common" "$stage/common" # paquete compartido

  if has_requirements "$src_dir/requirements.txt"; then
    install_requirements "$src_dir/requirements.txt" "$stage"
  fi

  # Zip determinista: fechas fijas y orden estable.
  find "$stage" -name '__pycache__' -type d -prune -exec rm -rf {} +
  find "$stage" -exec touch -h -t 198001010000 {} +
  (cd "$stage" && find . -type f | LC_ALL=C sort | zip -q -X -@ "$BUILD/$fn.zip")

  echo "✓ build/$fn.zip ($(du -h "$BUILD/$fn.zip" | cut -f1))"
done
