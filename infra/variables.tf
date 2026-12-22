variable "aws_region" {
  description = "Región AWS del laboratorio."
  type        = string
  default     = "eu-west-1"
}

variable "github_repository" {
  description = "Repositorio de GitHub que puede asumir los roles de CI, como OWNER/REPO."
  type        = string
  default     = "daveopssh/k8s-for-backend-dev"

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "Usa OWNER/REPO, sin IDs ni comodines."
  }
}

variable "github_branch" {
  description = "Rama por defecto del repositorio del curso."
  type        = string
  default     = "master"
  validation {
    condition     = can(regex("^[A-Za-z0-9._/-]+$", var.github_branch)) && !startswith(var.github_branch, "refs/heads/")
    error_message = "Indica el nombre de la rama sin refs/heads/ ni comodines."
  }
}

variable "github_oidc_provider_exists" {
  description = "Reutiliza el proveedor OIDC de GitHub si ya existe en esta cuenta."
  type        = bool
  default     = false
}
