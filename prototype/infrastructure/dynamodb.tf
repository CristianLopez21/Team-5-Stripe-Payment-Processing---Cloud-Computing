# DS-03 Idempotency Store (logical owner: P2). See contracts/dynamodb-tables.md.
resource "aws_dynamodb_table" "idempotency" {
  name         = "t5-idempotency"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "idempotency_key"

  attribute {
    name = "idempotency_key"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

# DS-09 Webhook deliveries (logical owner: P3).
resource "aws_dynamodb_table" "webhook_deliveries" {
  name         = "t5-webhook-deliveries"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "delivery_id"

  attribute {
    name = "delivery_id"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
