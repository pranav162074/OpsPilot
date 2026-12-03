# Plans and "applies" against a mock AWS (no account, no network, no cost), then checks the
# security properties this configuration promises. Run: terraform test (from deploy/aws/terraform)

mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-south-1a", "ap-south-1b", "ap-south-1c"] }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_db_instance" {
    defaults = {
      address = "opspilot.abc.ap-south-1.rds.amazonaws.com"
      port    = 5432
      master_user_secret = [{
        secret_arn    = "arn:aws:secretsmanager:ap-south-1:111122223333:secret:rds!db-1"
        kms_key_id    = "alias/aws/secretsmanager"
        secret_status = "active"
      }]
    }
  }
  mock_resource "aws_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:ap-south-1:111122223333:repository/opspilot-api"
      repository_url = "111122223333.dkr.ecr.ap-south-1.amazonaws.com/opspilot-api"
    }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::opspilot-bucket" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_instance" {
    defaults = { arn = "arn:aws:ec2:ap-south-1:111122223333:instance/i-0abc" }
  }
  mock_resource "aws_secretsmanager_secret" {
    defaults = { arn = "arn:aws:secretsmanager:ap-south-1:111122223333:secret:opspilot/app" }
  }
  mock_resource "aws_ssm_parameter" {
    defaults = { arn = "arn:aws:ssm:ap-south-1:111122223333:parameter/opspilot/config" }
  }
}

variables {
  allowed_cidrs = ["203.0.113.7/32"]
}

run "secure_by_default" {
  command = apply

  # The database: private, encrypted, its password managed by RDS (not in state)
  assert {
    condition     = aws_db_instance.main.publicly_accessible == false && aws_db_instance.main.storage_encrypted
    error_message = "The database must be private and encrypted"
  }
  assert {
    condition     = aws_db_instance.main.manage_master_user_password == true && aws_db_instance.main.password == null
    error_message = "RDS must manage the master password; none may be in Terraform"
  }
  assert {
    condition     = alltrue([for s in aws_subnet.private : s.map_public_ip_on_launch == false]) && length(aws_route_table.private.route) == 0
    error_message = "The database subnets must have no route to the internet"
  }

  # In from the internet: port 80 from the given addresses, nothing else
  assert {
    condition = alltrue([
      for r in aws_vpc_security_group_ingress_rule.http :
      r.from_port == 80 && r.to_port == 80 && r.cidr_ipv4 == "203.0.113.7/32"
    ]) && length(aws_vpc_security_group_ingress_rule.http) == 1
    error_message = "Only port 80, only from allowed_cidrs"
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.db_from_node.referenced_security_group_id == aws_security_group.node.id
    error_message = "PostgreSQL only from the machine"
  }

  # The machine: no SSH (no key, port 22 closed above), IMDSv2 only, encrypted disk
  assert {
    condition     = aws_instance.node.metadata_options[0].http_tokens == "required"
    error_message = "IMDSv2 must be required"
  }
  assert {
    condition     = aws_instance.node.root_block_device[0].encrypted
    error_message = "The disk must be encrypted"
  }

  # Buckets: private, encrypted, TLS only
  assert {
    condition = alltrue([
      for b in aws_s3_bucket_public_access_block.this :
      b.block_public_acls && b.block_public_policy && b.ignore_public_acls && b.restrict_public_buckets
    ])
    error_message = "Every bucket must block public access"
  }
  assert {
    condition = alltrue([
      for p in aws_s3_bucket_policy.tls_only :
      jsondecode(p.policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false" &&
      jsondecode(p.policy).Statement[0].Effect == "Deny"
    ])
    error_message = "Every bucket must refuse plain HTTP"
  }

  # Images: tags can't be overwritten, scanned on push
  assert {
    condition = alltrue([
      for r in aws_ecr_repository.this :
      r.image_tag_mutability == "IMMUTABLE" && r.image_scanning_configuration[0].scan_on_push
    ])
    error_message = "ECR tags must be immutable and scanned"
  }

  # GitHub: only this repository's "aws" environment can assume the deploy role
  assert {
    condition = (jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"]
    == "repo:pranav162074/OpsPilot:environment:aws")
    error_message = "The deploy role must trust exactly one repository and environment"
  }
  assert {
    condition = (jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"]
    == "sts.amazonaws.com")
    error_message = "The token must be meant for AWS"
  }
  # ...and it can't read secrets, or do anything on a wildcard but log in to ECR and
  # follow its own commands
  assert {
    condition     = !strcontains(aws_iam_role_policy.deploy.policy, "secretsmanager") && !strcontains(aws_iam_role_policy.deploy.policy, "rds:")
    error_message = "The deploy role must not reach secrets or the database"
  }
  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement :
      s.Resource != "*" || contains(["EcrLogin", "FollowTheDeploy"], s.Sid)
    ])
    error_message = "Wildcard resources only where AWS offers nothing narrower"
  }
  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.node.policy).Statement :
      s.Resource != "*" || s.Sid == "EcrLogin"
    ])
    error_message = "The machine's role: wildcard resources only for the ECR login"
  }

  # Destroyable: nothing blocks teardown, nothing lingers
  assert {
    condition     = !aws_db_instance.main.deletion_protection && aws_db_instance.main.skip_final_snapshot
    error_message = "The demo database must be destroyable without a snapshot"
  }
  assert {
    condition     = alltrue([for b in aws_s3_bucket.this : b.force_destroy]) && alltrue([for r in aws_ecr_repository.this : r.force_delete])
    error_message = "Buckets and repositories must empty on destroy"
  }
  assert {
    condition     = aws_secretsmanager_secret.app.recovery_window_in_days == 0
    error_message = "The app secret must go at once, so the next demo can reuse its name"
  }
  assert {
    condition     = length(aws_budgets_budget.monthly) == 0
    error_message = "No budget unless an email is given"
  }

  # What the machine reads to deploy
  assert {
    condition     = jsondecode(aws_ssm_parameter.config.value).db_secret_arn == "arn:aws:secretsmanager:ap-south-1:111122223333:secret:rds!db-1"
    error_message = "The config parameter must point at the RDS-managed secret"
  }
  assert {
    condition     = output.github_variables.AWS_REGION == "ap-south-1"
    error_message = "Outputs the variables the workflow needs"
  }
}

run "uses_an_existing_github_provider" {
  command = apply
  variables {
    create_github_oidc_provider = false
  }
  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "Must not create a second GitHub provider"
  }
  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Principal.Federated == "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
    error_message = "Must trust the existing provider"
  }
}

run "budget_with_an_email" {
  command = apply
  variables {
    budget_email = "me@example.com"
  }
  assert {
    condition     = length(aws_budgets_budget.monthly) == 1 && aws_budgets_budget.monthly[0].limit_amount == "15"
    error_message = "A budget when an email is given"
  }
}

run "needs_allowed_cidrs" {
  command = plan
  variables {
    allowed_cidrs = []
  }
  expect_failures = [var.allowed_cidrs]
}

run "refuses_an_open_door_by_mistake" {
  command = plan
  variables {
    allowed_cidrs = ["not-an-address"]
  }
  expect_failures = [var.allowed_cidrs]
}

run "refuses_a_bad_repository" {
  command = plan
  variables {
    github_repository = "not a repository"
  }
  expect_failures = [var.github_repository]
}
