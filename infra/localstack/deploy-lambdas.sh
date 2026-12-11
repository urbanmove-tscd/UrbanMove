#!/bin/bash
# Despliega las Lambdas de UrbanMove en LocalStack.
#
# Se ejecuta automáticamente al arrancar LocalStack, después de init-aws.sh
# (por eso se monta como 02-deploy-lambdas.sh). Es idempotente: se puede
# relanzar para redesplegar el código sin borrar nada:
#
#   docker compose -f infra/docker-compose.yml exec localstack \
#       bash /etc/localstack/init/ready.d/02-deploy-lambdas.sh
#
# Qué crea:
#   urbanmove-datalake-ingest        <- cola urbanmove-datalake-ingest
#   urbanmove-maintenance-detector   <- cola urbanmove-maintenance-detector
#   urbanmove-reservation-expiration <- EventBridge cada minuto
#   urbanmove-datamart-builder       <- EventBridge cada minuto
#   urbanmove-relocation-planner     <- EventBridge cada minuto
set -e
REGION=us-east-1
ACCOUNT=000000000000
ROLE=arn:aws:iam::$ACCOUNT:role/urbanmove-lambda   # LocalStack no comprueba IAM
SRC=/opt/urbanmove/lambdas
DIST=/tmp/urbanmove-lambdas

echo "== Empaquetando Lambdas"
python3 "$SRC/package.py" "$DIST"

# Variables comunes: las Lambdas corren en contenedores de la red "urbanmove",
# así que llegan a LocalStack y a los microservicios por su nombre.
COMMON="AWS_ENDPOINT_URL=http://localstack:4566,DATALAKE_BUCKET=urbanmove-datalake,EVENTS_TOPIC_ARN=arn:aws:sns:$REGION:$ACCOUNT:urbanmove-events"

deploy() {  # deploy <carpeta> <nombre-funcion> <variables extra>
  local folder=$1 name=$2 vars="$COMMON${3:+,$3}"
  # Las variables se pasan como JSON: las URL y los ARN llevan ":" y "/"
  local env_json
  env_json=$(python3 -c 'import json,sys; print(json.dumps({"Variables": dict(p.split("=", 1) for p in sys.argv[1].split(","))}))' "$vars")
  if awslocal lambda get-function --function-name "$name" >/dev/null 2>&1; then
    echo "== Actualizando $name"
    awslocal lambda update-function-code --function-name "$name" --zip-file "fileb://$DIST/$folder.zip" >/dev/null
    awslocal lambda wait function-updated-v2 --function-name "$name" || sleep 2
    awslocal lambda update-function-configuration --function-name "$name" \
      --environment "$env_json" >/dev/null
  else
    echo "== Creando $name"
    awslocal lambda create-function --function-name "$name" \
      --runtime python3.12 --handler handler.handler --role "$ROLE" \
      --timeout 30 --memory-size 256 \
      --zip-file "fileb://$DIST/$folder.zip" \
      --environment "$env_json" >/dev/null
  fi
  awslocal lambda wait function-active-v2 --function-name "$name" || sleep 2
}

from_queue() {  # from_queue <nombre-funcion> <cola>
  local name=$1 queue=$2
  if [ -z "$(awslocal lambda list-event-source-mappings --function-name "$name" --query 'EventSourceMappings[0].UUID' --output text | grep -v None)" ]; then
    echo "   conectando $name a la cola $queue"
    # ReportBatchItemFailures: solo se reintentan los mensajes que fallan, no el lote entero
    awslocal lambda create-event-source-mapping --function-name "$name" \
      --event-source-arn "arn:aws:sqs:$REGION:$ACCOUNT:$queue" \
      --batch-size 10 --function-response-types ReportBatchItemFailures >/dev/null
  fi
}

every_minute() {  # every_minute <nombre-funcion>
  local name=$1 rule="$1-schedule"
  echo "   programando $name cada minuto"
  awslocal events put-rule --name "$rule" --schedule-expression "rate(1 minute)" >/dev/null
  awslocal lambda add-permission --function-name "$name" --statement-id "$rule" \
    --action lambda:InvokeFunction --principal events.amazonaws.com \
    --source-arn "arn:aws:events:$REGION:$ACCOUNT:rule/$rule" >/dev/null 2>&1 || true
  awslocal events put-targets --rule "$rule" \
    --targets "Id=1,Arn=arn:aws:lambda:$REGION:$ACCOUNT:function:$name" >/dev/null
}

deploy datalake_ingest urbanmove-datalake-ingest
from_queue urbanmove-datalake-ingest urbanmove-datalake-ingest

deploy maintenance_detector urbanmove-maintenance-detector "MAINTENANCE_URL=http://maintenance:8000,LOW_BATTERY_THRESHOLD=20"
from_queue urbanmove-maintenance-detector urbanmove-maintenance-detector

deploy reservation_expiration urbanmove-reservation-expiration "RESERVATIONS_URL=http://reservations:8000"
every_minute urbanmove-reservation-expiration

deploy datamart_builder urbanmove-datamart-builder
every_minute urbanmove-datamart-builder

deploy relocation_planner urbanmove-relocation-planner "RELOCATION_URL=http://relocation:8000,MIN_AVAILABLE=3"
every_minute urbanmove-relocation-planner

echo "== Lambdas desplegadas"
awslocal lambda list-functions --query 'Functions[].FunctionName' --output text
