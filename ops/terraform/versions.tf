terraform {
  required_version = ">= 1.9.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }

  # Remote encrypted S3 state backend is intentionally left commented until P3
  # authorizes live AWS provisioning and state bucket bootstrap.
  # backend "s3" {
  #   bucket         = "risecircle-tfstate-staging-ap-south-1"
  #   key            = "staging/terraform.tfstate"
  #   region         = "ap-south-1"
  #   encrypt        = true
  #   dynamodb_table = "risecircle-tflock-staging"
  # }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "risecircle"
      Environment = var.environment
      Owner       = var.service_owner
      ManagedBy   = "terraform"
      Decision    = "D22"
    }
  }
}
