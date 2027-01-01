#!/usr/bin/env bash
# Build and deploy everything. Terraform shows its plan and asks before changing anything.
set -euo pipefail
cd "$(dirname "$0")"
./package.sh
(cd ../web && npm ci --silent && npm run build)
terraform init -input=false
terraform apply
bucket=$(terraform output -raw bucket)
# index.html last, so that it never points to files that aren't there yet.
aws s3 sync ../web/dist "s3://$bucket" --exclude index.html \
  --cache-control "public,max-age=31536000,immutable"
aws s3 cp ../web/dist/index.html "s3://$bucket/index.html" --cache-control "no-cache"
terraform output
