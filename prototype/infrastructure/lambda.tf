# Las 6 funciones. El código sale de build/<carpeta>.zip, que genera scripts/package_lambdas.sh
# a partir de src/<carpeta>/ (P2 y P3 son dueños del código; este archivo no lo conoce).

resource "aws_lambda_function" "fn" {
  for_each = local.functions

  function_name    = each.value.name
  role             = local.role_arn[each.key]
  runtime          = "python3.12"
  handler          = "handler.handler"
  memory_size      = 256
  timeout          = each.value.timeout
  filename         = "${var.build_dir}/${each.key}.zip"
  source_code_hash = filebase64sha256("${var.build_dir}/${each.key}.zip")

  environment {
    variables = merge(local.common_env, each.value.env)
  }
}

# SQS -> ledger-worker. ReportBatchItemFailures: solo se reintentan los mensajes que fallaron.
resource "aws_lambda_event_source_mapping" "ledger_worker" {
  event_source_arn        = aws_sqs_queue.main["payment_events"].arn
  function_name           = aws_lambda_function.fn["ledger_worker"].arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]

  # AWS valida al crear el mapping que el rol ya pueda leer la cola.
  depends_on = [aws_iam_role_policy.fn]
}

# SQS -> webhook-worker.
resource "aws_lambda_event_source_mapping" "webhook_worker" {
  event_source_arn        = aws_sqs_queue.main["notifications"].arn
  function_name           = aws_lambda_function.fn["webhook_worker"].arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]

  # AWS valida al crear el mapping que el rol ya pueda leer la cola.
  depends_on = [aws_iam_role_policy.fn]
}
