"""Cliente de teste de voz do agente (WebSocket /ws).

Com `agentcore dev` rodando:
    .venv\\Scripts\\python scripts\\ws_client.py --mic                 # fale no microfone, ouça no alto-falante (Ctrl+C sai)
    .venv\\Scripts\\python scripts\\ws_client.py --wav fala.wav        # WAV PCM16 mono 16 kHz -> salva resposta.wav

No agente publicado na AWS, acrescente: --runtime-arn arn:aws:bedrock-agentcore:...:runtime/...
"""

import argparse
import asyncio
import base64
import json
import wave

import websockets

RATE = 16000
FRAME = 512  # amostras por bloco = 32 ms
SILENCE = b"\x00" * FRAME * 2


def _audio_msg(pcm: bytes) -> str:
    return json.dumps({"type": "audio", "audio": base64.b64encode(pcm).decode()})


async def run_wav(url: str, wav_in: str, out: str) -> None:
    with wave.open(wav_in, "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise SystemExit("o WAV precisa ser PCM16 mono 16 kHz")
        speech = w.readframes(w.getnframes())

    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "actorId": "user-local"}))

        async def send_audio() -> None:
            for i in range(0, len(speech), FRAME * 2):
                await ws.send(_audio_msg(speech[i : i + FRAME * 2]))
                await asyncio.sleep(0.032)
            while True:  # o Nova Sonic precisa de áudio contínuo: silêncio depois da fala
                await ws.send(_audio_msg(SILENCE))
                await asyncio.sleep(0.032)

        sender = asyncio.create_task(send_audio())
        pcm = b""
        async for raw in ws:
            ev = json.loads(raw)
            if ev["type"] == "bidi_audio_delta":
                pcm += base64.b64decode(ev["audio"])
            elif ev["type"] == "bidi_transcript_block":
                print(f"[{ev['role']}] {ev['transcript']}")
            elif ev["type"] == "bidi_response_stop" and pcm:
                break
        sender.cancel()

    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    print(f"resposta salva em {out} ({len(pcm) / (RATE * 2):.1f}s)")


async def run_mic(url: str) -> None:
    import sounddevice as sd  # dependência de dev: uv sync instala

    loop = asyncio.get_running_loop()
    mic_q: asyncio.Queue[bytes] = asyncio.Queue()
    playback = bytearray()

    def on_mic(indata, frames, time, status) -> None:
        loop.call_soon_threadsafe(mic_q.put_nowait, bytes(indata))

    def on_speaker(outdata, frames, time, status) -> None:
        n = frames * 2
        chunk = bytes(playback[:n])
        del playback[:n]
        outdata[:] = chunk + b"\x00" * (n - len(chunk))

    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "actorId": "user-local"}))

        async def send_mic() -> None:
            while True:
                await ws.send(_audio_msg(await mic_q.get()))

        sender = asyncio.create_task(send_mic())
        with sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME, callback=on_mic), \
             sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME, callback=on_speaker):
            print("Fale à vontade (use fone de ouvido para o agente não ouvir a si mesmo). Ctrl+C para sair.")
            try:
                async for raw in ws:
                    ev = json.loads(raw)
                    if ev["type"] == "bidi_audio_delta":
                        playback.extend(base64.b64decode(ev["audio"]))
                    elif ev["type"] == "bidi_barge_in":
                        playback.clear()  # você interrompeu: para de tocar
                    elif ev["type"] == "bidi_transcript_block":
                        print(f"[{ev['role']}] {ev['transcript']}")
            finally:
                sender.cancel()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mic", action="store_true", help="conversa ao vivo com microfone e alto-falante")
    mode.add_argument("--wav", help="WAV PCM16 mono 16 kHz com a sua fala")
    p.add_argument("--url", default="ws://127.0.0.1:8080/ws")
    p.add_argument("--runtime-arn", help="ARN do runtime publicado; gera uma URL wss:// assinada (SigV4)")
    p.add_argument("--out", default="resposta.wav")
    a = p.parse_args()

    url = a.url
    if a.runtime_arn:
        from bedrock_agentcore.runtime import AgentCoreRuntimeClient

        url = AgentCoreRuntimeClient(a.runtime_arn.split(":")[3]).generate_presigned_url(
            a.runtime_arn, endpoint_name="DEFAULT"
        )

    try:
        asyncio.run(run_mic(url) if a.mic else asyncio.wait_for(run_wav(url, a.wav, a.out), 90))
    except KeyboardInterrupt:
        pass
