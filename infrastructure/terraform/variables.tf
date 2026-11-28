variable "region" {
  type        = string
  description = "AWS Region for the existing Kubernetes network."
}

variable "name" {
  type    = string
  default = "finshield"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,22}[a-z0-9]$", var.name))
    error_message = "Use a lowercase AWS resource prefix containing 4 to 24 characters."
  }
}

variable "vpc_id" {
  type        = string
  description = "Existing VPC ID."
}

variable "private_subnet_ids" {
  type        = set(string)
  description = "Private data subnets spanning at least three Availability Zones."
  validation {
    condition     = length(var.private_subnet_ids) >= 3
    error_message = "Provide at least three private subnets."
  }
}

variable "workload_security_group_id" {
  type        = string
  description = "Security group used by permitted Kubernetes workloads."
}

variable "database_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "postgres_major" {
  type    = string
  default = "17"
}
