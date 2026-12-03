terraform {
  # 1.11+: write-only arguments; 1.7+: mock providers in `terraform test`
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # State stays on the machine that runs `terraform apply` (a demo, destroyed after). For a
  # long-lived environment, put it in S3 with locking:
  #   backend "s3" { bucket = "...", key = "opspilot/terraform.tfstate", region = "ap-south-1", use_lockfile = true }
}

provider "aws" {
  region = var.region

  # Every resource carries these, so teardown.sh can prove nothing was left behind
  default_tags {
    tags = local.tags
  }
}
