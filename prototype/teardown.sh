#!/usr/bin/env bash
# Destruye el prototipo (dueño: P1).
#   ./teardown.sh                      # emulador: apaga todo y borra el estado local
#   USE_EMULATOR=false ./teardown.sh   # AWS real: terraform destroy
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

USE_EMULATOR="${USE_EMULATOR:-true}"
export TF_VAR_use_emulator="$USE_EMULATOR"

if [[ "$USE_EMULATOR" == "true" ]]; then
  # Floci guarda los recursos en memoria: apagarlo los elimina. No hace falta terraform destroy.
  echo "▶ Apagando contenedores del prototipo"
  docker compose down -v --remove-orphans
  # Contenedores Lambda que Floci haya dejado vivos.
  lambdas="$(docker ps -aq --filter 'name=floci-aws-t5-')"
  [[ -n "$lambdas" ]] && docker rm -f $lambdas >/dev/null
  rm -f infrastructure/terraform.tfstate infrastructure/terraform.tfstate.backup .env.generated
else
  echo "▶ terraform destroy en AWS real"
  scripts/tf.sh destroy -auto-approve -input=false
  rm -f .env.generated
fi

echo "✓ prototipo eliminado"
