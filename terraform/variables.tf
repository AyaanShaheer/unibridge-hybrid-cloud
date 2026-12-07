variable "aws_region" {
  description = "AWS region (London for UK HE data residency)"
  type        = string
  default     = "eu-west-2"
}

variable "project_name" {
  description = "Project prefix for naming and tagging"
  type        = string
  default     = "unibridge"
}

variable "vpc_cidr" {
  description = "CIDR block for the AWS Campus-Extension VPC"
  type        = string
  default     = "10.20.0.0/16"
}

variable "my_ip_cidr" {
  description = "Your public IP in CIDR format (e.g., 1.2.3.4/32) for restricted management access"
  type        = string

  validation {
    condition     = can(cidrhost(var.my_ip_cidr, 0)) && endswith(var.my_ip_cidr, "/32")
    error_message = "my_ip_cidr must be a single-host /32 CIDR, e.g. \"203.0.113.10/32\" — never 0.0.0.0/0."
  }
}

variable "alert_email" {
  description = "Email address for AWS FinOps budget notifications"
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be a valid email address."
  }
}

variable "instance_type" {
  description = "Free-Tier eligible EC2 instance type (use t2.micro if on legacy Free Tier)"
  type        = string
  default     = "t3.micro"
}