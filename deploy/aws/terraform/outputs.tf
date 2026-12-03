output "name" {
  value = var.name
}

output "url" {
  description = "The dashboard (and the API under /v1), once the first deploy has run."
  value       = "http://${aws_eip.node.public_ip}"
}

output "instance_id" {
  value = aws_instance.node.id
}

output "shell" {
  description = "A shell on the machine, through Session Manager (needs the AWS CLI's session-manager-plugin)."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.node.id}"
}

output "github_variables" {
  description = "Repository variables the deploy workflow reads (gh variable set NAME --body VALUE). Not secrets."
  value = {
    AWS_REGION             = var.region
    AWS_DEPLOY_ROLE_ARN    = aws_iam_role.deploy.arn
    OPSPILOT_DEPLOY_BUCKET = aws_s3_bucket.this["deploy"].id
    OPSPILOT_INSTANCE_ID   = aws_instance.node.id
    OPSPILOT_API_REPO      = aws_ecr_repository.this["api"].repository_url
    OPSPILOT_WEB_REPO      = aws_ecr_repository.this["web"].repository_url
  }
}

output "app_secret" {
  description = "Where ADMIN_TOKEN and the other application secrets are (after the first deploy)."
  value       = aws_secretsmanager_secret.app.name
}

output "database" {
  value = aws_db_instance.main.address
}
