# 🚀 DocuSmart – Análise Inteligente de Sinistros

Sistema desenvolvido para o Hack2Hire utilizando serviços da AWS e Inteligência Artificial Generativa para automatizar a análise de documentos de sinistros.

## 📌 Objetivo

Automatizar o processamento de documentos enviados pelos segurados, extraindo informações importantes, detectando possíveis fraudes e disponibilizando tudo em um painel web.

---

## Arquitetura

```
Cliente
    │
    ▼
Amazon API Gateway
    │
    ▼
Lambda Upload
    │
    ▼
Amazon S3
    │
    ▼
Lambda Orquestradora
    │
    ├── Amazon Textract
    ├── Amazon Bedrock
    ├── Amazon Comprehend
    │
    ▼
Amazon DynamoDB
    │
    ▼
Painel HTML
```

---

## Tecnologias

- AWS Lambda
- Amazon S3
- Amazon API Gateway
- Amazon DynamoDB
- Amazon Textract
- Amazon Bedrock
- Amazon Comprehend
- Amazon SNS
- HTML
- JavaScript
- Python
- Boto3

---

## Funcionalidades

- Upload de documentos
- OCR utilizando Amazon Textract
- Extração inteligente utilizando Claude no Amazon Bedrock
- Detecção de dados sensíveis (PII)
- Detecção de suspeita de fraude
- Armazenamento dos resultados no DynamoDB
- Painel Web em tempo real

---

## Estrutura do Projeto

```
DocuSmart-Sinistros/
│
├── frontend/
│   └── docusmart_paineloficial.html
│
├── lambdas/
│   ├── 1_orquestrador.py
│   ├── 2_listar_sinistros.py
│   └── 3_upload.py
│
├── requirements.txt
├── .gitignore
└── README.md
```

---

## Desenvolvido por

Grupo 6 — Hack2Hire AWS
