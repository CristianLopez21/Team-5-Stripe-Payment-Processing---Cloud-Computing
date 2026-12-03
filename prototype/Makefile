# Prototype shortcuts (owner: P1). `make help` lists the targets.
SHELL := /bin/bash
.DEFAULT_GOAL := help
FN ?=

.PHONY: help up deploy package schema redeploy-fn status logs invoke relay demo dashboard \
        test-infra chaos-a chaos-b chaos-c chaos down clean

help: ## List the available targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n",$$1,$$2}'

up: ## Bring everything up from scratch (same as ./setup.sh)
	./setup.sh

deploy: package ## Repackage and apply Terraform (without restarting containers)
	scripts/tf.sh apply -auto-approve -input=false

package: ## Package all Lambdas into build/
	scripts/package_lambdas.sh

schema: ## Re-apply contracts/schema.sql
	scripts/apply_schema.sh

redeploy-fn: ## Redeploy a single function: make redeploy-fn FN=payment_api
	@test -n "$(FN)" || { echo "usage: make redeploy-fn FN=<folder in src/>"; exit 1; }
	scripts/package_lambdas.sh $(FN)
	scripts/tf.sh apply -auto-approve -input=false -target='aws_lambda_function.fn["$(FN)"]'

status: ## Status of queues, DLQs and functions
	@python3 scripts/floci.py status

logs: ## Follow a function's logs: make logs FN=ledger_worker
	@test -n "$(FN)" || { echo "usage: make logs FN=<function>"; exit 1; }
	@python3 scripts/floci.py logs $(FN) -f

invoke: ## Invoke a function: make invoke FN=bank_sim PAYLOAD='{"token":"tok_card_declined"}'
	@test -n "$(FN)" || { echo "usage: make invoke FN=<function> [PAYLOAD='{}']"; exit 1; }
	@python3 scripts/floci.py invoke $(FN) '$(or $(PAYLOAD),{})'

relay: ## Invoke the outbox relay every 60 s (in case the scheduled rule does not run)
	@while true; do python3 scripts/floci.py invoke outbox_relay '{}'; sleep 60; done

demo: ## Run the end-to-end flow (P4's client/demo.py)
	@if [ -f client/demo.py ]; then set -a; source .env.generated; set +a; python3 client/demo.py; \
	else echo "client/demo.py does not exist yet (P4). Smoke test:"; \
	     set -a; source .env.generated; set +a; curl -s "$$API_BASE_URL/v1/payments/pay_smoke"; echo; fi

dashboard: ## Web dashboard on http://127.0.0.1:8090 (DASHBOARD_PORT to change it)
	python3 dashboard/server.py

test-infra: ## Verify that all contract resources exist
	python3 tests/p1_infra/check_resources.py

chaos-a: ## Scenario A: single instance failure (P2)
	@test -x chaos/scenario_a.sh && chaos/scenario_a.sh || echo "chaos/scenario_a.sh does not exist yet (P2)"

chaos-b: ## Scenario B: AZ outage (P1)
	chaos/scenario_b.sh

chaos-c: ## Scenario C: database unavailable (P3)
	@test -x chaos/scenario_c.sh && chaos/scenario_c.sh || echo "chaos/scenario_c.sh does not exist yet (P3)"

chaos: ## Run all three scenarios (P4's chaos/run_all.sh)
	@test -x chaos/run_all.sh && chaos/run_all.sh || echo "chaos/run_all.sh does not exist yet (P4)"

down: ## Shut down and remove everything (same as ./teardown.sh)
	./teardown.sh

clean: ## Delete build artifacts
	rm -rf build
