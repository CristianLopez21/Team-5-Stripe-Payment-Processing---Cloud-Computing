#!/usr/bin/env bash
# Runs Terraform in infrastructure/ (owner: P1).
# Uses the local binary if present; otherwise the official hashicorp/terraform container,
# so nobody on the team needs to install Terraform.
#
# Every entry point goes through here (setup.sh, make deploy, make redeploy-fn), so this
# script is the only one that maps the environment to Terraform variables:
#   - USE_EMULATOR (true by default)          -> TF_VAR_use_emulator
#   - DB_PASSWORD from .env (emulator only)   -> TF_VAR_db_password
#   - AWS_* credentials and ~/.aws            -> Terraform container (for real AWS)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_IMAGE="hashicorp/terraform:1.9.8"

if [[ -f "$ROOT/.env" ]]; then set -a; source "$ROOT/.env"; set +a; fi
export TF_VAR_use_emulator="${TF_VAR_use_emulator:-${USE_EMULATOR:-true}}"
if [[ "$TF_VAR_use_emulator" == "true" ]]; then
  # Same password that docker compose uses for the postgres container.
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

# Learner Lab credentials in ~/.aws (the container's HOME is /tmp).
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
