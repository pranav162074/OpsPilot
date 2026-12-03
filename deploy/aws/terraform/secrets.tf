# The application's own secrets (ADMIN_TOKEN, METRICS_TOKEN, INTEGRATIONS_KEY, and
# GEMINI_API_KEY if you add one). Terraform creates the empty secret only: the machine fills
# in generated values on its first deploy, so no secret value is ever in Terraform's state.
# Add a model key with ../set-secret.sh. Deleted at once on destroy (no recovery window), so
# the name can be reused by the next demo.
resource "aws_secretsmanager_secret" "app" {
  name                    = "${var.name}/app"
  description             = "OpsPilot's application secrets; filled in by the first deploy"
  recovery_window_in_days = 0
}

# What the machine needs to know to deploy, none of it secret: where the database, buckets
# and images are, and which secrets to read
resource "aws_ssm_parameter" "config" {
  name = "/${var.name}/config"
  type = "String"
  value = jsonencode({
    region           = var.region
    db_host          = aws_db_instance.main.address
    db_port          = aws_db_instance.main.port
    db_name          = aws_db_instance.main.db_name
    db_secret_arn    = aws_db_instance.main.master_user_secret[0].secret_arn
    app_secret_arn   = aws_secretsmanager_secret.app.arn
    documents_bucket = aws_s3_bucket.this["documents"].id
    registry         = split("/", aws_ecr_repository.this["api"].repository_url)[0]
    api_repository   = aws_ecr_repository.this["api"].repository_url
    web_repository   = aws_ecr_repository.this["web"].repository_url
  })
}
