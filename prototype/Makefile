# Atajos del prototipo (dueño: P1). `make help` lista los objetivos.
SHELL := /bin/bash
.DEFAULT_GOAL := help
FN ?=

.PHONY: help up deploy package schema redeploy-fn status logs invoke relay demo \
        test-infra chaos-a chaos-b chaos-c chaos down clean

help: ## Lista los objetivos disponibles
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n",$$1,$$2}'

up: ## Levanta todo desde cero (equivale a ./setup.sh)
	./setup.sh

deploy: package ## Reempaqueta y aplica Terraform (sin reiniciar contenedores)
	scripts/tf.sh apply -auto-approve -input=false

package: ## Empaqueta todas las Lambdas en build/
	scripts/package_lambdas.sh

schema: ## Vuelve a aplicar contracts/schema.sql
	scripts/apply_schema.sh

redeploy-fn: ## Redespliega una sola función: make redeploy-fn FN=payment_api
	@test -n "$(FN)" || { echo "uso: make redeploy-fn FN=<carpeta de src/>"; exit 1; }
	scripts/package_lambdas.sh $(FN)
	scripts/tf.sh apply -auto-approve -input=false -target='aws_lambda_function.fn["$(FN)"]'

status: ## Estado de colas, DLQ y funciones
	@python3 scripts/floci.py status

logs: ## Sigue los logs de una función: make logs FN=ledger_worker
	@test -n "$(FN)" || { echo "uso: make logs FN=<función>"; exit 1; }
	@python3 scripts/floci.py logs $(FN) -f

invoke: ## Invoca una función: make invoke FN=bank_sim PAYLOAD='{"token":"tok_card_declined"}'
	@test -n "$(FN)" || { echo "uso: make invoke FN=<función> [PAYLOAD='{}']"; exit 1; }
	@python3 scripts/floci.py invoke $(FN) '$(or $(PAYLOAD),{})'

relay: ## Invoca el outbox relay cada 60 s (por si la regla programada no corre)
	@while true; do python3 scripts/floci.py invoke outbox_relay '{}'; sleep 60; done

demo: ## Ejecuta el flujo de punta a punta (client/demo.py de P4)
	@if [ -f client/demo.py ]; then set -a; source .env.generated; set +a; python3 client/demo.py; \
	else echo "client/demo.py aún no existe (P4). Prueba de humo:"; \
	     set -a; source .env.generated; set +a; curl -s "$$API_BASE_URL/v1/payments/pay_smoke"; echo; fi

test-infra: ## Verifica que existan todos los recursos del contrato
	python3 tests/p1_infra/check_resources.py

chaos-a: ## Escenario A: falla de una instancia (P2)
	@test -x chaos/scenario_a.sh && chaos/scenario_a.sh || echo "chaos/scenario_a.sh aún no existe (P2)"

chaos-b: ## Escenario B: caída de una AZ (P1)
	chaos/scenario_b.sh

chaos-c: ## Escenario C: BD no disponible (P3)
	@test -x chaos/scenario_c.sh && chaos/scenario_c.sh || echo "chaos/scenario_c.sh aún no existe (P3)"

chaos: ## Ejecuta los tres escenarios (chaos/run_all.sh de P4)
	@test -x chaos/run_all.sh && chaos/run_all.sh || echo "chaos/run_all.sh aún no existe (P4)"

down: ## Apaga y elimina todo (equivale a ./teardown.sh)
	./teardown.sh

clean: ## Borra artefactos de build
	rm -rf build
