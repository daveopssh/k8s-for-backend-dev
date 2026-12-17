terraform {
  required_version = "~> 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

locals {
  name         = "backend-dev-curso"
  deploy_group = "backend-dev-curso-deployers"
}

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "21.30.2"

  name               = local.name
  kubernetes_version = "1.37"
  vpc_id             = module.vpc.vpc_id
  subnet_ids         = module.vpc.private_subnets

  authentication_mode                      = "API"
  enable_cluster_creator_admin_permissions = true
  endpoint_private_access                  = true
  endpoint_public_access                   = true

  compute_config = {
    enabled = false # Explicitly disable Auto Mode on existing clusters.
  }

  addons = {
    coredns    = {}
    kube-proxy = {}
    eks-pod-identity-agent = {
      before_compute = true
    }
    vpc-cni = {
      before_compute = true
      pod_identity_association = [{
        role_arn        = aws_iam_role.vpc_cni.arn
        service_account = "aws-node"
      }]
    }
  }

  eks_managed_node_groups = {
    demo = {
      instance_types                        = ["t3.medium"]
      min_size                              = 1
      desired_size                          = 1
      max_size                              = 1
      attach_cluster_primary_security_group = true
      iam_role_attach_cni_policy            = false
    }
  }

  upgrade_policy = {
    support_type = "STANDARD"
  }

  access_entries = {
    github = {
      principal_arn     = aws_iam_role.github_deploy.arn
      kubernetes_groups = [local.deploy_group]
    }
  }

  create_security_group       = false
  create_node_security_group  = false
  enable_irsa                 = false
  encryption_config           = null # Keep the EKS default encryption; no customer KMS key.
  enabled_log_types           = []
  create_cloudwatch_log_group = false
}

resource "aws_ecr_repository" "demo" {
  name                 = local.name
  image_tag_mutability = "IMMUTABLE"
  # This repo only holds disposable demo images.
  force_delete = true
}

output "github_actions" {
  description = "Variables no secretas del repositorio de GitHub."
  value = {
    AWS_REGION          = var.aws_region
    AWS_PUSH_ROLE_ARN   = aws_iam_role.github_push.arn
    AWS_DEPLOY_ROLE_ARN = aws_iam_role.github_deploy.arn
    EKS_CLUSTER         = module.eks.cluster_name
    ECR_IMAGE           = aws_ecr_repository.demo.repository_url
  }
}
