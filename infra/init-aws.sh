#!/bin/bash
set -e

export AWS_ENDPOINT_URL=http://localhost:4566
export AWS_DEFAULT_REGION=ap-south-1
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test

# 1. Create S3 bucket for tenant policy PDFs
aws --endpoint-url=$AWS_ENDPOINT_URL s3 mb s3://sutravox-tenant-docs || true

# 2. Create Dead Letter Queue (DLQ) + Main SQS Queue (max 3 retries before DLQ)
aws --endpoint-url=$AWS_ENDPOINT_URL sqs create-queue --queue-name sutravox-postcall-dlq
DLQ_ARN=$(aws --endpoint-url=$AWS_ENDPOINT_URL sqs get-queue-attributes \
  --queue-url http://localhost:4566/000000000000/sutravox-postcall-dlq \
  --attribute-names QueueArn --query 'Attributes.QueueArn' --output text)

aws --endpoint-url=$AWS_ENDPOINT_URL sqs create-queue \
  --queue-name sutravox-postcall-queue \
  --attributes "{\"RedrivePolicy\": \"{\\\"deadLetterTargetArn\\\":\\\"$DLQ_ARN\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"}"

# 3. Create EventBridge custom bus for multi-service fan-out
aws --endpoint-url=$AWS_ENDPOINT_URL events create-event-bus --name sutravox-domain-bus || true

# 4. Package & Deploy Lambda Worker + Wire SQS Event Source Mapping
cd /opt/code/lambda_worker
python3 -c "import zipfile; z=zipfile.ZipFile('/tmp/worker.zip','w'); z.write('handler.py'); z.close()"

aws --endpoint-url=$AWS_ENDPOINT_URL lambda create-function \
  --function-name sutravox-postcall-worker \
  --runtime python3.12 \
  --zip-file fileb:///tmp/worker.zip \
  --handler handler.lambda_handler \
  --role arn:aws:iam::000000000000:role/lambda-ex

QUEUE_ARN=$(aws --endpoint-url=$AWS_ENDPOINT_URL sqs get-queue-attributes \
  --queue-url http://localhost:4566/000000000000/sutravox-postcall-queue \
  --attribute-names QueueArn --query 'Attributes.QueueArn' --output text)

aws --endpoint-url=$AWS_ENDPOINT_URL lambda create-event-source-mapping \
  --function-name sutravox-postcall-worker \
  --batch-size 5 \
  --event-source-arn "$QUEUE_ARN"

echo "SutraVox Local AWS (S3 + SQS + DLQ + EventBridge + Lambda) Ready!"