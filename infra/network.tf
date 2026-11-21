data "aws_availability_zones" "eks" {
  state = "available"

  filter {
    name   = "zone-type"
    values = ["availability-zone"]
  }
}

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "6.8.0"

  name            = local.name
  cidr            = "10.42.0.0/16"
  azs             = slice(sort(data.aws_availability_zones.eks.names), 0, 2)
  public_subnets  = ["10.42.0.0/24", "10.42.1.0/24"]
  private_subnets = ["10.42.2.0/24", "10.42.3.0/24"]

  enable_nat_gateway = true
  # shortcut: one AZ for outbound traffic, use one NAT per AZ if availability matters
  single_nat_gateway = true

  public_subnet_tags  = { "kubernetes.io/role/elb" = "1" }
  private_subnet_tags = { "kubernetes.io/role/internal-elb" = "1" }

  manage_default_network_acl = false
  manage_default_route_table = false
}
