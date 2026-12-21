variable "environment" {
  description = "Isolated environment name (staging or production)."
  type        = string
  default     = "staging"

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be staging or production."
  }
}

variable "aws_region" {
  description = "Primary AWS region approved in D22."
  type        = string
  default     = "ap-south-1"
}

variable "service_owner" {
  description = "Named accountable owner approved in D22."
  type        = string
  default     = "Abhishek Singh"
}

variable "budget_limit_usd" {
  description = "Monthly staging AWS Budgets ceiling approved in D22 (USD)."
  type        = number
  default     = 100
}

variable "budget_alert_email" {
  description = "Synthetic placeholder alert email; override via secret/tfvars at P3."
  type        = string
  default     = "ops-alerts@example.invalid"
}

variable "vpc_cidr" {
  description = "VPC CIDR block."
  type        = string
  default     = "10.20.0.0/16"
}

variable "db_instance_class" {
  description = "RDS PostgreSQL 17 instance class sized for D22 staging envelope."
  type        = string
  default     = "db.t4g.micro"
}

variable "db_backup_retention_days" {
  description = "RDS automated PITR retention period (D21 max 35 days)."
  type        = number
  default     = 35

  validation {
    condition     = var.db_backup_retention_days >= 1 && var.db_backup_retention_days <= 35
    error_message = "db_backup_retention_days must be between 1 and 35 per D21."
  }
}

variable "api_desired_count" {
  description = "Number of ECS Fargate api tasks (D22 staging baseline: 2)."
  type        = number
  default     = 2
}

variable "worker_desired_count" {
  description = "Number of ECS Fargate worker tasks (D22 staging baseline: 2)."
  type        = number
  default     = 2
}

variable "safety_limit_per_minute" {
  description = "Provisional safety rate limit shared across API replicas (validate in S71)."
  type        = number
  default     = 120
}
