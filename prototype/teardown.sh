#!/usr/bin/env bash
# Destroys the prototype (owner: P1).
#   ./teardown.sh                      # emulator: shuts everything down and deletes local state
#   USE_EMULATOR=false ./teardown.sh   # real AWS: terraform destroy
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

USE_EMULATOR="${USE_EMULATOR:-true}"
export TF_VAR_use_emulator="$USE_EMULATOR"

if [[ "$USE_EMULATOR" == "true" ]]; then
  # Floci keeps resources in memory: shutting it down removes them. No terraform destroy needed.
  echo "▶ Stopping prototype containers"
  docker compose down -v --remove-orphans
  # Lambda containers that Floci may have left running.
  lambdas="$(docker ps -aq --filter 'name=floci-aws-t5-')"
  [[ -n "$lambdas" ]] && docker rm -f $lambdas >/dev/null
  rm -f infrastructure/terraform.tfstate infrastructure/terraform.tfstate.backup .env.generated
else
  echo "▶ terraform destroy on real AWS"
  scripts/tf.sh destroy -auto-approve -input=false
  rm -f .env.generated
fi

echo "✓ prototype removed"
