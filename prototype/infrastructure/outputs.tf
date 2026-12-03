output "api_base_url" {
  description = "Base API URL for the client (without the /v1/... path)."
  value = var.use_emulator ? (
    "${var.emulator_endpoint}/restapis/${aws_api_gateway_rest_api.payments.id}/${aws_api_gateway_stage.dev.stage_name}/_user_request_"
  ) : aws_api_gateway_stage.dev.invoke_url
}

output "api_id" {
  value = aws_api_gateway_rest_api.payments.id
}

output "queue_events_url" {
  value = aws_sqs_queue.main["payment_events"].url
}

output "queue_notifications_url" {
  value = aws_sqs_queue.main["notifications"].url
}

output "dlq_urls" {
  value = { for k, q in aws_sqs_queue.dlq : k => q.url }
}

output "function_names" {
  value = { for k, f in aws_lambda_function.fn : k => f.function_name }
}

output "db_host" {
  value = local.db_env.DB_HOST
}
