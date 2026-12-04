# Permisos de AWS para la API del demo con EKS Pod Identity.
# Los Pods con el ServiceAccount backend/demo reciben credenciales
# temporales de este rol, y solo pueden leer y escribir en el bucket del demo.

locals {
  app_namespace       = "backend"
  app_service_account = "demo"
}

resource "aws_s3_bucket" "demo" {
  bucket_prefix = "${local.name}-"
  # Bucket desechable: tofu destroy lo borra aunque tenga objetos.
  force_destroy = true
}

resource "aws_iam_role" "demo_api" {
  name = "${local.name}-demo-api"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
      Condition = {
        StringEquals = {
          "aws:RequestTag/eks-cluster-name"           = local.name
          "aws:RequestTag/kubernetes-namespace"       = local.app_namespace
          "aws:RequestTag/kubernetes-service-account" = local.app_service_account
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "demo_api_bucket" {
  name = "demo-bucket"
  role = aws_iam_role.demo_api.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.demo.arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.demo.arn}/*"
      },
    ]
  })
}

resource "aws_eks_pod_identity_association" "demo_api" {
  cluster_name    = module.eks.cluster_name
  namespace       = local.app_namespace
  service_account = local.app_service_account
  role_arn        = aws_iam_role.demo_api.arn
}

output "demo_pod_identity" {
  description = "Rol, bucket y ServiceAccount de la API del demo."
  value = {
    ROLE_ARN        = aws_iam_role.demo_api.arn
    BUCKET          = aws_s3_bucket.demo.bucket
    NAMESPACE       = local.app_namespace
    SERVICE_ACCOUNT = local.app_service_account
  }
}
