resource "aws_db_subnet_group" "main" {
  name       = var.name
  subnet_ids = aws_subnet.private[*].id
}

# PostgreSQL 17 with pgvector (the first migration runs CREATE EXTENSION vector, which RDS
# allows its master user). RDS makes and rotates the master password itself and keeps it in
# Secrets Manager, so it's never in Terraform's state or this repo; the machine reads it when
# it deploys. Connections must use TLS (rds.force_ssl is on by default from PostgreSQL 16).
resource "aws_db_instance" "main" {
  identifier     = var.name
  engine         = "postgres"
  engine_version = "17"
  instance_class = var.db_instance_class

  db_name                     = "opspilot"
  username                    = "opspilot"
  manage_master_user_password = true

  allocated_storage = var.db_allocated_storage
  storage_type      = "gp3"
  storage_encrypted = true

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false
  multi_az               = false

  backup_retention_period    = 1
  auto_minor_version_upgrade = true
  apply_immediately          = true

  # A demo: destroyed with everything else, without a final snapshot to pay for
  deletion_protection = false
  skip_final_snapshot = true
}
