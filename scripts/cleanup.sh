#!/usr/bin/env bash
# Remove every resource created for this project after the evidence and the demo video are done.
# Run on the EC2 instance (or anywhere with the lab's AWS credentials).
#   RDS_ID=inventory-db SG_RDS=<sg-id of inventory-db-sg> SG_EC2=<sg-id of the EC2 instance> ./scripts/cleanup.sh
set -u
REGION="${AWS_REGION:-us-east-1}"
RDS_ID="${RDS_ID:-inventory-db}"

echo "1. Stop and remove the container, its volume and local images"
docker rm -f inventory-service
docker volume rm inventory-data
docker image prune -af
rm -f ~/.aws/credentials
docker logout

echo "2. Delete the RDS instance (no final snapshot, backups removed)"
aws rds delete-db-instance --db-instance-identifier "$RDS_ID" --skip-final-snapshot \
  --delete-automated-backups --region "$REGION"
aws rds wait db-instance-deleted --db-instance-identifier "$RDS_ID" --region "$REGION"

echo "3. Delete the ECR repository and all its images"
aws ecr delete-repository --repository-name inventory-service --force --region "$REGION"

echo "4. Close port 8080 on the EC2 security group and delete the RDS security group"
aws ec2 revoke-security-group-ingress --group-id "$SG_EC2" --protocol tcp --port 8080 --cidr 0.0.0.0/0 --region "$REGION"
aws ec2 delete-security-group --group-id "$SG_RDS" --region "$REGION"

echo "Done. Finally press 'End Lab' in AWS Academy so the EC2 instance stops."
