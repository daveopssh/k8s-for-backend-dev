locals {
  github_oidc_host = "token.actions.githubusercontent.com"
}

data "aws_partition" "current" {}

resource "aws_iam_role" "vpc_cni" {
  name = "${local.name}-vpc-cni"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
      Condition = {
        StringEquals = {
          "aws:RequestTag/eks-cluster-name"           = local.name
          "aws:RequestTag/kubernetes-namespace"       = "kube-system"
          "aws:RequestTag/kubernetes-service-account" = "aws-node"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "vpc_cni" {
  role       = aws_iam_role.vpc_cni.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEKS_CNI_Policy"
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.github_oidc_provider_exists ? 0 : 1

  url            = "https://${local.github_oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.github_oidc_provider_exists ? 1 : 0

  url = "https://${local.github_oidc_host}"
}

# Dos roles de GitHub Actions, con la misma confianza (este repo, esta rama) y
# permisos distintos. Quien publica la imagen no toca el cluster, y quien
# despliega no puede publicar imágenes: si uno se compromete, el otro sigue limpio.
#
# GitHub manda el sub en uno de dos formatos según el repo:
#   repo:OWNER/REPO:ref:refs/heads/RAMA              (repos antiguos)
#   repo:OWNER@ID/REPO@ID:ref:refs/heads/RAMA        (repos creados desde julio de 2026)
# Solo pides OWNER/REPO; los IDs se aceptan con un comodín. Como con el formato
# antiguo, la confianza queda atada al nombre del repo, no a sus IDs.
locals {
  github_owner = split("/", var.github_repository)[0]
  github_repo  = split("/", var.github_repository)[1]
  github_subjects = [
    "repo:${var.github_repository}:ref:refs/heads/${var.github_branch}",
    "repo:${local.github_owner}@*/${local.github_repo}@*:ref:refs/heads/${var.github_branch}",
  ]

  github_trust_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Federated = var.github_oidc_provider_exists ? data.aws_iam_openid_connect_provider.github[0].arn : aws_iam_openid_connect_provider.github[0].arn
      }
      Action = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${local.github_oidc_host}:aud" = "sts.amazonaws.com"
        }
        StringLike = {
          "${local.github_oidc_host}:sub" = local.github_subjects
        }
      }
    }]
  })
}

# CI: publica la imagen en ECR. Sin acceso a EKS.
resource "aws_iam_role" "github_push" {
  name               = "${local.name}-github-push"
  assume_role_policy = local.github_trust_policy
}

resource "aws_iam_role_policy" "github_push" {
  name = "push-demo-image"
  role = aws_iam_role.github_push.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
        ]
        Resource = aws_ecr_repository.demo.arn
      },
    ]
  })
}

# CD: despliega en EKS. Sin acceso a ECR. Lo que puede hacer dentro del cluster
# lo decide RBAC (infra/k8s/bootstrap.yaml), no IAM.
resource "aws_iam_role" "github_deploy" {
  name               = "${local.name}-github-deploy"
  assume_role_policy = local.github_trust_policy
}

resource "aws_iam_role_policy" "github_deploy" {
  name = "deploy-demo"
  role = aws_iam_role.github_deploy.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "eks:DescribeCluster"
      Resource = module.eks.cluster_arn
    }]
  })
}
