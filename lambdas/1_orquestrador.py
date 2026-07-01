import json
import os
import boto3
import logging
from datetime import datetime, timezone

logger = logging.getLogger()
logger.setLevel(logging.INFO)

BUCKET_RAW       = os.environ.get("BUCKET_RAW",       "docusmart-sinistros-raw-grupo6")
BUCKET_PROCESSED = os.environ.get("BUCKET_PROCESSED", "docusmart-sinistros-processed-grupo6")
DYNAMO_TABLE     = os.environ.get("DYNAMO_TABLE",      "sinistros-grupo6")
AWS_REGION       = os.environ.get("AWS_REGION",        "us-east-1")
BEDROCK_MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"

s3         = boto3.client("s3",              region_name=AWS_REGION)
dynamodb   = boto3.resource("dynamodb",      region_name=AWS_REGION)
bedrock    = boto3.client("bedrock-runtime", region_name=AWS_REGION)
textract   = boto3.client("textract",        region_name=AWS_REGION)
comprehend = boto3.client("comprehend",      region_name=AWS_REGION)
table      = dynamodb.Table(DYNAMO_TABLE)

SNS_FRAUDE_ARN = os.environ.get("SNS_FRAUDE_ARN", "")

EXTENSOES_TEXTRACT = {"pdf", "png", "jpg", "jpeg", "tiff"}

# Tipos de PII que o Comprehend detecta e que tratamos como sensíveis
PII_SENSIVEL = {"SSN", "BANK_ACCOUNT_NUMBER", "BANK_ROUTING", "CREDIT_DEBIT_NUMBER",
                "CREDIT_DEBIT_CVV", "CREDIT_DEBIT_EXPIRY", "PASSPORT_NUMBER",
                "DRIVER_ID", "NAME", "ADDRESS", "PHONE", "EMAIL"}

SYSTEM_PROMPT = """Você é um especialista em análise de sinistros da seguradora DocuSmart.
Analise o texto do documento e retorne APENAS um JSON válido, sem texto antes ou depois.

Estrutura obrigatória:
{
  "tipo_documento": "<boletim_ocorrencia|laudo_medico|nota_fiscal|documento_identidade|recibo|outro>",
  "segurado": {
    "nome": "<nome completo ou null>",
    "cpf": "<CPF formato 000.000.000-00 ou null>",
    "telefone": "<telefone ou null>"
  },
  "sinistro": {
    "data_ocorrencia": "<YYYY-MM-DD ou null>",
    "descricao": "<resumo em até 200 caracteres ou null>",
    "valor_estimado": "<valor numérico ou null>",
    "local": "<endereço ou null>"
  },
  "documentacao": {
    "numero_documento": "<número ou null>",
    "orgao_emissor": "<emissor ou null>",
    "data_emissao": "<YYYY-MM-DD ou null>"
  },
  "suspeita_fraude": false,
  "motivo_suspeita": "<descrição ou null>",
  "confianca_extracao": "<alta|media|baixa>"
}"""


def lambda_handler(event, context):
    logger.info(f"Evento recebido: {json.dumps(event)}")
    resultados = []

    for record in event.get("Records", []):
        try:
            body = json.loads(record["body"])
            s3_key = body.get("s3_key") or body.get("s3", {}).get("object", {}).get("key")
            if not s3_key:
                raise ValueError("s3_key não encontrado no evento")
            resultado = processar_documento(s3_key)
            resultados.append(resultado)
        except Exception as e:
            logger.error(f"Erro: {e}", exc_info=True)
            resultados.append({"erro": str(e)})

    if not resultados:
        return {"statusCode": 200, "body": "Nenhum record processado"}

    return {"statusCode": 200, "body": json.dumps(resultados, ensure_ascii=False)}


def processar_documento(s3_key):
    sinistro_id = gerar_id(s3_key)
    timestamp   = datetime.now(timezone.utc).isoformat()

    atualizar_status(sinistro_id, "processando", s3_key, timestamp)

    try:
        texto, fonte_extracao = extrair_texto(s3_key)

        # Detecção de dados sensíveis (PII) com Amazon Comprehend
        pii_encontrado = detectar_pii(texto)

        dados = chamar_bedrock(texto, s3_key)
        dados["fonte_extracao"] = fonte_extracao
        dados["pii_detectado"] = pii_encontrado

        chave_json = salvar_json(sinistro_id, dados, timestamp)

        suspeita = dados.get("suspeita_fraude", False)
        if suspeita and SNS_FRAUDE_ARN:
            notificar_fraude(sinistro_id, s3_key, dados)

        status_final = "suspeito" if suspeita else "concluido"
        atualizar_status(sinistro_id, status_final, s3_key, timestamp, {
            "tipo_documento":  dados.get("tipo_documento"),
            "nome_segurado":   dados.get("segurado", {}).get("nome"),
            "data_ocorrencia": dados.get("sinistro", {}).get("data_ocorrencia"),
            "valor_estimado":  dados.get("sinistro", {}).get("valor_estimado"),
            "chave_json":      chave_json,
            "suspeita_fraude": suspeita,
            "confianca":       dados.get("confianca_extracao"),
            "fonte_extracao":  fonte_extracao,
            "qtd_pii_detectado": len(pii_encontrado),
        })

        logger.info(f"Sinistro {sinistro_id} — status: {status_final} — fonte: {fonte_extracao} — PII: {len(pii_encontrado)} itens")
        return {"sinistro_id": sinistro_id, "status": status_final}

    except Exception as e:
        atualizar_status(sinistro_id, "erro", s3_key, timestamp, {"erro": str(e)})
        raise


def extrair_texto(s3_key):
    extensao = s3_key.lower().split(".")[-1]
    if extensao in EXTENSOES_TEXTRACT:
        logger.info(f"Usando Textract para extrair texto de: {s3_key}")
        texto = extrair_com_textract(s3_key)
        return texto, "textract"
    else:
        logger.info(f"Leitura direta de texto para: {s3_key}")
        texto = ler_arquivo_s3(s3_key)
        return texto, "leitura_direta"


def extrair_com_textract(s3_key):
    response = textract.detect_document_text(
        Document={"S3Object": {"Bucket": BUCKET_RAW, "Name": s3_key}}
    )
    linhas = [b["Text"] for b in response.get("Blocks", []) if b.get("BlockType") == "LINE"]
    texto = "\n".join(linhas)
    if not texto.strip():
        logger.warning(f"Textract não encontrou texto em: {s3_key}")
        texto = "[Nenhum texto detectado pelo Textract neste documento]"
    return texto


def ler_arquivo_s3(s3_key):
    response = s3.get_object(Bucket=BUCKET_RAW, Key=s3_key)
    conteudo = response["Body"].read()
    try:
        return conteudo.decode("utf-8", errors="ignore")
    except Exception:
        return conteudo.decode("latin-1", errors="ignore")


def detectar_pii(texto):
    """
    Usa o Amazon Comprehend para identificar dados sensíveis (PII) no texto
    extraído do documento — substitui o papel do Amazon Macie, que faz
    descoberta de PII em arquivos no S3, mas está bloqueado nesta conta.
    Comprehend faz a mesma deteccao a nivel de texto, dentro do pipeline.
    """
    # Comprehend tem limite de 100KB por chamada
    texto_limitado = texto[:5000]
    if not texto_limitado.strip():
        return []

    try:
        response = comprehend.detect_pii_entities(
            Text=texto_limitado,
            LanguageCode="es",
        )
        entidades = response.get("Entities", [])
        encontrados = [
            {"tipo": e["Type"], "confianca": round(e["Score"], 2)}
            for e in entidades
            if e["Type"] in PII_SENSIVEL and e["Score"] > 0.7
        ]
        if encontrados:
            logger.info(f"Comprehend detectou {len(encontrados)} itens de PII sensível")
        return encontrados
    except Exception as e:
        logger.warning(f"Erro ao detectar PII com Comprehend: {e}")
        return []


def chamar_bedrock(texto, s3_key):
    nome_arquivo = s3_key.split("/")[-1]
    prompt = f"""Analise o documento abaixo e extraia as informações no formato JSON especificado.

Arquivo: {nome_arquivo}

CONTEÚDO:
{texto[:6000]}

Retorne APENAS o JSON, sem texto adicional."""

    response = bedrock.invoke_model(
        modelId=BEDROCK_MODEL_ID,
        contentType="application/json",
        accept="application/json",
        body=json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 1500,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": prompt}]
        })
    )

    resultado = json.loads(response["body"].read())
    texto_resposta = resultado["content"][0]["text"]
    return parse_json(texto_resposta)


def parse_json(texto):
    import re
    try:
        return json.loads(texto.strip())
    except Exception:
        pass
    match = re.search(r'\{[\s\S]*\}', texto)
    if match:
        try:
            return json.loads(match.group())
        except Exception:
            pass
    return {
        "tipo_documento": "outro",
        "segurado": {"nome": None, "cpf": None, "telefone": None},
        "sinistro": {"data_ocorrencia": None, "descricao": texto[:200], "valor_estimado": None, "local": None},
        "documentacao": {"numero_documento": None, "orgao_emissor": None, "data_emissao": None},
        "suspeita_fraude": False,
        "motivo_suspeita": None,
        "confianca_extracao": "baixa",
    }


def salvar_json(sinistro_id, dados, timestamp):
    pasta = "suspeita-fraude" if dados.get("suspeita_fraude") else "json-extraidos"
    chave = f"{pasta}/{sinistro_id}.json"
    s3.put_object(
        Bucket=BUCKET_PROCESSED,
        Key=chave,
        Body=json.dumps({"sinistro_id": sinistro_id, "timestamp": timestamp, "dados": dados},
                        ensure_ascii=False, indent=2),
        ContentType="application/json",
    )
    return chave


def atualizar_status(sinistro_id, status, s3_key, timestamp, extras=None):
    from decimal import Decimal
    item = {"sinistro_id": sinistro_id, "status": status,
            "s3_key_raw": s3_key, "updated_at": timestamp}
    if extras:
        for k, v in extras.items():
            if v is None:
                continue
            if isinstance(v, float):
                item[k] = Decimal(str(v))
            else:
                item[k] = v
    table.put_item(Item=item)


def notificar_fraude(sinistro_id, s3_key, dados):
    sns = boto3.client("sns", region_name=AWS_REGION)
    sns.publish(
        TopicArn=SNS_FRAUDE_ARN,
        Subject=f"[ALERTA] Suspeita de fraude — {sinistro_id}",
        Message=json.dumps({"sinistro_id": sinistro_id, "arquivo": s3_key,
                            "motivo": dados.get("motivo_suspeita")}, ensure_ascii=False)
    )


def gerar_id(s3_key):
    import hashlib
    base = f"{s3_key}-{datetime.now(timezone.utc).isoformat()}"
    return "SIN-" + hashlib.md5(base.encode()).hexdigest()[:12].upper()
