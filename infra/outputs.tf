output "url" {
  value = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "wca_callback_url" {
  description = "Add this to the WCA OAuth application"
  value       = "https://${aws_cloudfront_distribution.site.domain_name}/api/callback"
}

output "bucket" {
  value = aws_s3_bucket.web.bucket
}

output "distribution_id" {
  value = aws_cloudfront_distribution.site.id
}
