output "eks_cluster_name"     { value = aws_eks_cluster.main.name }
output "eks_cluster_endpoint" { value = aws_eks_cluster.main.endpoint }
output "rds_endpoint"         { value = aws_db_instance.main.endpoint }
output "rds_replica_endpoint" { value = length(aws_db_instance.read_replica) > 0 ? aws_db_instance.read_replica[0].endpoint : "" }
output "s3_bucket"            { value = aws_s3_bucket.api_data.bucket }
output "vpc_id"               { value = aws_vpc.main.id }
