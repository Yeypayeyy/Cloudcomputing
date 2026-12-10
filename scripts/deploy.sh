#!/usr/bin/env bash
# Build inventory-service, push it to Amazon ECR, and (re)start the container on this EC2 instance.
# Run from the repo root on the EC2 instance:  ./scripts/deploy.sh v2
# Needs: AWS credentials for the lab session (aws configure) and /etc/inventory.env, which holds
#   DATABASE_URL=postgresql://<user>:<password>@<rds-endpoint>:5432/inventory
#   API_KEY=<random string>
# /etc/inventory.env is created by hand on the server (chmod 600) and never committed.
set -euo pipefail

TAG="${1:-v2}"
REGION="${AWS_REGION:-us-east-1}"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="$ACCOUNT.dkr.ecr.$REGION.amazonaws.com"
IMAGE="$REGISTRY/inventory-service:$TAG"

aws ecr describe-repositories --repository-names inventory-service --region "$REGION" >/dev/null 2>&1 ||
  aws ecr create-repository --repository-name inventory-service --region "$REGION" \
    --image-scanning-configuration scanOnPush=true >/dev/null

docker build -t "$IMAGE" inventory-service
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker push "$IMAGE"

docker rm -f inventory-service 2>/dev/null || true
docker run -d --name inventory-service --restart unless-stopped \
  -p 8080:5000 --env-file /etc/inventory.env -v inventory-data:/data "$IMAGE"

sleep 3
curl -s http://localhost:8080/health; echo
