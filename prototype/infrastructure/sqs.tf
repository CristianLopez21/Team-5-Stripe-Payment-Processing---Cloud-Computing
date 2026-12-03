# Asynchronous-path queues, each with its own DLQ (contracts/resources.md).
# visibility 60 s and maxReceiveCount 5: a message that keeps failing reaches the DLQ
# in ~5 minutes, which is exactly the upper bound of Scenario C (database down 2–5 min).

locals {
  queues = {
    payment_events = "t5-payment-events"
    notifications  = "t5-notifications"
  }
}

resource "aws_sqs_queue" "dlq" {
  for_each = local.queues

  name                      = "${each.value}-dlq"
  message_retention_seconds = 1209600 # 14 days, to allow unhurried reprocessing
}

resource "aws_sqs_queue" "main" {
  for_each = local.queues

  name                       = each.value
  visibility_timeout_seconds = 60
  message_retention_seconds  = 345600 # 4 days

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
