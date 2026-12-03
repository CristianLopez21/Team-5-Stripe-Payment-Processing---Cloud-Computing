# One least-privilege role per function. AWS Academy does not allow creating roles:
# var.lab_role_arn (LabRole) is passed instead and these resources are not created.

locals {
  create_roles = var.lab_role_arn == ""

  sqs_consume = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"]

  # Function-specific permissions, in addition to writing logs.
  function_statements = {
    payment_api = [
      { actions = ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"], resources = [aws_dynamodb_table.idempotency.arn] },
      { actions = ["sqs:SendMessage"], resources = [aws_sqs_queue.main["payment_events"].arn] },
      { actions = ["lambda:InvokeFunction"], resources = [aws_lambda_function.fn["fraud_scoring"].arn, aws_lambda_function.fn["bank_sim"].arn] },
    ]
    fraud_scoring = []
    bank_sim      = []
    outbox_relay = [
      { actions = ["sqs:SendMessage"], resources = [aws_sqs_queue.main["payment_events"].arn] },
    ]
    ledger_worker = [
      { actions = local.sqs_consume, resources = [aws_sqs_queue.main["payment_events"].arn] },
      { actions = ["sqs:SendMessage"], resources = [aws_sqs_queue.main["notifications"].arn] },
    ]
    webhook_worker = [
      { actions = local.sqs_consume, resources = [aws_sqs_queue.main["notifications"].arn] },
      { actions = ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:UpdateItem"], resources = [aws_dynamodb_table.webhook_deliveries.arn] },
    ]
  }

  role_arn = { for k, _ in local.functions : k => local.create_roles ? aws_iam_role.fn[k].arn : var.lab_role_arn }
}

data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "fn" {
  for_each = local.create_roles ? local.functions : {}

  name               = "${each.value.name}-role"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

data "aws_iam_policy_document" "fn" {
  for_each = local.create_roles ? local.functions : {}

  statement {
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["*"]
  }

  dynamic "statement" {
    for_each = local.function_statements[each.key]
    content {
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role_policy" "fn" {
  for_each = local.create_roles ? local.functions : {}

  name   = "${each.value.name}-policy"
  role   = aws_iam_role.fn[each.key].id
  policy = data.aws_iam_policy_document.fn[each.key].json
}
