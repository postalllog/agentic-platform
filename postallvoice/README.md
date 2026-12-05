# postallvoice

Agente de voz da Postall (Amazon Nova Sonic) rodando no Amazon Bedrock AgentCore Runtime.

## Onde mexer

| Quero mudar...                          | Arquivo                       |
| --------------------------------------- | ----------------------------- |
| Prompt, tools, voz, modelo              | `app/agent/agente.py`         |
| Dependências Python                     | `app/agent/pyproject.toml` (depois `uv sync` em `app/agent`) |
| Memória (o que é lembrado/recuperado)   | `app/agent/memory.py`         |
| Endpoints HTTP / WebSocket (raro)       | `app/agent/main.py`           |
| Recursos AWS do projeto (runtime, memória) | `agentcore/agentcore.json` |
| Recursos AWS extras (DynamoDB, S3...)   | `agentcore/cdk/lib/cdk-stack.ts` |
| Variáveis de ambiente locais            | `agentcore/.env.local` (fora do git) |

Não mexa: `agentcore/cdk/bin/`, `agentcore/.cli/deployed-state.json` (estado do deploy, gerado pelo CLI), `app/agent/uv.lock`.

## Estrutura

```
postallvoice/
├── agentcore/              # configuração e infra do AgentCore (usada por agentcore dev/deploy/invoke)
│   ├── agentcore.json      # declara o runtime "agent" e a memória "agentMemory"
│   ├── aws-targets.json    # conta/região do deploy
│   ├── .env.local          # env vars só para rodar local
│   ├── .cli/               # estado do deploy (gerado)
│   └── cdk/                # CDK que transforma o agentcore.json em CloudFormation
└── app/agent/              # código do agente (é o que vai para a AWS)
    ├── agente.py           # ← o seu agente
    ├── main.py             # servidor: POST /invocations e WS /ws
    ├── memory.py           # AgentCore Memory (só ativa na AWS)
    └── scripts/ws_client.py  # cliente de teste da voz
```

## Rodar local

```powershell
cd postallvoice
agentcore dev                      # sobe em http://localhost:8080
```

Em outro terminal:

```powershell
cd postallvoice
# texto (no Windows PowerShell 5.1 use agentcore.cmd --% e \" por causa das aspas)
agentcore.cmd --% invoke --local --runtime agent --payload "{\"prompt\":\"Olá\",\"actorId\":\"user-123\"}"

# voz (WebSocket): imprime as transcrições e salva a fala em resposta.wav
cd app\agent
.venv\Scripts\python scripts\ws_client.py "Olá, tudo bem?"
.venv\Scripts\python scripts\ws_client.py --wav minha_fala.wav   # WAV PCM16 mono 16 kHz
```

## Deploy e chamada na AWS

```powershell
cd postallvoice
agentcore deploy
agentcore.cmd --% invoke --runtime agent --payload "{\"prompt\":\"Olá\"}"
cd app\agent
.venv\Scripts\python scripts\ws_client.py "Olá" --runtime-arn arn:aws:bedrock-agentcore:us-east-1:205930647146:runtime/postallvoice_default_agent-E9K8iQ3eDP
```

Na AWS o WebSocket fica em `wss://bedrock-agentcore.us-east-1.amazonaws.com/runtimes/<ARN url-encoded>/ws` e exige SigV4
(use `AgentCoreRuntimeClient(...).generate_presigned_url(arn)` do pacote `bedrock-agentcore`).
