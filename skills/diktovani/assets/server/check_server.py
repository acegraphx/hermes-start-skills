"""Verify the local dictation server: /health, one file transcription and one live /asr stream of a test WAV.

usage: python -I check_server.py [--port 8017] [--wav test.wav --ref test.txt] [--json out.json] [--no-stream]
Prints one line per check and a JSON summary; exit code 0 only when every check passed. Talks to 127.0.0.1 only.
The WAV must be 16 kHz mono 16-bit PCM (the package's FLEURS clip is). Nothing is written except --json.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
import urllib.request
import uuid
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
_PUNCT = re.compile(r"[^\w\s]|_", re.UNICODE)


def norm(text: str) -> list[str]:
    return _PUNCT.sub(" ", unicodedata.normalize("NFC", text or "").lower()).split()


def wer(ref: str, hyp: str) -> float:
    r, h = norm(ref), norm(hyp)
    prev = list(range(len(h) + 1))
    for i, a in enumerate(r, 1):
        cur = [i]
        for j, b in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b)))
        prev = cur
    return round(100.0 * prev[-1] / max(1, len(r)), 1)


def get_json(url: str, timeout: float = 5.0) -> dict:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def post_file(port: int, token: str, wav_path: Path, language: str) -> tuple[dict, float]:
    boundary = "----diktovani" + uuid.uuid4().hex
    parts = []
    for name, value in (("model", "parakeet-tdt-0.6b-v3"), ("language", language), ("response_format", "json")):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{wav_path.name}\"\r\n"
                 f"Content-Type: audio/wav\r\n\r\n".encode())
    body = b"".join(parts) + wav_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/audio/transcriptions", data=body, method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                          "Content-Type": f"multipart/form-data; boundary={boundary}"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t0 = time.monotonic()
    with opener.open(req, timeout=120) as r:
        out = json.loads(r.read().decode("utf-8"))
    return out, time.monotonic() - t0


def stream(port: int, token: str, wav_path: Path, language: str) -> dict:
    from websockets.sync.client import connect
    with wave.open(str(wav_path)) as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError("test WAV must be 16 kHz mono 16-bit")
        pcm = w.readframes(w.getnframes())
    url = f"ws://127.0.0.1:{port}/asr?mode=full&language={language}"
    updates, first, last_text, final = 0, None, "", None
    with connect(url, additional_headers={"Authorization": f"Bearer {token}"}, open_timeout=10, proxy=None,
                 max_size=1 << 20) as ws:
        cfg = json.loads(ws.recv(timeout=10))
        if cfg.get("type") != "config":
            raise RuntimeError("server did not send its config message")
        t0 = time.monotonic()
        step = 3200  # 0.1 s of 16 kHz s16le
        for i in range(0, len(pcm), step):
            ws.send(pcm[i:i + step])
            due = t0 + (i + step) / 32000.0
            while True:  # read whatever arrived until this frame's real-time slot
                left = due - time.monotonic()
                if left <= 0:
                    break
                try:
                    msg = json.loads(ws.recv(timeout=left))
                except TimeoutError:
                    break
                text = " ".join(x.get("text", "") for x in msg.get("lines", [])) + " " + msg.get("buffer_transcription", "")
                text = text.strip()
                if text and text != last_text:
                    updates += 1
                    last_text = text
                    first = first if first is not None else time.monotonic() - t0
        audio_end = time.monotonic()
        ws.send(b"")
        while final is None:
            msg = json.loads(ws.recv(timeout=20))
            if msg.get("type") == "ready_to_stop":
                final = " ".join(x.get("text", "") for x in msg.get("lines", [])).strip()
            elif msg.get("type") == "error":
                raise RuntimeError(str(msg.get("error"))[:200])
    return {"first_text_s": None if first is None else round(first, 2), "updates": updates,
            "final_after_end_s": round(time.monotonic() - audio_end, 2), "text": final,
            "audio_s": round(len(pcm) / 32000.0, 2)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8017)
    ap.add_argument("--token", default="local-dummy")
    ap.add_argument("--language", default="cs")
    ap.add_argument("--wav", default=str(HERE / "test-audio" / "fleurs-cs-1677.wav"))
    ap.add_argument("--ref", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--no-stream", action="store_true")
    ap.add_argument("--max-wer", type=float, default=25.0)
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    wav_path = Path(a.wav)
    ref_path = Path(a.ref) if a.ref else wav_path.with_suffix(".txt")
    ref = ref_path.read_text(encoding="utf-8").strip() if ref_path.exists() else ""
    summary: dict = {"port": a.port, "ok": False}
    try:
        h = get_json(f"http://127.0.0.1:{a.port}/health")
    except OSError as exc:
        print(f"HEALTH FAIL: server on port {a.port} does not answer ({type(exc).__name__})")
        summary["health"] = {"error": type(exc).__name__}
        return finish(summary, a.json)
    checker = ((h.get("dictionary") or {}).get("czech_checker") or {}).get("available")
    summary["health"] = {k: h.get(k) for k in ("ready", "ok", "variant", "ggml_model", "cpu_threads", "engine",
                                                "file_engine", "load_seconds", "warmup_seconds", "error", "pid")}
    summary["health"]["casing_fix"] = checker
    print(f"HEALTH {'OK' if h.get('ready') else 'FAIL'}: ready={h.get('ready')} model={h.get('ggml_model')} "
          f"variant={h.get('variant')} threads={h.get('cpu_threads')} casing_fix={checker} error={h.get('error')}")
    ok = bool(h.get("ready"))
    if ok:
        try:
            out, dt = post_file(a.port, a.token, wav_path, a.language)
            text = str(out.get("text", ""))
            w = wer(ref, text) if ref else None
            good = bool(text) and (w is None or w <= a.max_wer)
            summary["file"] = {"seconds": round(dt, 2), "text": text, "wer": w, "ok": good}
            print(f"FILE {'OK' if good else 'FAIL'}: {dt:.2f} s, WER {w} %: {text}")
            ok = ok and good
        except Exception as exc:  # noqa: BLE001
            summary["file"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}", "ok": False}
            print(f"FILE FAIL: {type(exc).__name__}: {str(exc)[:200]}")
            ok = False
    if ok and not a.no_stream:
        try:
            s = stream(a.port, a.token, wav_path, a.language)
            s["wer"] = wer(ref, s["text"]) if ref else None
            s["ok"] = bool(s["text"]) and s["updates"] >= 2 and (s["wer"] is None or s["wer"] <= a.max_wer)
            summary["stream"] = s
            print(f"STREAM {'OK' if s['ok'] else 'FAIL'}: first text after {s['first_text_s']} s, {s['updates']} "
                  f"updates while speaking, final {s['final_after_end_s']} s after the end, WER {s['wer']} %: {s['text']}")
            ok = ok and s["ok"]
        except Exception as exc:  # noqa: BLE001
            summary["stream"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}", "ok": False}
            print(f"STREAM FAIL: {type(exc).__name__}: {str(exc)[:200]}")
            ok = False
    summary["ok"] = ok
    return finish(summary, a.json)


def finish(summary: dict, path) -> int:
    print("RESULT " + ("OK" if summary.get("ok") else "FAIL"))
    if path:
        Path(path).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
