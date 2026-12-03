# Public REST API (contracts/openapi.yaml):
#   POST /v1/payments
#   GET  /v1/payments/{payment_id}
# Both use AWS_PROXY integration to t5-payment-api.

resource "aws_api_gateway_rest_api" "payments" {
  name        = "t5-payments-api"
  description = "UC-01 Make a Payment prototype"

  # In Floci, pins the ID so the URL does not change between deployments.
  tags = var.use_emulator ? { "floci:override-id" = "t5api" } : {}

  endpoint_configuration {
    types = ["REGIONAL"]
  }

  # Floci consumes the floci:override-id tag and does not return it; without this every apply
  # would see a tag change and force an API redeploy.
  lifecycle {
    ignore_changes = [tags, tags_all]
  }
}

resource "aws_api_gateway_resource" "v1" {
  rest_api_id = aws_api_gateway_rest_api.payments.id
  parent_id   = aws_api_gateway_rest_api.payments.root_resource_id
  path_part   = "v1"
}

resource "aws_api_gateway_resource" "payments" {
  rest_api_id = aws_api_gateway_rest_api.payments.id
  parent_id   = aws_api_gateway_resource.v1.id
  path_part   = "payments"
}

resource "aws_api_gateway_resource" "payment_id" {
  rest_api_id = aws_api_gateway_rest_api.payments.id
  parent_id   = aws_api_gateway_resource.payments.id
  path_part   = "{payment_id}"
}

locals {
  api_methods = {
    create_payment = { resource_id = aws_api_gateway_resource.payments.id, http_method = "POST" }
    get_payment    = { resource_id = aws_api_gateway_resource.payment_id.id, http_method = "GET" }
  }
}

resource "aws_api_gateway_method" "m" {
  for_each = local.api_methods

  rest_api_id   = aws_api_gateway_rest_api.payments.id
  resource_id   = each.value.resource_id
  http_method   = each.value.http_method
  authorization = "NONE" # authentication (DS-08) is out of scope for the vertical slice
}

resource "aws_api_gateway_integration" "m" {
  for_each = local.api_methods

  rest_api_id             = aws_api_gateway_rest_api.payments.id
  resource_id             = each.value.resource_id
  http_method             = aws_api_gateway_method.m[each.key].http_method
  type                    = "AWS_PROXY"
  integration_http_method = "POST"
  uri                     = aws_lambda_function.fn["payment_api"].invoke_arn
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn["payment_api"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.payments.execution_arn}/*/*"
}

resource "aws_api_gateway_deployment" "payments" {
  rest_api_id = aws_api_gateway_rest_api.payments.id

  # Redeploy when routes or integrations change. Stable fields only: hashing the whole objects
  # includes attributes filled in by refresh and would force a redeploy on every plan.
  triggers = {
    redeploy = sha1(jsonencode([
      aws_api_gateway_resource.payments.id,
      aws_api_gateway_resource.payment_id.id,
      [for k, m in aws_api_gateway_method.m : [k, m.id, m.http_method, m.authorization]],
      [for k, i in aws_api_gateway_integration.m : [k, i.id, i.type, i.uri]],
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "dev" {
  rest_api_id   = aws_api_gateway_rest_api.payments.id
  deployment_id = aws_api_gateway_deployment.payments.id
  stage_name    = "dev"
}
