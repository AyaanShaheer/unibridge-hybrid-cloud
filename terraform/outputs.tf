output "vpc_id" {
  value = aws_vpc.main.id
}

output "cloud_gateway_public_ip" {
  value = aws_instance.cloud_gateway.public_ip
}

output "cloud_gateway_instance_id" {
  value = aws_instance.cloud_gateway.id
}

output "logs_s3_bucket" {
  value = aws_s3_bucket.infra_logs.id
}

output "ssm_connect_command" {
  value = "aws ssm start-session --target ${aws_instance.cloud_gateway.id} --region ${var.aws_region}"
}