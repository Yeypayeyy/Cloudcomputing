#!/usr/bin/env bash
# Remove everything this project created, after the evidence and the demo video are done.
# Run on the EC2 instance:  DB_HOST=<rds-endpoint> ADMIN_USER=<mysql admin user> ./scripts/cleanup.sh
# The RDS instance itself (supplierdb) belongs to the lab and is left running for the lab's own app.
set -u
REGION="${AWS_REGION:-us-east-1}"

echo "1. Stop and remove the container, its volume and local images"
docker rm -f inventory-service
docker volume rm inventory-data
docker image prune -af

echo "2. Drop the inventory database and its user on RDS"
read -rsp "MySQL password for $ADMIN_USER: " MYSQL_PWD; echo; export MYSQL_PWD
mysql -h "$DB_HOST" -u "$ADMIN_USER" -e "DROP DATABASE IF EXISTS inventory; DROP USER IF EXISTS 'inventory_app'@'%';"
unset MYSQL_PWD
sudo rm -f /etc/inventory.env   # /etc is root-owned
rm -rf ~/backups ~/evidence   # DB dumps and test logs

echo "3. Delete the ECR repository and all its images"
aws ecr delete-repository --repository-name inventory-service --force --region "$REGION"

echo "4. Remove the lab credentials from this server"
rm -f ~/.aws/credentials
docker logout

echo "Done. In the console: remove the 8080 inbound rule from the EC2 security group,"
echo "delete security group inventory-db-sg, then press 'End Lab' in AWS Academy."
