import asyncio
import base64
import json

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from strands.bidi import BidiAgent
from strands.bidi.types.media import AudioDelta

from agente import SYSTEM_PROMPT, TOOLS, load_model
from memory import get_memory_session_manager

# Eventos repassados ao cliente WebSocket.
_CLIENT_EVENTS = {
    "bidi_connection_start",
    "bidi_response_start",
    "bidi_audio_delta",
    "bidi_transcript_block",
    "bidi_barge_in",
    "bidi_response_stop",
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


@app.websocket
async def voice(websocket, context):
    """Voz em tempo real (WS /ws). Único canal do agente: só áudio entra, só áudio sai.

    cliente  -> {"type": "start", "actorId": "..."}   (opcional, 1a mensagem)
                {"type": "audio", "audio": "<base64 PCM16 mono 16 kHz>"}  (contínuo; silêncio quando ninguém fala)
    servidor -> bidi_audio_delta (fala do agente, base64 PCM16 16 kHz), bidi_barge_in (usuário interrompeu:
                pare de tocar), bidi_response_start/stop, bidi_transcript_block (transcrição, para log/legenda)
    """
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
