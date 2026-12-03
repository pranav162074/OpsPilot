# OpsPilot on AWS, for a demo: one EC2 machine running k3s (the same Kustomize manifests
# CI tests in kind), RDS for PostgreSQL with pgvector, S3 for original documents, ECR for
# the images, and a role GitHub Actions assumes through OIDC to deploy, with no stored keys.
#
# Built to be cheap and destroyed after: no NAT gateway (the machine sits in a public subnet,
# locked down by its security group), single-AZ database without deletion protection, buckets
# and repositories that empty on destroy. ../teardown.sh destroys it and checks nothing is
# left. Rough cost, Mumbai, on demand: about $1.40 a day (README "AWS").

data "aws_caller_identity" "current" {}

data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  tags = {
    Project   = var.name
    ManagedBy = "terraform"
    Purpose   = "demo"
  }
  account_id = data.aws_caller_identity.current.account_id
  # Two zones: RDS needs a subnet group spanning two, even for a single-AZ instance
  azs = slice(data.aws_availability_zones.available.names, 0, 2)
  # Globally unique names (S3) without a random provider: the account id
  suffix = "${local.account_id}-${var.region}"
}
