# S67 staging infrastructure blueprint (offline plan/validate ONLY until P3 authorizes apply).
# Approved D22 envelope: ap-south-1, owner Abhishek Singh, $100/mo budget ceiling, 50/80/100% alerts.

locals {
  name_prefix = "risecircle-${var.environment}"
  workloads   = ["api", "worker", "scheduler", "admin", "media-validator", "migrator"]
}

# --- KMS ---
resource "aws_kms_key" "data" {
  description             = "${local.name_prefix} data encryption key (RDS, S3, Secrets)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

# --- Network (private RDS & ECS; public ALB subnets only) ---
resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
}

resource "aws_subnet" "public_a" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, 0)
  availability_zone       = "${var.aws_region}a"
  map_public_ip_on_launch = false
}

resource "aws_subnet" "private_a" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, 1)
  availability_zone       = "${var.aws_region}a"
  map_public_ip_on_launch = false
}

resource "aws_subnet" "private_b" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, 2)
  availability_zone       = "${var.aws_region}b"
  map_public_ip_on_launch = false
}

# --- ECR (immutable digests, scan on push) ---
resource "aws_ecr_repository" "backend" {
  name                 = "${local.name_prefix}-backend"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.data.arn
  }
}

# --- Private proof-media S3 bucket (NO versioning per S67 / D21) ---
resource "aws_s3_bucket" "proof_media" {
  bucket = "${local.name_prefix}-proof-media"
}

resource "aws_s3_bucket_public_access_block" "proof_media" {
  bucket                  = aws_s3_bucket.proof_media.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "proof_media" {
  bucket = aws_s3_bucket.proof_media.id
  versioning_configuration {
    status = "Disabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "proof_media" {
  bucket = aws_s3_bucket.proof_media.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.data.arn
    }
  }
}

# --- Private encrypted RDS PostgreSQL 17 with automated PITR ---
resource "aws_db_subnet_group" "postgres" {
  name       = "${local.name_prefix}-pg-subnets"
  subnet_ids = [aws_subnet.private_a.id, aws_subnet.private_b.id]
}

resource "aws_security_group" "postgres" {
  name   = "${local.name_prefix}-pg-sg"
  vpc_id = aws_vpc.main.id
}

resource "aws_db_instance" "postgres" {
  identifier                      = "${local.name_prefix}-pg"
  engine                          = "postgres"
  engine_version                  = "17.6"
  instance_class                  = var.db_instance_class
  allocated_storage               = 20
  storage_type                    = "gp3"
  storage_encrypted               = true
  kms_key_id                      = aws_kms_key.data.arn
  publicly_accessible             = false
  multi_az                        = false
  backup_retention_period         = var.db_backup_retention_days
  deletion_protection             = var.environment == "production"
  db_subnet_group_name            = aws_db_subnet_group.postgres.name
  vpc_security_group_ids          = [aws_security_group.postgres.id]
  manage_master_user_password     = true
  master_user_secret_kms_key_id   = aws_kms_key.data.arn
  enabled_cloudwatch_logs_exports = ["postgresql"]
  skip_final_snapshot             = var.environment != "production"
}

# --- ECS Fargate cluster & separate scoped IAM task roles ---
resource "aws_ecs_cluster" "main" {
  name = "${local.name_prefix}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

data "aws_iam_policy_document" "ecs_task_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "workload_task" {
  for_each           = toset(local.workloads)
  name               = "${local.name_prefix}-${each.key}-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

# --- D22 Staging Budget Ceiling ($100/mo, alerts at 50/80/100%) ---
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name_prefix}-monthly-cap"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 50
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }
}
