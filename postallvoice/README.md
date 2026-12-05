# postallvoice

Agente de voz da Postall (Amazon Nova Sonic) rodando no Amazon Bedrock AgentCore Runtime.

**Voice-to-voice apenas:** o único canal é o WebSocket `/ws`. Entra áudio do usuário, sai áudio do agente
(as transcrições vêm junto só como legenda/log). Não há entrada de texto nem `agentcore invoke`.

## Primeira vez (setup do zero)

Pré-requisitos:

- [uv](https://docs.astral.sh/uv/) (gerencia Python e dependências; baixa o Python 3.13 sozinho se precisar)
- Node.js 20.12+ e o AgentCore CLI: `npm install -g @aws/agentcore`
- Credenciais AWS (`aws configure` ou `aws sso login`) com acesso ao Bedrock (Nova Sonic) e ao AgentCore;
  para deploy, também CloudFormation, IAM, S3 e ECR

```powershell
git clone https://github.com/postalllog/agentic-platform.git
cd agentic-platform\postallvoice

cd app\agent
uv sync            # cria .venv com as dependências travadas no uv.lock (inclui as de teste do ws_client)
cd ..\..

cd agentcore\cdk
npm ci             # só necessário para fazer deploy
cd ..\..
```

As dependências Python ficam em `app/agent/pyproject.toml` (versões exatas em `uv.lock`); não há `requirements.txt`.
Sem uv: `python -m venv .venv` com Python 3.12+ e `pip install . sounddevice websockets` dentro de `app/agent`.

## Onde mexer

| Quero mudar...                          | Arquivo                       |
| --------------------------------------- | ----------------------------- |
| Prompt, tools, voz, modelo              | `app/agent/agente.py`         |
| Dependências Python                     | `app/agent/pyproject.toml` (depois `uv sync` em `app/agent`) |
| Memória (o que é lembrado/recuperado)   | `app/agent/memory.py`         |
| Protocolo do WebSocket (raro)           | `app/agent/main.py`           |
| Recursos AWS do projeto (runtime, memória) | `agentcore/agentcore.json` |
| Recursos AWS extras (DynamoDB, S3...)   | `agentcore/cdk/lib/cdk-stack.ts` |
| Variáveis de ambiente locais            | `agentcore/.env.local` (fora do git) |

Não mexa: `agentcore/cdk/bin/`, `agentcore/.cli/deployed-state.json` (estado do deploy, gerado pelo CLI), `app/agent/uv.lock`.

## Estrutura

```
postallvoice/
├── agentcore/              # configuração e infra do AgentCore (usada por agentcore dev/deploy)
│   ├── agentcore.json      # declara o runtime "agent" e a memória "agentMemory"
│   ├── aws-targets.json    # conta/região do deploy
│   ├── .env.local          # env vars só para rodar local
│   ├── .cli/               # estado do deploy (gerado)
│   └── cdk/                # CDK que transforma o agentcore.json em CloudFormation
└── app/agent/              # código do agente (é o que vai para a AWS)
    ├── agente.py           # ← o seu agente
    ├── main.py             # servidor: WebSocket /ws (voz)
    ├── memory.py           # AgentCore Memory (só ativa na AWS)
    └── scripts/ws_client.py  # cliente de teste da voz
```

## Rodar local

```powershell
cd postallvoice
agentcore dev                      # sobe em http://localhost:8080
```

Em outro terminal (use fone de ouvido para o agente não ouvir a própria voz):

```powershell
cd postallvoiceppgent
.venv\Scripts\python scripts\ws_client.py --mic                 # conversa ao vivo; Ctrl+C sai
.venv\Scripts\python scripts\ws_client.py --wav minha_fala.wav  # WAV PCM16 mono 16 kHz -> resposta.wav
```

## Deploy e chamada na AWS

```powershell
cd postallvoice
agentcore deploy
cd appgent
.venv\Scripts\python scripts\ws_client.py --mic --runtime-arn arn:aws:bedrock-agentcore:us-east-1:205930647146:runtime/postallvoice_default_agent-E9K8iQ3eDP
```

Na AWS o WebSocket fica em `wss://bedrock-agentcore.us-east-1.amazonaws.com/runtimes/<ARN url-encoded>/ws` e exige SigV4
(use `AgentCoreRuntimeClient(...).generate_presigned_url(arn)` do pacote `bedrock-agentcore`; a URL vale até 5 min).

### Protocolo do WebSocket

- Cliente → `{"type":"start","actorId":"..."}` (opcional, 1ª mensagem), depois `{"type":"audio","audio":"<base64 PCM16 mono 16 kHz>"}`
  em blocos de ~32 ms, **contínuo** (mande silêncio quando ninguém fala).
- Servidor → `bidi_audio_delta` (fala do agente, base64 PCM16 16 kHz), `bidi_barge_in` (usuário interrompeu: pare de tocar),
  `bidi_response_start`/`bidi_response_stop`, `bidi_transcript_block` (transcrição).
