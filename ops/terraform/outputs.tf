output "aws_region" {
  description = "Approved D22 primary region."
  value       = var.aws_region
}

output "service_owner" {
  description = "Approved D22 named service owner."
  value       = var.service_owner
}

output "budget_limit_usd" {
  description = "Approved D22 monthly budget ceiling (USD)."
  value       = var.budget_limit_usd
}

output "ecr_repository_url" {
  description = "Immutable backend ECR repository URL."
  value       = aws_ecr_repository.backend.repository_url
}

output "proof_media_bucket" {
  description = "Private unversioned proof-media S3 bucket name."
  value       = aws_s3_bucket.proof_media.id
}

output "ecs_cluster_name" {
  description = "ECS Fargate cluster name."
  value       = aws_ecs_cluster.main.name
}

output "workload_task_role_arns" {
  description = "Separate least-privilege IAM task role ARNs per workload."
  value       = { for k, r in aws_iam_role.workload_task : k => r.arn }
}
