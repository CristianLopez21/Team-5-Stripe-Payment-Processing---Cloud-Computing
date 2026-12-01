# Barrido periódico del outbox: publica cada minuto los eventos que payment-api no logró enviar.
resource "aws_cloudwatch_event_rule" "outbox_relay" {
  name                = "t5-outbox-relay-schedule"
  description         = "Invoca t5-outbox-relay cada minuto"
  schedule_expression = "rate(1 minute)"
}

resource "aws_cloudwatch_event_target" "outbox_relay" {
  rule = aws_cloudwatch_event_rule.outbox_relay.name
  arn  = aws_lambda_function.fn["outbox_relay"].arn
}

resource "aws_lambda_permission" "outbox_relay_events" {
  statement_id  = "AllowEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn["outbox_relay"].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.outbox_relay.arn
}
