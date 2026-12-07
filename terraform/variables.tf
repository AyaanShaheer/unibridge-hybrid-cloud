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
}

variable "alert_email" {
  description = "Email address for AWS FinOps budget notifications"
  type        = string
}

variable "instance_type" {
  description = "Free-Tier eligible EC2 instance type (use t2.micro if on legacy Free Tier)"
  type        = string
  default     = "t3.micro"
}