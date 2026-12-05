"""Servidor do agente (HTTP + WebSocket). Normalmente você NÃO precisa mexer aqui: o agente fica em agente.py.

- POST /invocations  {"prompt": "...", "actorId": "..."} -> texto da resposta (para testes / agentcore invoke)
- WS   /ws           voz em tempo real:
    cliente -> {"type": "start", "actorId": "..."} (opcional, 1a mensagem)
               {"type": "audio", "audio": "<base64 PCM16 mono 16 kHz>"}  (contínuo; silêncio quando ninguém fala)
               {"type": "text", "text": "..."}
    servidor -> eventos bidi_* (bidi_audio_delta = áudio da resposta em base64 PCM16 16 kHz)
"""

import asyncio
import base64
import json

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from strands.bidi import BidiAgent
from strands.bidi.types.media import AudioDelta

from agente import SYSTEM_PROMPT, TOOLS, load_model
from memory import get_memory_session_manager

# 32 ms de silêncio PCM16 mono 16 kHz (512 amostras * 2 bytes).
_FRAME_SECONDS = 0.032
_SILENCE_FRAME = b"\x00" * 1024

# Eventos repassados ao cliente WebSocket.
_CLIENT_EVENTS = {
    "bidi_connection_start",
    "bidi_response_start",
    "bidi_audio_delta",
    "bidi_transcript_delta",
    "bidi_transcript_block",
    "bidi_barge_in",
    "bidi_response_stop",
    "bidi_usage",
    "bidi_connection_stop",
}

app = BedrockAgentCoreApp()
log = app.logger


def _make_agent(session_id: str, actor_id: str) -> BidiAgent:
    """Cada conversa tem seu próprio BidiAgent (uma conexão Nova Sonic ao vivo)."""
    return BidiAgent(
        model=load_model(),
        session_manager=get_memory_session_manager(session_id, actor_id),
        system_prompt=SYSTEM_PROMPT,
        tools=TOOLS,
    )


@app.entrypoint
async def invoke(payload, context):
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    prompt = payload.get("prompt")
    actor_id = payload.get("actorId") or "default"
    if not isinstance(prompt, str) or not prompt:
        raise ValueError("'prompt' must be a non-empty string")
    session_id = getattr(context, "session_id", None) or "default-session"

    log.info(f"HTTP invoke session_id={session_id} actor_id={actor_id}")
    agent = _make_agent(session_id, actor_id)
    await agent.start()

    # O Nova Sonic só processa entrada com um stream de áudio aberto: mandamos silêncio junto com o texto.
    async def feed_silence() -> None:
        while True:
            await agent.send(AudioDelta(format="pcm", source={"bytes": _SILENCE_FRAME}))
            await asyncio.sleep(_FRAME_SECONDS)

    silence = asyncio.create_task(feed_silence())
    try:
        await asyncio.sleep(_FRAME_SECONDS)
        await agent.send(prompt)
        async for event in agent.receive():
            etype = event.get("type")
            if etype == "bidi_transcript_block" and event.get("role") == "assistant":
                yield {"text": event["transcript"]}
            elif etype == "bidi_response_stop":
                break
    finally:
        silence.cancel()
        await agent.stop()


@app.websocket
async def voice(websocket, context):
    await websocket.accept()
    session_id = getattr(context, "session_id", None) or "default-session"
    actor_id = websocket.query_params.get("actorId") or "default"

    first = json.loads(await websocket.receive_text())
    if first.get("type") == "start":
        actor_id = first.get("actorId") or actor_id
        first = None

    log.info(f"WebSocket voice session_id={session_id} actor_id={actor_id}")
    agent = _make_agent(session_id, actor_id)
    await agent.start()

    async def handle(msg: dict) -> None:
        if msg.get("type") == "audio":
            await agent.send(AudioDelta(format="pcm", source={"bytes": base64.b64decode(msg["audio"])}))
        elif msg.get("type") == "text":
            await agent.send(msg["text"])

    async def client_to_agent() -> None:
        if first:
            await handle(first)
        while True:
            await handle(json.loads(await websocket.receive_text()))

    async def agent_to_client() -> None:
        async for event in agent.receive():
            if event.get("type") in _CLIENT_EVENTS:
                await websocket.send_text(json.dumps(dict(event), default=str))

    tasks = [asyncio.create_task(client_to_agent()), asyncio.create_task(agent_to_client())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            t.result()
    finally:
        for t in tasks:
            t.cancel()
        await agent.stop()


if __name__ == "__main__":
    app.run()
