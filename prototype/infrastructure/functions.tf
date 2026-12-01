# Catálogo de las 6 Lambdas (contracts/resources.md). Es la única fuente de nombres,
# tamaños y variables de entorno: iam.tf, lambda.tf y los demás archivos lo leen de aquí.

locals {
  # Variables comunes a todas las funciones. AWS_REGION la pone Lambda automáticamente.
  common_env = merge(
    { LOG_LEVEL = var.log_level },
    var.use_emulator ? { AWS_ENDPOINT_URL = var.emulator_endpoint_internal } : {},
  )

  db_env = {
    DB_HOST     = var.use_emulator ? var.db_host : try(aws_db_instance.payments[0].address, "")
    DB_PORT     = "5432"
    DB_NAME     = var.db_name
    DB_USER     = var.db_user
    DB_PASSWORD = var.db_password
  }

  functions = {
    payment_api = {
      name    = "t5-payment-api"
      timeout = 15
      env = merge(local.db_env, {
        TABLE_IDEMPOTENCY = aws_dynamodb_table.idempotency.name
        QUEUE_EVENTS_URL  = aws_sqs_queue.main["payment_events"].url
        FRAUD_FN          = "t5-fraud-scoring"
        BANK_FN           = "t5-bank-sim"
        BANK_TIMEOUT_MS   = tostring(var.bank_timeout_ms)
      })
    }
    fraud_scoring = {
      name    = "t5-fraud-scoring"
      timeout = 10
      env     = {}
    }
    bank_sim = {
      name    = "t5-bank-sim"
      timeout = 10
      env = {
        BANK_LATENCY_MS   = tostring(var.bank_latency_ms)
        BANK_ERROR_RATE   = tostring(var.bank_error_rate)
        BANK_TIMEOUT_RATE = tostring(var.bank_timeout_rate)
      }
    }
    outbox_relay = {
      name    = "t5-outbox-relay"
      timeout = 10
      env = merge(local.db_env, {
        QUEUE_EVENTS_URL = aws_sqs_queue.main["payment_events"].url
        OUTBOX_MIN_AGE_S = tostring(var.outbox_min_age_s)
      })
    }
    ledger_worker = {
      name    = "t5-ledger-worker"
      timeout = 10
      env = merge(local.db_env, {
        QUEUE_NOTIFICATIONS_URL = aws_sqs_queue.main["notifications"].url
      })
    }
    webhook_worker = {
      name    = "t5-webhook-worker"
      timeout = 10
      env = {
        TABLE_WEBHOOK_DELIVERIES = aws_dynamodb_table.webhook_deliveries.name
        WEBHOOK_ENDPOINT         = var.webhook_endpoint
        WEBHOOK_SECRET           = var.webhook_secret
      }
    }
  }
}
