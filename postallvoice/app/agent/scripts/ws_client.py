"""Cliente de teste do endpoint de voz (/ws) do agente local.

Uso (com `agentcore dev` rodando):
    .venv\\Scripts\\python scripts\\ws_client.py "Olá, quem é você?"
    .venv\\Scripts\\python scripts\\ws_client.py --wav entrada.wav      # WAV PCM16 mono 16 kHz
    .venv\\Scripts\\python scripts\\ws_client.py "Olá" --runtime-arn arn:aws:bedrock-agentcore:...:runtime/...  # AWS

Imprime as transcrições e salva a fala do agente em resposta.wav.
"""

import argparse
import asyncio
import base64
import json
import wave

import websockets

FRAME = 1024  # 32 ms de PCM16 mono 16 kHz
SILENCE = base64.b64encode(b"\x00" * FRAME).decode()


async def main(url: str, text: str | None, wav_in: str | None, out: str) -> None:
    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "actorId": "user-local"}))

        async def mic() -> None:
            if wav_in:
                with wave.open(wav_in, "rb") as w:
                    assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, \
                        "o WAV precisa ser PCM16 mono 16 kHz"
                    while chunk := w.readframes(FRAME // 2):
                        await ws.send(json.dumps({"type": "audio", "audio": base64.b64encode(chunk).decode()}))
                        await asyncio.sleep(0.032)
            while True:  # Nova Sonic precisa de áudio contínuo; silêncio quando não há fala
                await ws.send(json.dumps({"type": "audio", "audio": SILENCE}))
                await asyncio.sleep(0.032)

        feeder = asyncio.create_task(mic())
        await asyncio.sleep(0.2)
        if text:
            await ws.send(json.dumps({"type": "text", "text": text}))

        pcm = b""
        async for raw in ws:
            ev = json.loads(raw)
            if ev["type"] == "bidi_audio_delta":
                pcm += base64.b64decode(ev["audio"])
            elif ev["type"] == "bidi_transcript_block":
                print(f"[{ev['role']}] {ev['transcript']}")
            elif ev["type"] == "bidi_response_stop" and pcm:
                break
        feeder.cancel()

    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    print(f"áudio da resposta: {out} ({len(pcm) / 32000:.1f}s)")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("text", nargs="?", help="mensagem de texto para o agente")
    p.add_argument("--wav", help="WAV PCM16 mono 16 kHz com a sua fala")
    p.add_argument("--url", default="ws://127.0.0.1:8080/ws")
    p.add_argument("--runtime-arn", help="ARN do runtime publicado; gera uma URL wss:// assinada (SigV4)")
    p.add_argument("--out", default="resposta.wav")
    a = p.parse_args()
    if not a.text and not a.wav:
        p.error("passe um texto ou --wav")
    url = a.url
    if a.runtime_arn:
        from bedrock_agentcore.runtime import AgentCoreRuntimeClient

        region = a.runtime_arn.split(":")[3]
        url = AgentCoreRuntimeClient(region).generate_presigned_url(a.runtime_arn, endpoint_name="DEFAULT")
    asyncio.run(asyncio.wait_for(main(url, a.text, a.wav, a.out), 90))
