"""O SEU AGENTE: é aqui que você mexe.

- SYSTEM_PROMPT: personalidade e regras do agente
- TOOLS: funções que o agente pode chamar (decore com @tool e adicione na lista)
- MODEL_ID / VOICE: modelo Nova Sonic e voz (pt-BR: "carolina" feminina, "leo" masculino)
"""

import os

from strands import tool
from strands.bidi.models import BedrockNovaSonicModel

SYSTEM_PROMPT = (
    "Você é um assistente de voz da Postall. Responda em português do Brasil, "
    "de forma curta e natural, como numa conversa falada. Use ferramentas quando fizer sentido."
)

MODEL_ID = os.getenv("NOVA_SONIC_MODEL_ID", "amazon.nova-2-sonic-v1:0")
VOICE = os.getenv("NOVA_SONIC_VOICE", "carolina")


@tool
def add_numbers(a: int, b: int) -> int:
    """Return the sum of two numbers"""
    return a + b


TOOLS = [add_numbers]


def load_model() -> BedrockNovaSonicModel:
    """Nova Sonic: áudio PCM16 mono 16 kHz na entrada e na saída."""
    return BedrockNovaSonicModel(
        model_id=MODEL_ID,
        region=os.getenv("AWS_REGION") or None,
        voice=VOICE,
        audio={"input": {"sample_rate": 16000}, "output": {"sample_rate": 16000}},
    )
