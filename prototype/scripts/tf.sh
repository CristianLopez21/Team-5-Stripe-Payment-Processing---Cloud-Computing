#!/usr/bin/env bash
# Ejecuta Terraform en infrastructure/ (dueño: P1).
# Usa el binario local si existe; si no, el contenedor oficial hashicorp/terraform,
# así nadie del equipo necesita instalar Terraform.
#
# Todas las entradas pasan por aquí (setup.sh, make deploy, make redeploy-fn), así que este
# script es el único que traduce el entorno a variables de Terraform:
#   - USE_EMULATOR (true por defecto)         -> TF_VAR_use_emulator
#   - DB_PASSWORD de .env (solo emulador)     -> TF_VAR_db_password
#   - credenciales AWS_* y ~/.aws             -> contenedor de Terraform (para AWS real)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_IMAGE="hashicorp/terraform:1.9.8"

if [[ -f "$ROOT/.env" ]]; then set -a; source "$ROOT/.env"; set +a; fi
export TF_VAR_use_emulator="${TF_VAR_use_emulator:-${USE_EMULATOR:-true}}"
if [[ "$TF_VAR_use_emulator" == "true" ]]; then
  # Misma contraseña que usa docker compose para el contenedor postgres.
  export TF_VAR_db_password="${TF_VAR_db_password:-${DB_PASSWORD:-t5localpass}}"
fi

if command -v terraform >/dev/null 2>&1; then
  cd "$ROOT/infrastructure"
  exec terraform "$@"
fi

env_args=()
while IFS='=' read -r name _; do
  case "$name" in
    TF_VAR_*|AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN|AWS_PROFILE|AWS_REGION|AWS_DEFAULT_REGION)
      env_args+=(-e "$name") ;;
  esac
done < <(env)

# Credenciales del Learner Lab en ~/.aws (HOME del contenedor es /tmp).
aws_args=()
if [[ -d "$HOME/.aws" ]]; then
  aws_args=(-v "$HOME/.aws:/tmp/.aws:ro")
fi

tty_args=()
[[ -t 0 && -t 1 ]] && tty_args=(-it)

exec docker run --rm "${tty_args[@]}" --network host \
  -u "$(id -u):$(id -g)" -e HOME=/tmp -e TF_IN_AUTOMATION=1 "${env_args[@]}" "${aws_args[@]}" \
  -v "$ROOT:/work" -w /work/infrastructure \
  "$TF_IMAGE" "$@"
