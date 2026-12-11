#!/bin/bash
# Se ejecuta automáticamente cuando LocalStack está listo.
# Crea la infraestructura de eventos y el Data Lake.
set -e
REGION=us-east-1
ACCOUNT=000000000000
TOPIC_ARN=arn:aws:sns:$REGION:$ACCOUNT:urbanmove-events

echo "== Bus de eventos (SNS)"
awslocal sns create-topic --name urbanmove-events

# Dead-letter queue común: los mensajes que fallan 3 veces terminan aquí
awslocal sqs create-queue --queue-name urbanmove-dlq
DLQ_ARN=arn:aws:sqs:$REGION:$ACCOUNT:urbanmove-dlq

# Una cola por consumidor (cada uno procesa a su ritmo y puede caerse sin afectar a los demás)
for Q in history availability profiles datalake-ingest maintenance-detector; do
  echo "== Cola urbanmove-$Q"
  awslocal sqs create-queue --queue-name "urbanmove-$Q" \
    --attributes "{\"RedrivePolicy\":\"{\\\"deadLetterTargetArn\\\":\\\"$DLQ_ARN\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\",\"VisibilityTimeout\":\"30\"}"
  awslocal sns subscribe --topic-arn "$TOPIC_ARN" --protocol sqs \
    --notification-endpoint "arn:aws:sqs:$REGION:$ACCOUNT:urbanmove-$Q" \
    --attributes RawMessageDelivery=true
done

echo "== Data Lake (S3)"
awslocal s3 mb s3://urbanmove-datalake
for LAYER in raw trusted curated; do
  awslocal s3api put-object --bucket urbanmove-datalake --key "$LAYER/"
done

echo "== Lambda datalake_ingest"
(cd /opt/lambdas/datalake_ingest && python -m zipfile -c /tmp/datalake_ingest.zip handler.py)
awslocal lambda create-function \
  --function-name urbanmove-datalake-ingest \
  --runtime python3.12 \
  --handler handler.handler \
  --zip-file fileb:///tmp/datalake_ingest.zip \
  --role arn:aws:iam::$ACCOUNT:role/lambda-role \
  --timeout 25 \
  --environment "Variables={BUCKET=urbanmove-datalake}"
awslocal lambda wait function-active-v2 --function-name urbanmove-datalake-ingest
awslocal lambda create-event-source-mapping \
  --function-name urbanmove-datalake-ingest \
  --event-source-arn arn:aws:sqs:$REGION:$ACCOUNT:urbanmove-datalake-ingest \
  --batch-size 10 \
  --function-response-types ReportBatchItemFailures

echo "== Infraestructura UrbanMove lista"
