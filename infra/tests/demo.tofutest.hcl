mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = {
      names = ["eu-west-1a", "eu-west-1b", "eu-west-1c"]
    }
  }

  mock_data "aws_partition" {
    defaults = {
      partition = "aws"
    }
  }

  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
      arn        = "arn:aws:sts::123456789012:assumed-role/Admin/demo"
    }
  }

  mock_data "aws_iam_session_context" {
    defaults = {
      issuer_arn = "arn:aws:iam::123456789012:role/Admin"
    }
  }

  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/mock"
    }
  }

  mock_resource "aws_launch_template" {
    defaults = {
      id = "lt-0123456789abcdef0"
    }
  }

  mock_resource "aws_eks_cluster" {
    defaults = {
      arn                   = "arn:aws:eks:eu-west-1:123456789012:cluster/backend-dev-curso"
      id                    = "backend-dev-curso"
      certificate_authority = [{ data = "bW9jayBjYQ==" }]
    }
  }
}

variables {
  github_repository = "owner/course"
  github_branch     = "main"
}

run "demo_access_is_scoped" {
  command = plan

  override_resource {
    target = aws_iam_openid_connect_provider.github
    values = {
      arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
    }
  }

  assert {
    condition = (
      toset(module.eks.access_entries["github"].kubernetes_groups) == toset(["backend-dev-curso-deployers"]) &&
      module.eks.access_entries["github"].principal_arn == aws_iam_role.github_deploy.arn &&
      toset(keys(module.eks.access_policy_associations)) == toset(["cluster_creator_admin"])
    )
    error_message = "GitHub must use the namespace RBAC group and not receive an EKS access policy."
  }

  assert {
    condition     = output.github_actions.AWS_REGION == "eu-west-1" && length(module.vpc.private_subnets) == 2
    error_message = "The default demo should use two private subnets in Ireland."
  }

  assert {
    condition = alltrue([
      for role in [aws_iam_role.github_push, aws_iam_role.github_deploy] : (
        jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com" &&
        toset(jsondecode(role.assume_role_policy).Statement[0].Condition.StringLike["token.actions.githubusercontent.com:sub"]) == toset([
          "repo:owner/course:ref:refs/heads/main",
          "repo:owner@*/course@*:ref:refs/heads/main",
        ])
      )
    ])
    error_message = "OIDC trust must match the exact repository, branch and AWS audience, for both roles."
  }

  assert {
    condition = (
      alltrue([for s in jsondecode(aws_iam_role_policy.github_push.policy).Statement : alltrue([for a in flatten([s.Action]) : startswith(a, "ecr:")])]) &&
      alltrue([for s in jsondecode(aws_iam_role_policy.github_deploy.policy).Statement : alltrue([for a in flatten([s.Action]) : startswith(a, "eks:")])])
    )
    error_message = "The push role must only have ECR actions and the deploy role only EKS actions."
  }
}

run "demo_has_managed_compute" {
  command = plan

  assert {
    condition = (
      toset(keys(module.eks.eks_managed_node_groups)) == toset(["demo"]) &&
      toset(keys(module.eks.cluster_addons)) == toset(["vpc-cni", "coredns", "kube-proxy", "eks-pod-identity-agent"]) &&
      module.eks.node_iam_role_arn == null
    )
    error_message = "The demo should use a managed node group and the four basic add-ons, without an Auto Mode node role."
  }

  assert {
    condition = (
      one(module.eks.cluster_addons["vpc-cni"].pod_identity_association).service_account == "aws-node" &&
      jsondecode(aws_iam_role.vpc_cni.assume_role_policy).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-service-account"] == "aws-node"
    )
    error_message = "VPC CNI permissions must be scoped to the aws-node service account."
  }
}

run "demo_api_pod_identity_is_scoped" {
  command = plan

  assert {
    condition = (
      aws_eks_pod_identity_association.demo_api.namespace == "backend" &&
      aws_eks_pod_identity_association.demo_api.service_account == "demo"
    )
    error_message = "The demo API role must be associated only with backend/demo."
  }

  assert {
    condition = (
      jsondecode(aws_iam_role.demo_api.assume_role_policy).Statement[0].Principal.Service == "pods.eks.amazonaws.com" &&
      toset(jsondecode(aws_iam_role.demo_api.assume_role_policy).Statement[0].Action) == toset(["sts:AssumeRole", "sts:TagSession"]) &&
      jsondecode(aws_iam_role.demo_api.assume_role_policy).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-namespace"] == "backend" &&
      jsondecode(aws_iam_role.demo_api.assume_role_policy).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-service-account"] == "demo"
    )
    error_message = "The demo API trust policy must accept only EKS Pod Identity for backend/demo."
  }

  assert {
    condition     = aws_s3_bucket.demo.force_destroy
    error_message = "The demo bucket must be deletable with tofu destroy."
  }
}
