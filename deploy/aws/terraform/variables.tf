variable "region" {
  description = "AWS region. Mumbai by default: closest to the people using it."
  type        = string
  default     = "ap-south-1"
}

variable "name" {
  description = "Prefix for every resource name, and the Project tag teardown looks for."
  type        = string
  default     = "opspilot"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}$", var.name))
    error_message = "Lowercase letters, digits and hyphens, 3 to 21 characters."
  }
}

variable "allowed_cidrs" {
  description = <<-EOT
    Who may open the dashboard (HTTP, port 80). No default on purpose: give your own
    address, for example ["203.0.113.7/32"] (`curl -s https://checkip.amazonaws.com`).
    Nothing else is open to the internet; there is no SSH (use Session Manager).
  EOT
  type        = list(string)

  validation {
    condition     = length(var.allowed_cidrs) > 0 && alltrue([for c in var.allowed_cidrs : can(cidrnetmask(c))])
    error_message = "One or more IPv4 CIDR blocks, such as 203.0.113.7/32."
  }
}

variable "github_repository" {
  description = "The repository whose workflow may deploy (owner/name)."
  type        = string
  default     = "pranav162074/OpsPilot"

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "owner/name, as on GitHub."
  }
}

variable "github_environment" {
  description = <<-EOT
    The GitHub environment the deploy job runs in. Only a job in this environment can assume
    the deploy role, so the environment's protection rules (required reviewers, branch
    restrictions) decide who can deploy.
  EOT
  type        = string
  default     = "aws"
}

variable "create_github_oidc_provider" {
  description = "An AWS account can have one GitHub OIDC provider; set false if yours already has it."
  type        = bool
  default     = true
}

variable "instance_type" {
  description = <<-EOT
    The one machine running k3s with the API, workers, dashboard and Redis. 4 GiB fits them;
    2 GiB doesn't once the workers start. t3a (AMD) costs about half of t3 here.
  EOT
  type        = string
  default     = "t3a.medium"
}

variable "db_instance_class" {
  description = "RDS for PostgreSQL (with pgvector)."
  type        = string
  default     = "db.t4g.micro"
}

variable "db_allocated_storage" {
  description = "GiB."
  type        = number
  default     = 20
}

variable "budget_email" {
  description = "Sends a warning at 80% of monthly_budget_usd (actual) and 100% (forecast). Empty: no budget."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  type    = number
  default = 15
}
