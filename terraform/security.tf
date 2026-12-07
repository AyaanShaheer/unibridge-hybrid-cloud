resource "aws_security_group" "edge_gateway" {
  name        = "${var.project_name}-edge-gateway-sg"
  description = "Strict firewall rules for Cloud Gateway & Observability node"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "HTTP Reverse Proxy (F5/Edge simulation) from Admin IP"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = [var.my_ip_cidr]
  }

  ingress {
    description = "Grafana Dashboard from Admin IP"
    from_port   = 3000
    to_port     = 3000
    protocol    = "tcp"
    cidr_blocks = [var.my_ip_cidr]
  }

  ingress {
    description = "FastAPI ITSM Webhook Service from Admin IP"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = [var.my_ip_cidr]
  }

  ingress {
    description = "WireGuard Hybrid VPN Tunnel from Simulated On-Prem Campus"
    from_port   = 51820
    to_port     = 51820
    protocol    = "udp"
    cidr_blocks = [var.my_ip_cidr]
  }

  egress {
    description = "Allow outbound HTTPS/updates"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.project_name}-edge-gateway-sg" }
}