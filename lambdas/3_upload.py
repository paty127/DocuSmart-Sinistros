import json
import os
import boto3
import base64
import hashlib
from datetime import datetime, timezone

BUCKET_RAW = os.environ.get("BUCKET_RAW", "docusmart-sinistros-raw-grupo6")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
LAMBDA_ORQUESTRADOR = os.environ.get("LAMBDA_ORQUESTRADOR", "docusmart-orquestrador-grupo6")

s3 = boto3.client("s3", region_name=AWS_REGION)
lambda_client = boto3.client("lambda", region_name=AWS_REGION)

HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Content-Type": "application/json",
}


def lambda_handler(event, context):
    # LOG TEMPORARIO PARA DEBUG - remover depois de resolver
    print(f"EVENTO COMPLETO: {json.dumps(event)}")

    try:
        raw_body = event.get("body", "{}")

        if raw_body is None:
            raw_body = "{}"

        # Trata o caso do API Gateway enviar o body em base64
        if event.get("isBase64Encoded"):
            print("Body veio em base64, decodificando...")
            raw_body = base64.b64decode(raw_body).decode("utf-8")

        print(f"RAW BODY APOS TRATAMENTO: {raw_body[:500]}")

        body = json.loads(raw_body)
        print(f"BODY PARSEADO: {json.dumps(body)[:500]}")

        nome_arquivo = body.get("nome_arquivo", "documento")
        conteudo_texto = body.get("conteudo_texto")
        conteudo_base64 = body.get("conteudo_base64")

        if not conteudo_texto and not conteudo_base64:
            print(f"ERRO: nenhum conteudo encontrado. Chaves recebidas: {list(body.keys())}")
            return resposta(400, {"erro": "Envie conteudo_texto ou conteudo_base64"})

        # Gera nome único para o arquivo no S3
        ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        hash_curto = hashlib.md5(nome_arquivo.encode()).hexdigest()[:6]
        s3_key = f"upload-api/{ts}-{hash_curto}-{nome_arquivo}"

        # Salva no S3 (texto direto ou decodifica base64)
        if conteudo_base64:
            dados = base64.b64decode(conteudo_base64)
        else:
            dados = conteudo_texto.encode("utf-8")

        s3.put_object(Bucket=BUCKET_RAW, Key=s3_key, Body=dados)
        print(f"Arquivo salvo no S3: {s3_key}")

        # Aciona a Lambda orquestradora de forma síncrona para já ter o resultado
        payload = {
            "Records": [
                {"body": json.dumps({"s3_key": s3_key})}
            ]
        }

        invoke_response = lambda_client.invoke(
            FunctionName=LAMBDA_ORQUESTRADOR,
            InvocationType="RequestResponse",
            Payload=json.dumps(payload),
        )

        resultado = json.loads(invoke_response["Payload"].read())
        print(f"Resultado da Lambda orquestradora: {json.dumps(resultado)[:500]}")

        return resposta(200, {
            "mensagem": "Documento recebido e processado",
            "s3_key": s3_key,
            "resultado": resultado,
        })

    except Exception as e:
        print(f"EXCECAO CAPTURADA: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return resposta(500, {"erro": str(e)})


def resposta(status, body):
    return {
        "statusCode": status,
        "headers": HEADERS,
        "body": json.dumps(body, ensure_ascii=False),
    }
