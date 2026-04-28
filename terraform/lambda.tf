
data "archive_file" "lambda_zip" {
  type        = "zip"
  source_dir  = "../lambda"
  output_path = "lambda.zip"
}

resource "aws_lambda_function" "ai_ops" {
  function_name = "ai-ops-agent"
  role          = aws_iam_role.lambda_role.arn
  handler       = "orchestrator.lambda_handler"
  runtime       = "python3.11"

  filename         = data.archive_file.lambda_zip.output_path
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256

  timeout = 60

  environment {
    variables = {
      ANTHROPIC_API_KEY                = var.anthropic_api_key
      ANTHROPIC_MODEL                  = var.anthropic_model
      REMEDIATION_CONFIDENCE_THRESHOLD = tostring(var.remediation_confidence_threshold)
    }
  }
}
