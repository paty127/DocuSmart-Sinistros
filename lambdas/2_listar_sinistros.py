import json
import os
import boto3
from decimal import Decimal

DYNAMO_TABLE = os.environ.get("DYNAMO_TABLE", "sinistros-grupo6")
AWS_REGION   = os.environ.get("AWS_REGION", "us-east-1")

dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
table    = dynamodb.Table(DYNAMO_TABLE)


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def lambda_handler(event, context):
    try:
        response = table.scan()
        items = response.get("Items", [])

        # Remove os registros de erro de teste (sem nome_segurado)
        items = [i for i in items if i.get("status") in ("concluido", "suspeito", "processando")]

        # Ordena os mais recentes primeiro
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)

        return {
            "statusCode": 200,
            "headers": {
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET,OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type",
                "Content-Type": "application/json",
            },
            "body": json.dumps({"items": items}, cls=DecimalEncoder, ensure_ascii=False),
        }

    except Exception as e:
        return {
            "statusCode": 500,
            "headers": {"Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"erro": str(e)}),
        }
