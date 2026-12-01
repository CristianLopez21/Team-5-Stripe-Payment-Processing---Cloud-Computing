#!/usr/bin/env bash
# Ejecuta Terraform en infrastructure/ (dueño: P1).
# Usa el binario local si existe; si no, el contenedor oficial hashicorp/terraform,
# así nadie del equipo necesita instalar Terraform.
# Las variables TF_VAR_* del entorno se pasan tal cual.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_IMAGE="hashicorp/terraform:1.9.8"

if command -v terraform >/dev/null 2>&1; then
  cd "$ROOT/infrastructure"
  exec terraform "$@"
fi

env_args=()
while IFS='=' read -r name _; do
  [[ "$name" == TF_VAR_* ]] && env_args+=(-e "$name")
done < <(env)

tty_args=()
[[ -t 0 && -t 1 ]] && tty_args=(-it)

exec docker run --rm "${tty_args[@]}" --network host \
  -u "$(id -u):$(id -g)" -e HOME=/tmp -e TF_IN_AUTOMATION=1 "${env_args[@]}" \
  -v "$ROOT:/work" -w /work/infrastructure \
  "$TF_IMAGE" "$@"
