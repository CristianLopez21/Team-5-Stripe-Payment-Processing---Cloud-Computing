"""Renders every cloud diagram of Delivery 4 and of the prototype with the AWS Architecture Icons.

    python3 delivery_4/diagrams/render_diagrams.py          # needs matplotlib

Each diagram is written twice: <name>.png in English (report, presentation, docs/en) and
<name>.es.png in Spanish (docs/es only, the team's internal documentation).
"""
from __future__ import annotations

import sys
from pathlib import Path

from awsdraw import HIGHLIGHT, Diagram, Sequence

OUT = Path(__file__).resolve().parent
LANG = "en"


def T(en: str, es: str) -> str:
    return en if LANG == "en" else es


def out(name: str) -> Path:
    return OUT / (f"{name}.png" if LANG == "en" else f"{name}.es.png")


# --------------------------------------------------------------------------- prototype slice
def prototype_slice():
    d = Diagram(21.6, 9.75)
    c = {i: 3.3 + (i - 1) * 2.35 for i in range(1, 9)}
    r1, r2, r3, r0 = 8.1, 6.0, 3.95, 1.45
    d.group(1.85, 0.3, 21.35, 9.6, "datacenter",
            T("Developer machine · Docker Compose (prototype/docker-compose.yml)",
              "Máquina del desarrollador · Docker Compose (prototype/docker-compose.yml)"))
    d.group(2.05, 2.75, 21.15, 9.0, "aws_cloud",
            T("AWS APIs emulated by Floci · localhost:4566 · 42 resources created by Terraform · every name carries the t5- prefix",
              "APIs de AWS emuladas por Floci · localhost:4566 · 42 recursos creados por Terraform · todos los nombres llevan el prefijo t5-"))
    d.node("client", 1.0, r2, "client", T("Client\ncurl · client/\ndashboard", "Cliente\ncurl · client/\ndashboard"))
    d.node("apigw", c[1], r2, "api_gateway", T("API Gateway\nREST t5api · dev", "API Gateway\nREST t5api · dev"))
    d.node("api", c[2], r2, "lambda", "payment-api\nPython 3.12 · 256 MB")
    d.node("idem", c[2], r1, "dynamodb", T("idempotency\nDynamoDB · TTL 24 h", "idempotency\nDynamoDB · TTL 24 h"))
    d.node("fraud", c[3], r1, "lambda", T("fraud-scoring\ntimeout 0.3 s", "fraud-scoring\ntimeout 0.3 s"))
    d.node("bank", c[4], r1, "lambda", T("bank-sim\ntimeout 3 s", "bank-sim\ntimeout 3 s"))
    d.node("qe", c[5], r2, "sqs_queue", T("payment-events\nSQS · visibility 60 s", "payment-events\nSQS · visibilidad 60 s"))
    d.node("dlqe", c[5], r1, "sqs_queue", "payment-events-dlq\nDLQ")
    d.node("ledger", c[6], r2, "lambda", T("ledger-worker\nidempotent consumer", "ledger-worker\nconsumidor idempotente"))
    d.node("qn", c[7], r2, "sqs_queue", "notifications\nSQS")
    d.node("dlqn", c[7], r1, "sqs_queue", "notifications-dlq\nDLQ")
    d.node("eb", c[3], r3, "eventbridge", T("EventBridge rule\nrate(1 minute)", "Regla EventBridge\nrate(1 minute)"))
    d.node("relay", c[4], r3, "lambda", T("outbox-relay\nunsent outbox rows", "outbox-relay\nfilas sin sent_at"))
    d.node("hook", c[7], r3, "lambda", T("webhook-worker\nHMAC · backoff 30-240 s", "webhook-worker\nHMAC · backoff 30-240 s"))
    d.node("deliv", c[8], r3, "dynamodb", T("webhook-deliveries\nDynamoDB", "webhook-deliveries\nDynamoDB"))
    d.node("logs", c[8], r1, "cloudwatch_logs", T("CloudWatch Logs\none group per Lambda", "CloudWatch Logs\nun grupo por Lambda"))
    d.node("pg", c[4], r0, "rds", T("t5-postgres container\nPostgreSQL 16 (stands in for RDS)",
                                    "contenedor t5-postgres\nPostgreSQL 16 (en lugar de RDS)"))
    d.node("rcv", c[7], r0, "server", T("t5-webhook-receiver\nseller endpoint :8080", "t5-webhook-receiver\nvendedor :8080"))

    d.edge("client:e", "apigw:w", label=T("POST /v1/payments\nIdempotency-Key", "POST /v1/payments\nIdempotency-Key"),
           label_dy=0.42)
    d.edge("apigw:e", "api:w")
    d.edge("api:n", "idem:s", label=T("lease 20 s", "lease 20 s"))
    bus = r2 + 0.27
    d.edge("api:e+0.27", "fraud:s", via=[(c[3], bus)])
    d.edge("api:e+0.27", "bank:s", via=[(c[4], bus)])
    d.edge("api:e", "qe:w", dashed=True, label=T("direct publish", "publicación directa"))
    d.edge("api:s", "pg:w", via=[(c[2], r0)], label=T("1 transaction:\npayments + outbox", "1 transacción:\npayments + outbox"),
           label_at=(c[2], 2.3))
    d.edge("eb:e", "relay:w", label=T("every 1 min", "cada 1 min"), label_dy=0.3)
    d.edge("pg:n", "relay:s", label=T("rows without\nsent_at", "filas sin\nsent_at"), label_dx=0.75)
    d.edge("relay:e", "qe:s", via=[(c[5], r3)], dashed=True)
    d.edge("qe:n", "dlqe:s", dashed=True, label=T("5 failed\nreceives", "5 recepciones\nfallidas"))
    d.edge("qe:e", "ledger:w", dashed=True)
    d.edge("ledger:s", "pg:e", via=[(c[6], r0)], label=T("journal + entries\nprocessed_events", "journal + entries\nprocessed_events"),
           label_at=(c[6], 2.3))
    d.edge("ledger:e", "qn:w", dashed=True)
    d.edge("qn:n", "dlqn:s", dashed=True, label=T("5 failed\nreceives", "5 recepciones\nfallidas"))
    d.edge("qn:s", "hook:n", dashed=True)
    d.edge("hook:e", "deliv:w")
    d.edge("hook:s", "rcv:n", label=T("POST + Stripe-Signature", "POST + Stripe-Signature"))
    d.legend_line(18.2, 1.65, T("synchronous call", "llamada síncrona"))
    d.legend_line(18.2, 1.15, T("asynchronous message", "mensaje asíncrono"), dashed=True)
    return d.save(out("prototype_slice"))


# --------------------------------------------------------------------------- revised production architecture
def revised_architecture():
    d = Diagram(22.4, 15.2, bottom=-0.75)
    Y = 1.0
    d.node("client", 1.25, 13.95, "users", T("Merchant client\nretries 503 with\nthe same key\n+ Retry-After",
                                              "Cliente comercio\nreintenta 503\ncon la misma key\n+ Retry-After"),
           highlight=True)
    d.group(2.75, Y - 0.7, 22.2, 15.05, "aws_cloud", "AWS Cloud")
    d.node("r53", 4.6, 13.95, "route53", "Route 53\nlatency + health checks")
    d.node("cf", 7.4, 13.95, "cloudfront", "CloudFront\nTLS edge")
    d.node("waf", 10.0, 13.95, "waf", "AWS WAF\nrate limits")
    d.node("shield", 12.4, 13.95, "shield", "Shield\nAdvanced")
    d.edge("client:e", "r53:w")
    d.edge("r53:e", "cf:w")
    d.edge("waf:w", "cf:e", dashed=True, label=T("protects", "protege"))
    d.edge("shield:w", "waf:e", dashed=True)
    d.group(2.95, Y - 0.5, 22.0, 12.85, "region", T("Region us-east-1 · one Delivery 3 regional cell",
                                                     "Región us-east-1 · una celda regional de la Entrega 3"))
    d.node("apigw", 7.4, Y + 10.85, "api_gateway", T("API Gateway\nVPC Link", "API Gateway\nVPC Link"))
    d.edge("cf:s", "apigw:n")
    d.group(3.15, Y - 0.3, 15.75, Y + 10.0, "vpc", "VPC 10.0.0.0/16")
    names = (("a", 5.25, True), ("b", 9.45, False), ("c", 13.65, False))
    for az, x, writer in names:
        d.group(x - 1.95, Y - 0.1, x + 1.95, Y + 9.55, "az", T(f"Availability Zone {az}", f"Zona de disponibilidad {az}"))
        d.group(x - 1.8, Y + 7.8, x + 1.8, Y + 9.15, "public", T("Public subnet", "Subred pública"))
        d.node(f"alb{az}", x, Y + 8.4, "alb", T("ALB node", "Nodo ALB"), size=0.55)
        d.group(x - 1.8, Y + 4.25, x + 1.8, Y + 7.6, "private", T("Private subnet · app", "Subred privada · app"))
        d.node(f"api{az}", x - 0.85, Y + 6.35, "fargate", T("API tasks\nedge, payment,\nfraud", "Tareas API\nedge, payment,\nfraud"), size=0.55)
        d.node(f"wrk{az}", x + 0.85, Y + 6.35, "fargate", T("Workers\nledger,\nwebhook", "Workers\nledger,\nwebhook"), size=0.55)
        d.group(x - 1.8, Y + 0.05, x + 1.8, Y + 4.05, "private", T("Private subnet · data", "Subred privada · datos"))
        d.node(f"proxy{az}", x - 0.85, Y + 3.0, "rds_proxy", "RDS Proxy", size=0.55)
        d.node(f"msk{az}", x + 0.85, Y + 3.0, "msk", T("MSK broker", "Broker MSK"), size=0.55)
        d.node(f"aur{az}", x - 0.85, Y + 1.0, "aurora", T("Aurora writer", "Aurora writer") if writer else
               T("Aurora replica", "Aurora réplica"), size=0.55)
        d.edge(f"alb{az}:s", f"api{az}:n", via=[(x, Y + 7.45), (x - 0.85, Y + 7.45)])
        d.edge(f"api{az}:s", f"proxy{az}:n")
        d.edge(f"proxy{az}:s", f"aur{az}:n")
        d.edge(f"msk{az}:n", f"wrk{az}:s", dashed=True)
    d.edge("apigw:s", "albb:n", via=[(7.4, Y + 9.6), (9.45, Y + 9.6)], label=T("private integration", "integración privada"),
           label_at=(8.4, Y + 9.6))
    d.edge("aura:e", "aurb:w", dashed=True, both=True, label=T("6-copy storage", "almacenamiento 6 copias"), label_dy=0.25)
    d.edge("aurb:e", "aurc:w", dashed=True, both=True)
    # regional services
    d.group(16.0, Y - 0.3, 21.8, Y + 10.0, "generic", T("Regional services", "Servicios regionales"))
    lx, rx = 17.45, 20.35
    rows = [Y + 8.55, Y + 6.75, Y + 4.95, Y + 3.15, Y + 1.35]
    d.node("ddb", lx, rows[0], "dynamodb", T("DynamoDB\nidempotency, deliveries", "DynamoDB\nidempotency, deliveries"), size=0.55)
    d.node("sqs", lx, rows[1], "sqs_queue", T("SQS\nwork queues + DLQs", "SQS\ncolas + DLQs"), size=0.55)
    d.node("cdc", lx, rows[2], "msk_connect", T("MSK Connect\nDebezium outbox CDC", "MSK Connect\nDebezium outbox CDC"), size=0.55)
    d.node("arc", lx, rows[3], "arc", T("ARC zonal shift\n+ autoshift", "ARC zonal shift\n+ autoshift"), size=0.55, highlight=True)
    d.node("fis", lx, rows[4], "fis", T("AWS FIS\nmonthly game day A/B/C", "AWS FIS\ngame day mensual A/B/C"), size=0.55, highlight=True)
    d.node("sched", rx, rows[0], "eventbridge", T("Webhook retry\nscheduler 72 h", "Planificador de\nreintentos 72 h"), size=0.55, highlight=True)
    d.node("alarm", rx, rows[1], "cloudwatch_alarm", T("CloudWatch\nDLQ depth alarms", "CloudWatch\nalarmas de DLQ"), size=0.55, highlight=True)
    d.node("kms", rx, rows[2], "kms", "KMS\nenvelope keys", size=0.55)
    d.node("hsm", rx, rows[3], "cloudhsm", T("CloudHSM\nPAN tokenization", "CloudHSM\ntokenización PAN"), size=0.55)
    d.node("sec", rx, rows[4], "secrets_manager", T("Secrets Manager\nwebhook secrets", "Secrets Manager\nsecretos de webhook"), size=0.55)
    d.edge((15.75, rows[0]), "ddb:w", label=T("VPC endpoint", "VPC endpoint"), label_dy=0.22)
    d.edge((15.75, rows[1]), "sqs:w", both=True)
    d.edge("arc:w", (15.75, rows[3]), dashed=True, color=HIGHLIGHT, label=T("shift away", "desviar AZ"), label_dy=0.22)
    d.edge("fis:w", (15.75, rows[4]), dashed=True, color=HIGHLIGHT, label=T("inject faults", "inyectar fallas"), label_dy=0.22)
    d.edge("sched:w", "ddb:e", dashed=True)
    d.edge("alarm:w", "sqs:e", dashed=True, label=T("watches", "vigila"), label_dy=0.22)
    d.legend_highlight(3.1, -0.35, T("change introduced by the Delivery 4 findings", "cambio introducido por los hallazgos de la Entrega 4"))
    d.note(9.9, -0.35, T("N-1: each AZ carries 50 % of the peak; any two AZs carry 100 %",
                          "N-1: cada AZ lleva el 50 % del pico; dos AZ cualesquiera llevan el 100 %"), box=False, size=7)
    d.legend_line(17.2, -0.35, T("request / write", "petición / escritura"))
    d.legend_line(19.6, -0.35, T("async / replication", "async / replicación"), dashed=True)
    return d.save(out("revised_architecture"))


# --------------------------------------------------------------------------- D3 -> prototype mapping
def d3_to_prototype():
    d = Diagram(17.0, 10.3)
    d.group(0.3, 1.45, 7.1, 10.05, "aws_cloud", T("Production design (Delivery 3)", "Diseño de producción (Entrega 3)"))
    d.group(9.9, 1.45, 16.7, 10.05, "aws_cloud", T("Prototype on Floci (Delivery 4)", "Prototipo en Floci (Entrega 4)"))
    rows = [
        (("alb", "ALB"), ("fargate", "ECS Fargate"), ("api_gateway", "API Gateway"), ("lambda", "6 Lambdas"),
         "ADR-D4-01", T("same contracts,\nother runtime", "mismos contratos,\notro runtime")),
        (("aurora", T("Aurora (sharded)", "Aurora (fragmentado)")), ("rds_proxy", "RDS Proxy"),
         ("rds", "PostgreSQL 16"), None, "ADR-D4-02", T("DS-02 + DS-04\nin 1 instance", "DS-02 + DS-04\nen 1 instancia")),
        (("msk", "MSK (Kafka)"), None, ("sqs_queue", "SQS"), ("sqs_queue", "DLQ"), "ADR-D4-03",
         T("dedup by\nevent_id", "dedup por\nevent_id")),
        (("msk_connect", "Debezium CDC"), None, ("eventbridge", "EventBridge 1 min"), ("lambda", "outbox-relay"),
         "ADR-D4-04", T("+ direct publish", "+ publicación directa")),
        (("eventbridge", T("retry scheduler", "planificador")), None, ("lambda", "webhook-worker"), ("sqs_queue", "DLQ + redrive"),
         "ADR-D4-05", T("72 h → 5 attempts\n30-60-120-240 s", "72 h → 5 intentos\n30-60-120-240 s")),
    ]
    for i, (l1, l2, r1, r2, adr, why) in enumerate(rows):
        y = 8.75 - i * 1.6
        lx = (2.3, 5.1) if l2 else (3.7,)
        rx = (11.9, 14.7) if r2 else (13.3,)
        for k, (spec, x) in enumerate(zip((l1, l2), lx)):
            if spec:
                d.node(f"l{i}{k}", x, y, spec[0], spec[1], size=0.6)
        for k, (spec, x) in enumerate(zip((r1, r2), rx)):
            if spec:
                d.node(f"r{i}{k}", x, y, spec[0], spec[1], size=0.6)
        d.edge((7.25, y), (9.75, y), label=f"{adr}\n{why}", label_at=(8.5, y + 0.05))
    d.note(8.5, 0.7, T("Unchanged between production and prototype: API and event contracts · idempotency with a lease ·\n"
                        "outbox in the same transaction · deduplication by event_id · double entry checked by a trigger · HMAC webhooks",
                        "Igual en producción y prototipo: contratos de API y eventos · idempotencia con lease ·\n"
                        "outbox en la misma transacción · deduplicación por event_id · partida doble con trigger · webhooks HMAC"),
           ha="center", size=7)
    return d.save(out("d3_to_prototype"))


# --------------------------------------------------------------------------- setup.sh pipeline
def setup_pipeline():
    steps = [
        ("toolkit", T("1 · checks\ndocker, terraform,\npython3, zip", "1 · revisa\ndocker, terraform,\npython3, zip")),
        ("servers", T("2 · docker compose up\nFloci, PostgreSQL,\nreceiver", "2 · docker compose up\nFloci, PostgreSQL,\nreceptor")),
        ("rds", T("3 · applies\nschema.sql", "3 · aplica\nschema.sql")),
        ("lambda", T("4 · packages\nsrc/* → build/*.zip", "4 · empaqueta\nsrc/* → build/*.zip")),
        ("grp_aws_cloud", T("5 · terraform apply\n42 resources", "5 · terraform apply\n42 recursos")),
        ("document", T("6 · writes\n.env.generated", "6 · escribe\n.env.generated")),
        ("api_gateway", T("7 · smoke test\nGET → 404", "7 · prueba de humo\nGET → 404")),
    ]
    d = Diagram(19.2, 2.45)
    for i, (icon, label) in enumerate(steps):
        d.node(f"s{i}", 1.4 + i * 2.75, 1.75, icon, label, size=0.62)
        if i:
            d.edge(f"s{i - 1}:e", f"s{i}:w")
    return d.save(out("setup_pipeline"))


# --------------------------------------------------------------------------- dashboard architecture
def dashboard_architecture():
    d = Diagram(20.4, 9.4, bottom=-0.35)
    d.node("nav", 1.3, 4.9, "client", T("Browser\nindex.html · app.js\ncharts.js", "Navegador\nindex.html · app.js\ncharts.js"))
    d.node("srv", 5.0, 4.9, "server", T("dashboard/server.py\n127.0.0.1:8090\nstandard library only", "dashboard/server.py\n127.0.0.1:8090\nsolo biblioteca estándar"))
    d.edge("nav:e", "srv:w", label="fetch /api/*", label_dy=0.25)
    d.group(8.3, 6.15, 20.1, 9.15, "aws_cloud", T("Floci · localhost:4566", "Floci · localhost:4566"))
    xs = [9.6, 12.0, 14.4, 16.6, 18.8]
    d.node("apigw", xs[0], 7.7, "api_gateway", T("API Gateway\n/v1/payments", "API Gateway\n/v1/payments"))
    d.node("lam", xs[1], 7.7, "lambda", T("Lambda\nInvoke (6 functions)", "Lambda\nInvoke (6 funciones)"))
    d.node("sqs", xs[2], 7.7, "sqs_queue", T("SQS\ndepths, DLQ redrive", "SQS\nprofundidad, redrive"))
    d.node("ddb", xs[3], 7.7, "dynamodb", T("DynamoDB\nwebhook deliveries", "DynamoDB\nentregas de webhook"))
    d.node("logs", xs[4], 7.7, "cloudwatch_logs", T("CloudWatch Logs\nfilter by trace_id", "CloudWatch Logs\nfiltro por trace_id"))
    d.node("pg", 9.6, 4.55, "rds", T("t5-postgres\ndocker exec psql", "t5-postgres\ndocker exec psql"))
    d.node("jobs", 9.6, 2.5, "toolkit", T("Jobs (fixed list)\ndemo, scenarios, tests,\nchaos A/B/C, load, redrive",
                                          "Jobs (lista fija)\ndemo, scenarios, tests,\ncaos A/B/C, carga, redrive"))
    d.node("ev", 9.6, 0.75, "folders", T("Evidence (read-only)\ndelivery_4/evidence/", "Evidencia (solo lectura)\ndelivery_4/evidence/"),
           size=0.5)
    bus = 6.9
    d.edge("srv:e", "apigw:w", via=[(bus, 4.9), (bus, 7.7)], label=T("POST/GET\npayments", "POST/GET\npagos"), label_at=(bus, 6.6))
    d.edge("srv:e", (13.2, 6.15), via=[(bus, 4.9), (bus, 5.75), (13.2, 5.75)],
           label=T("SQS, DynamoDB, Logs, Invoke", "SQS, DynamoDB, Logs, Invoke"), label_at=(10.9, 5.75))
    d.edge("srv:e", "pg:w", via=[(bus, 4.9), (bus, 4.55)], label=T("SQL", "SQL"), label_at=(8.1, 4.55))
    d.edge("srv:e", "jobs:w", via=[(bus, 4.9), (bus, 2.5)], label="subprocess", label_at=(8.1, 2.5))
    d.edge("srv:e", "ev:w", via=[(bus, 4.9), (bus, 0.75)], label=T("read", "lee"), label_at=(8.1, 0.75))
    d.edge("jobs:e", (17.0, 6.15), via=[(17.0, 2.5)], dashed=True,
           label=T("jobs drive the same APIs", "los jobs usan las mismas APIs"), label_at=(17.0, 4.3))
    return d.save(out("dashboard_architecture"))


# --------------------------------------------------------------------------- sequences
def sequence_sync():
    parts = [("C", "client", T("Client", "Cliente")), ("A", "api_gateway", "API Gateway"), ("P", "lambda", "payment-api"),
             ("D", "dynamodb", T("DynamoDB\nidempotency", "DynamoDB\nidempotency")), ("F", "lambda", "fraud-scoring"),
             ("B", "lambda", "bank-sim"), ("G", "rds", "PostgreSQL"), ("Q", "sqs_queue", "SQS\npayment-events")]
    steps = [
        ("m", "C", "A", "POST /v1/payments + Idempotency-Key"),
        ("m", "A", "P", T("invokes", "invoca")),
        ("m", "P", "D", T("conditional PutItem · lease 20 s", "PutItem condicional · lease 20 s")),
        ("alt", [
            (T("key exists and is completed", "la key existe y está completed"), [
                ("m", "D", "P", T("stored record", "registro guardado"), True),
                ("m", "P", "C", T("same response + Idempotent-Replayed: true", "misma respuesta + Idempotent-Replayed: true"), True)]),
            (T("same key, different body", "misma key, otro cuerpo"), [
                ("m", "P", "C", "409 idempotency_conflict", True)]),
        ]),
        ("m", "P", "G", "INSERT payments (status = processing)"),
        ("m", "P", "F", T("fraud score (timeout 0.3 s)", "puntaje de fraude (timeout 0.3 s)")),
        ("note", "P", "F", T("on failure: allow if amount < 50 000, otherwise review",
                             "si falla: allow si monto < 50 000, si no review")),
        ("alt", [(T("decision allow", "decisión allow"), [("m", "P", "B", T("authorization (timeout 3 s)", "autorización (timeout 3 s)"))])]),
        ("m", "P", "G", "BEGIN · UPDATE payments · INSERT outbox · COMMIT"),
        ("m", "P", "Q", T("SendMessage(event), sets outbox.sent_at", "SendMessage(evento), marca outbox.sent_at")),
        ("note", "P", "Q", T("if publishing fails, the outbox relay sends it within 1 min",
                             "si la publicación falla, el outbox relay la envía en ≤ 1 min")),
        ("m", "P", "D", T("status completed + stored response", "estado completed + respuesta guardada")),
        ("m", "P", "C", T("201 / 402 with the payment", "201 / 402 con el pago"), True),
    ]
    return Sequence(parts, steps).render(out("sequence_sync"))


def sequence_async():
    parts = [("Q", "sqs_queue", "SQS\npayment-events"), ("L", "lambda", "ledger-worker"), ("G", "rds", "PostgreSQL"),
             ("N", "sqs_queue", "SQS\nnotifications"), ("W", "lambda", "webhook-worker"),
             ("S", "server", T("Seller :8080", "Vendedor :8080")), ("D", "dynamodb", T("DynamoDB\ndeliveries", "DynamoDB\ndeliveries"))]
    steps = [
        ("m", "Q", "L", T("batch of events", "lote de eventos")),
        ("m", "L", "G", "BEGIN · INSERT processed_events (ledger_worker, event_id)"),
        ("alt", [
            (T("event_id already processed", "event_id ya procesado"), [
                ("m", "G", "L", T("conflict → duplicate, ignored", "conflicto → duplicado, se ignora"), True)]),
            (T("first time", "primera vez"), [
                ("m", "L", "G", "INSERT ledger_journals (UNIQUE event_id) + ledger_entries D/C"),
                ("note", "G", "G", T("deferred trigger: Σ debits = Σ credits or ROLLBACK",
                                     "trigger diferido: Σ débitos = Σ créditos o ROLLBACK")),
                ("m", "L", "G", "COMMIT")]),
        ]),
        ("m", "L", "N", T("event + ledger_journal_id", "evento + ledger_journal_id")),
        ("m", "N", "W", T("batch", "lote")),
        ("m", "W", "S", "POST /hook · Stripe-Signature: t=…,v1=HMAC-SHA256"),
        ("alt", [
            ("2xx", [("m", "W", "D", "status delivered")]),
            ("error", [("m", "W", "D", "status retrying · backoff 30, 60, 120, 240 s"),
                       ("note", "N", "W", T("after 5 receives the message goes to the DLQ",
                                            "tras 5 recepciones el mensaje va a la DLQ"))]),
        ]),
    ]
    return Sequence(parts, steps).render(out("sequence_async"))


ALL = (prototype_slice, revised_architecture, d3_to_prototype, setup_pipeline, dashboard_architecture,
       sequence_sync, sequence_async)


if __name__ == "__main__":
    only = set(sys.argv[1:])
    for lang in ("en", "es"):
        LANG = lang
        for fn in ALL:
            if not only or fn.__name__ in only:
                print(fn(), flush=True)
