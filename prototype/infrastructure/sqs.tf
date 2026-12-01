# Colas del camino asíncrono, cada una con su DLQ (contracts/resources.md).
# visibility 60 s y maxReceiveCount 5: un mensaje que falla de forma continua llega a la DLQ
# en ~5 minutos, que es justo el límite del Escenario C (BD caída 2–5 min).

locals {
  queues = {
    payment_events = "t5-payment-events"
    notifications  = "t5-notifications"
  }
}

resource "aws_sqs_queue" "dlq" {
  for_each = local.queues

  name                      = "${each.value}-dlq"
  message_retention_seconds = 1209600 # 14 días, para poder reprocesar con calma
}

resource "aws_sqs_queue" "main" {
  for_each = local.queues

  name                       = each.value
  visibility_timeout_seconds = 60
  message_retention_seconds  = 345600 # 4 días

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = 5
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  for_each = local.queues

  queue_url = aws_sqs_queue.dlq[each.key].id
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.main[each.key].arn]
  })
}
