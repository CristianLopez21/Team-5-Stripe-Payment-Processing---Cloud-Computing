# AWS provider. With use_emulator = true every call goes to Floci;
# with false the regular credentials (AWS Academy) are used and none of this applies.

provider "aws" {
  region = var.region

  access_key                  = var.use_emulator ? "test" : null
  secret_key                  = var.use_emulator ? "test" : null
  skip_credentials_validation = var.use_emulator
  skip_metadata_api_check     = var.use_emulator
  skip_requesting_account_id  = var.use_emulator

  dynamic "endpoints" {
    for_each = var.use_emulator ? [1] : []
    content {
      apigateway       = var.emulator_endpoint
      cloudwatch       = var.emulator_endpoint
      cloudwatchevents = var.emulator_endpoint
      cloudwatchlogs   = var.emulator_endpoint
      dynamodb         = var.emulator_endpoint
      iam              = var.emulator_endpoint
      lambda           = var.emulator_endpoint
      rds              = var.emulator_endpoint
      sqs              = var.emulator_endpoint
      sts              = var.emulator_endpoint
    }
  }

  default_tags {
    tags = {
      Project = "t5-stripe-prototype"
      Owner   = "team5"
    }
  }
}
