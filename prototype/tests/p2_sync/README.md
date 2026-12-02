# P2 synchronous-path tests

The unit tests use mocks and do not require Docker:

```bash
python3 -m unittest discover -s prototype/tests/p2_sync -v
```

The integration tests require the local Floci and PostgreSQL stack from `prototype/setup.sh`.
They exercise the deployed API, validate stored outbox events against the event contract, check
idempotency and concurrent requests, recover stale reservations with and without a PostgreSQL
payment row, and verify database recovery:

```bash
P2_INTEGRATION=1 python3 -m unittest discover -s prototype/tests/p2_sync -v
```

The PostgreSQL-outage test is opt-in because it stops and restarts the local `t5-postgres`
container. Run it only against the prototype's disposable local environment:

```bash
P2_INTEGRATION=1 P2_TEST_DB_OUTAGE=1 \
  python3 -m unittest discover -s prototype/tests/p2_sync -v
```

Scenario A is a separate destructive experiment: `prototype/chaos/scenario_a.sh` uses
`tok_bank_timeout` to hold a request in flight, waits until its PostgreSQL row is `processing`,
terminates a `payment-api` Lambda container, retries with the same idempotency key after
`Retry-After`, and checks that no payment remains stuck or duplicated. It writes request data and
a summary under `delivery_4/evidence/chaos-a/`. Set `PAYMENT_TOKEN` to override the default
scenario token.
