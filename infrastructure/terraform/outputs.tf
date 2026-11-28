output "postgres_endpoint" {
  value = aws_db_instance.main.endpoint
}

output "postgres_owner_secret_arn" {
  value = aws_db_instance.main.master_user_secret[0].secret_arn
}

output "redis_endpoint" {
  value = aws_elasticache_serverless_cache.main.endpoint[0].address
}
