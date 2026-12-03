# 8. Execution and presentation guide

## What interface the prototype has

The prototype does not include a payment web interface for end users. It has two visual
interfaces: the project's **local web dashboard**, which shows the architecture with live
counters, creates payments, runs the contract cases, follows the trace of each payment and charts
the evidence (full guide in [6. Dashboard](06-dashboard.md)), and the Floci emulator console,
which lets you inspect the local resources. P4's payment client is also a terminal demo that
calls the API and checks the asynchronous processing.

| Interface | What it is for | Address |
|---|---|---|
| Prototype dashboard | See the live architecture, create payments, run the cases, follow traces, check the ledger and queues, chart the evidence | `make dashboard` in `prototype/` → <http://127.0.0.1:8090> |
| Floci console | Inspect the local API Gateway, functions, queues and tables | <http://localhost:4566/_floci/ui> |
| Payments API | Create and look up prototype payments | The URL is taken from `prototype/.env.generated` |
| P4 demo | Run a request and show outbox, ledger, logs and webhook | Terminal: `make demo` |

Neither the dashboard nor the Floci console is an AWS console or a commerce interface. Every
measurement taken here is local; it must not be presented as an AWS result.

## Safe preparation

Run the commands from WSL2, at the root of the repository. Before starting services, check
whether they are already running:

```bash
cd prototype
docker ps --filter name=t5-floci \
  --filter name=t5-postgres \
  --filter name=t5-webhook-receiver
```

If those containers already show as `Up`, do not run `./setup.sh` again; continue with
`make status`. If they are stopped or do not exist and you are authorized to bring the
environment up, check that ports 4566, 5432 and 8080 are free and run:

```bash
./setup.sh
```

This command does change the state of the machine: it starts Floci, PostgreSQL and the webhook
receiver; it packages the functions, applies Terraform to the emulator and generates
`.env.generated`. Floci also creates ephemeral containers for the Lambda invocations. Do not run
chaos scenarios or load tests as part of a normal presentation.

Check the state of the prototype:

```bash
make status
make test-infra
```

`make test-infra` validates the existing resources; it does not create them. If Floci is not
running, the check will fail because it cannot query the resources.

## Open the dashboard and the console and show a payment

From `prototype/`, in a separate terminal, start the dashboard and leave it running:

```bash
make dashboard        # → http://127.0.0.1:8090
```

Open <http://127.0.0.1:8090>; the four pills in the top bar must be green. The whole visual demo
can be done from there: **Create payment** tab → **Send payment** → **View full trace →**, and
**Cases** tab → **Run all**. The following steps show the same flow with the Floci console and
the terminal.

1. Open <http://localhost:4566/_floci/ui> in the browser. Use the console to show the local
   resources; do not claim it is the AWS console.
2. From another terminal, inside `prototype/`, run:

   ```bash
   make demo
   ```

3. The demo creates an authorized payment, looks up the payment, finds the event in the outbox
   and the ledger journal, shows the worker logs and checks the webhook delivery. The first
   invocation can take about 20 seconds because of the local cold start.
4. Show `make status` for the queues and functions. To expand the ledger logs:

   ```bash
   make logs FN=ledger_worker
   ```

   To see the requests received by the local receiver:

   ```bash
   docker logs --tail 30 t5-webhook-receiver
   ```

`make demo` uses `.env.generated`; do not hard-code `API_BASE_URL` or invent AWS credentials. The
client queries DynamoDB in Floci through the AWS CLI, so AWS CLI v2 must be installed on the host
even though no AWS account is used. The generated file contains the emulator's test credentials,
not AWS credentials.

To show the additional contract cases, you can run from `prototype/`:

```bash
set -a
source .env.generated
set +a
python3 client/scenarios.py
```

This run sends requests to the prototype: it shows idempotency with the same key, a conflict when
the key is reused with a different body, a decline, a review, a fraud block, a bank timeout and
request validation. Do not run it against a shared API.

### Mock server (optional, not the deployed application)

`mock_server.py` is a local contract server for isolated client tests. It does not start Floci or
reproduce the worker pipeline. To start it:

```bash
cd prototype
python3 -m client.mock_server --host 127.0.0.1 --port 8000
```

Stop it with `Ctrl+C`. It is not needed for `make demo`.

## Shutting down the environment

When the demo is over, and only if you have confirmed that no other work is using the prototype,
stop and remove the project's local state:

```bash
cd prototype
./teardown.sh
```

The script shuts down the Compose services, removes the prototype volumes, removes the
`floci-aws-t5-*` Lambda containers and deletes `.env.generated` and the local Terraform state. It
does not remove images or run `docker system prune`. Do not stop or remove containers that do not
belong to the project.

## Suggested presentation script

### Presentation order

1. **Problem and scope.** Explain the UC-01 flow: receive a payment request, decide its outcome
   and leave durable evidence for later processing.
2. **Architecture.** Follow the vertical diagram in the report: client, API, payment service,
   idempotency, fraud scoring/simulated bank and the asynchronous outbox, ledger and webhook path.
3. **Live demo.** In the dashboard, show the **Overview** tab (live architecture), create a
   payment in **Create payment** and open its trace with **View full trace →** to relate the API
   response to the outbox/ledger rows and the webhook delivery. As an alternative or complement,
   show the Floci console and run `make demo`.
4. **Contract behavior.** If there is time, press **Run all** in the **Cases** tab (14 cases) or
   run `client/scenarios.py`, and explain idempotent replay, conflict, decline, review, block,
   timeout and invalid request.
5. **Resilience and evidence.** Summarize scenarios A/B/C with the figures and sources from the
   report; the dashboard's **Evidence** tab charts the runs already recorded in
   `delivery_4/evidence/`. Label every figure as `[Measured, local]` or `[D3 design]`; do not mix
   those categories.
6. **Limitations and closing.** State that there was no AWS/AWS Academy account and that the
   professor approved Floci according to the team, but there is no archived record of it. AWS
   behavior, RTO/RPO and saturation were not certified by the emulator.

### Transition line for the demo

> "This is a local demo on Floci, not an AWS measurement. I am going to create a payment, check
> its status and follow its event to the ledger and the webhook to show how the synchronous and
> asynchronous flows connect."

### Before presenting

- Start `make dashboard` and open <http://127.0.0.1:8090> and the Floci console before sharing
  your screen; have a terminal ready in `prototype/`.
- Check `make status`, that the `aws` CLI is available and that `.env.generated` exists.
- Do a dry run of `make demo` with enough time for the cold start. Do not show secrets, sensitive
  variables or terminals with personal credentials.
- Have the PDF and the files cited in `delivery_4/evidence/` at hand; present the already recorded
  results first and use the live demo as an illustration.
- Do not run `make chaos`, `make chaos-a/b/c` or `client/loadtest.py` (or their equivalent cards
  in the dashboard's **Run** tab) during the presentation without explicit authorization and a
  controlled test window.
- Save the closing to clearly separate what was demonstrated locally from what remains to be
  validated on AWS.
