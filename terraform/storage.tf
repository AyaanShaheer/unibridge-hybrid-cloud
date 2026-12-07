resource "aws_s3_bucket" "infra_logs" {
  bucket        = "${var.project_name}-infra-logs-${data.aws_caller_identity.current.account_id}"
  force_destroy = true # Allows clean teardown during lab testing
}

resource "aws_s3_bucket_public_access_block" "infra_logs" {
  bucket                  = aws_s3_bucket.infra_logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "infra_logs" {
  bucket = aws_s3_bucket.infra_logs.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "infra_logs" {
  bucket = aws_s3_bucket.infra_logs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "finops_tiering" {
  bucket = aws_s3_bucket.infra_logs.id

  rule {
    id     = "finops-automated-tiering"
    status = "Enabled"
    filter {}

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 90
      storage_class = "GLACIER"
    }

    expiration {
      days = 365
    }
  }
}