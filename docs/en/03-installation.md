# 3. Installation and execution

## 3.1 Requirements

| Tool | Version | Notes |
|---|---|---|
| Docker Engine + Compose plugin | Docker ≥ 24, Compose v2 | Your user must be able to run `docker` without `sudo`. |
| Python | 3.10 or later | Scripts, client and dashboard use only the standard library. |
| `curl`, `zip`, `bash`, `make` | any | |
| Terraform | ≥ 1.6 (**optional**) | If it is missing, `scripts/tf.sh` uses the `hashicorp/terraform:1.9.8` image. |
| AWS CLI | v2 (**optional**) | Not needed: `scripts/floci.py` covers status, logs and invocations. |
| Browser | any modern one | For the dashboard. |

Free ports: **4566** (Floci), **5432** (PostgreSQL), **8080** (webhook receiver) and
**8090** (dashboard).

## 3.2 Bringing the environment up

```bash
cd prototype
./setup.sh
```

It takes about 2-3 minutes the first time (it downloads images) and ~1 minute afterwards. In order,
it:

```mermaid
flowchart LR
    s1["1 · checks<br/>dependencies"] --> s2["2 · docker compose up<br/>Floci · PostgreSQL · receiver"]
    s2 --> s3["3 · applies<br/>schema.sql"]
    s3 --> s4["4 · packages<br/>src/* → build/*.zip"]
    s4 --> s5["5 · terraform apply<br/>42 resources"]
    s5 --> s6["6 · writes<br/>.env.generated"]
    s6 --> s7["7 · smoke test<br/>GET → 404"]
```

At the end you will see:

```
✓ API responded HTTP 404: {"error":{"code":"not_found",...}}
Done. API: http://localhost:4566/restapis/t5api/dev/_user_request_
```

The 404 is correct: the smoke test queries a payment that does not exist.

## 3.3 Checking that everything works

```bash
make test-infra     # checks the 42 contract resources
make status         # queue and DLQ depth, deployed functions
make demo           # one payment followed through outbox, ledger and webhook
```

Or with the dashboard:

```bash
make dashboard      # http://127.0.0.1:8090
```

The four pills in the top bar (Floci, PostgreSQL, API Gateway, Webhook) must be green. See
[Dashboard](06-dashboard.md).

## 3.4 Test client and unit tests

`demo.py`, `scenarios.py` and `mock_server.py` use only the standard library. The load test needs
`httpx`, so the client has its own virtual environment:

```bash
cd prototype
python3 -m venv client/.venv
client/.venv/bin/pip install -r client/requirements.txt

set -a; source .env.generated; set +a       # exports API_BASE_URL and the DB connection
python3 client/demo.py
python3 client/scenarios.py
client/.venv/bin/python client/loadtest.py --rps 5 --duration 60 --concurrency 16 --retry \
    --output /tmp/load.csv

# unit tests
python3 -m unittest discover -s tests/p2_sync -v           # synchronous path
python3 -m unittest discover -s tests/p3_async -v          # asynchronous path
client/.venv/bin/python -m unittest discover -s tests/p4_client -t . -v
P2_INTEGRATION=1 python3 -m unittest discover -s tests/p2_sync -v   # integration against Floci
```

## 3.5 Everyday commands

| Command | What it does |
|---|---|
| `make help` | Lists all targets. |
| `make dashboard` | Web interface at `http://127.0.0.1:8090`. |
| `make demo` | End-to-end flow with `client/demo.py`. |
| `make status` | Visible, in-flight and DLQ messages; deployed functions. |
| `make logs FN=ledger_worker` | Follows the logs of a function. |
| `make invoke FN=bank_sim PAYLOAD='{"token":"tok_card_declined"}'` | Invokes a function directly. |
| `make relay` | Invokes the outbox relay every 60 s by hand. |
| `make redeploy-fn FN=payment_api` | Repackages and redeploys a single function (~15 s). |
| `make deploy` | Repackages everything and applies Terraform without restarting containers. |
| `make schema` | Reapplies `contracts/schema.sql` (idempotent). |
| `make chaos-a` / `chaos-b` / `chaos-c` / `chaos` | Failure scenarios (see [Resilience](05-resilience-and-results.md)). |
| `docker logs -f t5-webhook-receiver` | Webhooks received by the "seller". |
| `psql postgresql://t5app:t5localpass@localhost:5432/payments` | Database from the host. |
| `http://localhost:4566/_floci/ui` | Floci web console (queues, tables, functions). |

## 3.6 Shutting down

```bash
./teardown.sh       # stops the containers and deletes local state (Floci keeps everything in memory)
```

## 3.7 Common problems

| Symptom | Fix |
|---|---|
| `permission denied` on `/var/run/docker.sock` | `sudo usermod -aG docker $USER` and log in again. |
| Port 4566, 5432, 8080 or 8090 in use | Free the port. For the dashboard: `DASHBOARD_PORT=9000 make dashboard`. |
| The first request takes ~20 s | It is the cold start: Floci downloads the Lambda image the first time. |
| The first approved request comes back with `fallback_used: true` | The `fraud-scoring` cold start exceeds its 0.3 s timeout and the fallback policy is applied. The following ones come back normal. |
| `terraform apply` fails after restarting Docker | Floci keeps everything in memory: `./teardown.sh && ./setup.sh`. |
| A Lambda cannot reach `postgres` | `docker inspect <container> --format '{{json .NetworkSettings.Networks}}'` must show `t5-net`. |
| `Runtime.ImportModuleError` | The module is missing from `src/<fn>/requirements.txt` or the file is not `src/<fn>/handler.py`. |
| The dashboard load test fails with `No module named httpx` | Create `client/.venv` (section 3.4). |
| The dashboard shows "dashboard offline" | The server (`make dashboard`) is not running. |
| Red pills in the dashboard | The environment is down: `./setup.sh`. |

## 3.8 AWS mode (not tested)

AWS Academy was not enabled, so this mode **was not executed**. It is written for the Learner Lab
constraints:

```bash
export USE_EMULATOR=false
export TF_VAR_lab_role_arn=arn:aws:iam::<account>:role/LabRole
export TF_VAR_db_password='<strong password>'
./setup.sh                      # creates RDS (~10 min), applies the schema and writes .env.generated
USE_EMULATOR=false ./teardown.sh
```

Next: [Cases and demos](04-cases-and-demos.md).
