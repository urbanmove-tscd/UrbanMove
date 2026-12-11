"""Código común de las Lambdas de UrbanMove.

Se copia dentro del .zip de cada Lambda al desplegarla
(ver infra/localstack/deploy-lambdas.sh), así cada función es autónoma
y no depende de la librería `shared/` de los microservicios.

- http.py      llamadas HTTP a microservicios con timeout y reintentos
- datalake.py  lectura/escritura de JSON en S3 (y un almacén en memoria para tests)
- logs.py      logs JSON con identificador de correlación
"""
