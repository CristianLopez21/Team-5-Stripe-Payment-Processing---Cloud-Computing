#!/usr/bin/env bash
# Run the three owner-maintained chaos scenarios and retain their logs and summaries.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

[[ -f .env.generated ]] || {
  echo "Falta .env.generated; ejecuta ./setup.sh primero." >&2
  exit 1
}

RUN_ID="$(date +%Y%m%d-%H%M%S)"
EVIDENCE_ROOT="${EVIDENCE_DIR:-$ROOT/../delivery_4/evidence}"
RUN_DIR="$EVIDENCE_ROOT/chaos-runner/$RUN_ID"
mkdir -p "$RUN_DIR"

failures=0
summary="$RUN_DIR/summary.txt"
printf 'P4 chaos run %s\n' "$RUN_ID" | tee "$summary"

for scenario in a b c; do
  script="$ROOT/chaos/scenario_${scenario}.sh"
  scenario_evidence="$EVIDENCE_ROOT/chaos-$scenario"
  log="$RUN_DIR/scenario_${scenario}.log"
  if [[ ! -x "$script" ]]; then
    printf 'Scenario %s: MISSING_OR_NOT_EXECUTABLE (%s)\n' "$scenario" "$script" \
      | tee -a "$summary"
    failures=$((failures + 1))
    continue
  fi

  printf '\n=== Scenario %s ===\n' "$scenario" | tee -a "$summary"
  set +e
  EVIDENCE_DIR="$scenario_evidence" "$script" 2>&1 | tee "$log"
  status=${PIPESTATUS[0]}
  set -e
  if (( status == 0 )); then
    printf 'Scenario %s: PASS (log: %s)\n' "$scenario" "$log" | tee -a "$summary"
  else
    printf 'Scenario %s: FAIL (exit %s; log: %s)\n' "$scenario" "$status" "$log" \
      | tee -a "$summary"
    failures=$((failures + 1))
  fi
done

printf '\nFailures: %s\nEvidence: %s\n' "$failures" "$RUN_DIR" | tee -a "$summary"
(( failures == 0 ))
