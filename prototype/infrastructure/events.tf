# Periodic outbox sweep: every minute, publishes the events that payment-api failed to send.
resource "aws_cloudwatch_event_rule" "outbox_relay" {
  name                = "t5-outbox-relay-schedule"
  description         = "Invokes t5-outbox-relay every minute"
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
