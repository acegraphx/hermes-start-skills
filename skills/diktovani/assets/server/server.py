"""Parakeet TDT 0.6B v3 live dictation for Hermes, speaking WhisperLiveKit's /asr full-snapshot protocol.

Local dictation server of the `diktovani` package (Windows notebook, CPU only, loopback only). The Hermes plugin
`parakeet-diktovani` (provider `parakeet_diktovani`) connects to /asr for live dictation in Hermes Desktop (words
appear while the user speaks) and to /v1/audio/transcriptions for files (Telegram voice notes, Desktop's file
fallback). Configuration comes from server.env (see run_server.py); the package sets:
- PARAKEET_ENGINE=ggml: decodes with whisper.cpp's parakeet.dll (parakeet_ggml.py, release b5907) and a ggml Q4_K
  model on PARAKEET_CPU_THREADS threads; `onnx` keeps the onnx-asr path of the GPU original.
- PARAKEET_FILE_ENGINE=parakeet, FILE_FALLBACK_TO_UPSTREAM=0: files are decoded here; when that fails the Hermes
  plugin (not this server) sends the file to the user's previous speech-to-text provider.
- File audio is decoded with PyAV when installed, else with ffmpeg (PARAKEET_FFMPEG).
- PARAKEET_PRIORITY=below_normal lowers the process priority on Windows, so the user's own work keeps the CPU first.
Forked from a GPU live-dictation server (WhisperLiveKit protocol, optional Whisper upstream for files); the upstream
and /dictate code paths stay but are off in this package.

Live policy: re-transcribe the uncommitted window (at most LIVE_HARD_WINDOW_S) whenever >= LIVE_STEP_S of new
audio arrived. Once the window exceeds LIVE_MAX_WINDOW_S, commit the words that started more than LIVE_KEEP_TAIL_S
before its end, cutting at the latest real pause when one exists. Every normal cut advances the window by at least
MIN_PROGRESS s and lands between two tokens; a window that reaches the hard limit is always cut (forced progress),
so the window, the committed text and finalization are bounded. One model, one live stream, decodes serialized on
one dedicated thread. No audio or transcript text is logged or written to disk.
"""
from __future__ import annotations

import asyncio
import calendar
import concurrent.futures
import http.client
import io
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
import uuid
import wave
from contextlib import asynccontextmanager
from typing import Any, Optional

import numpy as np
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response

import textfix

LOG = logging.getLogger("hermes-parakeet-live")
SR = 16000
CFG: dict[str, Any] = {
    "model_dir": os.environ.get("PARAKEET_MODEL_DIR", ""),
    "variant": os.environ.get("PARAKEET_VARIANT", "fp16"),
    "provider": os.environ.get("PARAKEET_PROVIDER", "cuda"),
    "cap_gb": float(os.environ.get("PARAKEET_GPU_CAP_GB", "1.5")),
    "cpu_threads": int(os.environ.get("PARAKEET_CPU_THREADS", "4")),
    # Same local token as the Whisper server (its STT_API_KEY default); the proxy forwards it unchanged.
    "api_key": os.environ.get("STT_API_KEY", "local-dummy"),
    "upstream": os.environ.get("FILE_UPSTREAM", "http://127.0.0.1:8001").rstrip("/"),
    "step": float(os.environ.get("LIVE_STEP_S", "0.4")),
    "max_win": float(os.environ.get("LIVE_MAX_WINDOW_S", "18")),
    "keep_tail": float(os.environ.get("LIVE_KEEP_TAIL_S", "4")),
    "pause": float(os.environ.get("LIVE_PAUSE_S", "0.25")),
    "hard_win": float(os.environ.get("LIVE_HARD_WINDOW_S", "20")),
    "max_stream_s": float(os.environ.get("LIVE_MAX_STREAM_S", "960")),
    "finalize_timeout": float(os.environ.get("LIVE_FINALIZE_TIMEOUT_S", "12")),  # client waits 18 s
    "proxy_slots": int(os.environ.get("PROXY_SLOTS", "4")),
    # Parakeet drops or garbles speech followed by >~12 s of silence in one window (measured 2026-11-18), so
    # windows never carry long silence: after this much trailing silence the speech before it is committed.
    "pause_commit": float(os.environ.get("LIVE_PAUSE_COMMIT_S", "1.2")),
    "fake": os.environ.get("PARAKEET_FAKE", ""),
    # Who transcribes files (/v1/audio/transcriptions): "whisper" forwards them unchanged to FILE_UPSTREAM,
    # "parakeet" decodes them here (optionally with an upstream fallback). The code default is the GPU original's
    # "whisper"; this package's server.env sets "parakeet" (no upstream server exists on a notebook).
    "file_engine": os.environ.get("PARAKEET_FILE_ENGINE", "whisper"),
    # Optional dictation log of the /dictate route (text + audio, for building a personal fine-tune corpus). Off
    # unless PARAKEET_DICTATE_LOG_DIR is set; this package never sets it, so no audio or text is stored.
    "dictate_log_dir": os.environ.get("PARAKEET_DICTATE_LOG_DIR", ""),
    "dictate_log_text_days": float(os.environ.get("PARAKEET_DICTATE_LOG_TEXT_DAYS", "90")),
    "dictate_log_audio_days": float(os.environ.get("PARAKEET_DICTATE_LOG_AUDIO_DAYS", "90")),
    # CPU client box: whisper.cpp ggml runtime (parakeet.dll) instead of onnx-asr.
    "engine": os.environ.get("PARAKEET_ENGINE", "onnx"),
    "ggml_runtime": os.environ.get("PARAKEET_GGML_RUNTIME", ""),
    "ggml_model": os.environ.get("PARAKEET_GGML_MODEL", ""),
    "ffmpeg": os.environ.get("PARAKEET_FFMPEG", "ffmpeg"),
    "priority": os.environ.get("PARAKEET_PRIORITY", ""),
}
MARGIN = 0.12          # a cut lands this much before the first uncommitted word (keeps its onset)
FRAME = 0.08           # Parakeet TDT timestamp resolution (one encoder frame)
MIN_PROGRESS = 1.0     # a normal commit cut advances the window by at least this much audio
PAD = SR // 2          # pad windows to 0.5 s multiples: fewer distinct shapes, less arena fragmentation
MAX_FRAME = 256 * 1024  # plugin contract (_MAX_PCM_FRAME_BYTES)
IDLE_S = 130.0
MAX_FILE_BYTES = 100 * 1024 * 1024
STUCK_DECODE_S = 10.0
HEARTBEAT_S = 2.0      # resend the current snapshot at least this often (client idle-socket timeout is 10 s)
MAX_FILE_SECONDS = 3 * 3600
MAX_ACTIVE_FILES = 2   # like the Whisper server: a third concurrent file gets 503
FILE_CHUNK_MIN, FILE_CHUNK_MAX = 10.0, 18.0  # file audio is decoded in speech chunks of at most 18 s
FILE_FALLBACK = os.environ.get("FILE_FALLBACK_TO_UPSTREAM", "1") == "1"  # Parakeet failure -> Whisper
STATE: dict[str, Any] = {"model": None, "ready": False, "error": None, "active_streams": 0, "active_files": 0,
                         "decode_active": 0, "load_s": None, "warmup_s": None, "streams_total": 0,
                         "decode_s_last": None, "decode_started": None, "stream_started": None, "providers": [],
                         "files_total": 0, "file_fallbacks": 0, "file_audio_s_total": 0.0, "files_forwarded": 0}
_DECODE_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="parakeet-decode")
_LOCK: Optional[asyncio.Lock] = None
_PROXY_SEM: Optional[asyncio.Semaphore] = None
# Text post-processing (textfix.py): phrase-boundary casing + replacement dictionary for everything sent to a
# client (never for responses forwarded from Whisper). A missing/broken Czech checker only disables the casing fix.
TEXTFIX = textfix.TextFix(os.environ.get("PARAKEET_DICT_PATH", textfix.DEFAULT_DICT_PATH),
                          os.environ.get("PARAKEET_HUNSPELL", textfix.DEFAULT_HUNSPELL))


def _lock() -> asyncio.Lock:
    global _LOCK
    if _LOCK is None:
        _LOCK = asyncio.Lock()
    return _LOCK


def _proxy_sem() -> asyncio.Semaphore:
    global _PROXY_SEM
    if _PROXY_SEM is None:
        _PROXY_SEM = asyncio.Semaphore(CFG["proxy_slots"])
    return _PROXY_SEM


class _Result:
    def __init__(self, words: list[tuple[str, float]]):
        self.tokens = [w for w, _ in words]
        self.timestamps = [t for _, t in words]
        self.text = "".join(self.tokens).strip()


class FakeModel:
    """Test stand-in: one word per 0.5 s of non-silent audio, timestamps on the 0.5 s grid."""

    def recognize(self, audio, sample_rate=SR):
        words = []
        for k in range(len(audio) // (SR // 2)):
            seg = audio[k * (SR // 2):(k + 1) * (SR // 2)]
            if float(np.abs(seg).mean()) > 1e-4:
                words.append((f" w{int(round(float(seg[0]) * 1000))}", k * 0.5))
        return _Result(words)


class SpikeModel:
    """Test stand-in with exact word positions: every sample with |x| > 0.5 is one word ' w<round(100|x|)>',
    timestamped on the 0.08 s frame grid like Parakeet TDT."""

    def recognize(self, audio, sample_rate=SR):
        idx = np.nonzero(np.abs(audio) > 0.5)[0]
        return _Result([(f" w{int(round(abs(float(audio[i])) * 100))}", int(i / SR / FRAME) * FRAME) for i in idx])


class SpanModel:
    """Test stand-in with word spans: each run of constant amplitude v (|v| >= 0.05) is one word ' w<round(100v)>'
    at the run start (0.08 s frames). A window that starts inside a run still hears that word, like a real
    model hearing the tail of a split word."""

    def recognize(self, audio, sample_rate=SR):
        vals = np.round(np.abs(audio) * 100).astype(np.int32)
        vals[vals < 5] = 0
        edges = np.flatnonzero(np.diff(vals, prepend=0, append=0) != 0)
        words = [(f" w{int(vals[s])}", int(s / SR / FRAME) * FRAME)
                 for s, e in zip(edges[:-1], edges[1:]) if s < len(vals) and vals[s]]
        return _Result(words)


def _find_sessions(obj, depth: int = 0, seen: Optional[set] = None) -> list:
    import onnxruntime as ort
    seen = set() if seen is None else seen
    if id(obj) in seen or depth > 5:
        return []
    seen.add(id(obj))
    if isinstance(obj, ort.InferenceSession):
        return [obj]
    found = []
    for value in (getattr(obj, "__dict__", None) or {}).values():
        found += _find_sessions(value, depth + 1, seen)
    return found


def _set_priority() -> None:
    """PARAKEET_PRIORITY=below_normal: Windows BELOW_NORMAL_PRIORITY_CLASS for the whole process (decode threads
    included), so the box's scheduled jobs win the CPU when both run. No-op elsewhere or when unset."""
    if CFG["priority"] != "below_normal" or os.name != "nt":
        return
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    if not kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), 0x00004000):
        LOG.warning("could not lower the process priority")


def load_model():
    if CFG["fake"] == "spikes":
        return SpikeModel()
    if CFG["fake"]:
        return FakeModel()
    if CFG["engine"] == "ggml":
        from parakeet_ggml import GgmlParakeet

        def _ggml_log(level: int, text: str) -> None:
            LOG.warning("ggml[%d]: %s", level, text[:300])

        model = GgmlParakeet(CFG["ggml_runtime"], CFG["ggml_model"], CFG["cpu_threads"], log=_ggml_log)
        STATE["providers"].append(["ggml-cpu", f"threads={CFG['cpu_threads']}", os.path.basename(CFG["ggml_model"])])
        return model
    import onnxruntime as ort
    so = None
    if CFG["provider"] == "cuda":
        ort.preload_dlls()
        providers = [("CUDAExecutionProvider", {"device_id": 0, "gpu_mem_limit": int(CFG["cap_gb"] * 1024**3),
                                                "arena_extend_strategy": "kSameAsRequested"})]
    else:
        providers = ["CPUExecutionProvider"]
        so = ort.SessionOptions()
        so.intra_op_num_threads = CFG["cpu_threads"]
    import onnx_asr
    model = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", CFG["model_dir"], providers=providers,
                                sess_options=so).with_timestamps()
    sessions = _find_sessions(model)
    if not sessions:
        raise RuntimeError("no ONNX Runtime session found inside the loaded model")
    for s in sessions:
        s.disable_fallback()  # a CUDA failure must surface, not silently continue on CPU
        STATE["providers"].append(s.get_providers())
    if CFG["provider"] == "cuda" and any("CUDAExecutionProvider" not in p for p in STATE["providers"]):
        raise RuntimeError(f"CUDA provider not active: {STATE['providers']}")
    return model


def decode(model, audio: np.ndarray) -> tuple[list[str], list[float]]:
    n = len(audio)
    padded = -(-n // PAD) * PAD
    if padded > n:
        audio = np.concatenate([audio, np.zeros(padded - n, dtype=np.float32)])
    r = model.recognize(audio, sample_rate=SR)
    return list(r.tokens), [float(t) for t in r.timestamps]


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        if not CFG["api_key"]:
            raise RuntimeError("STT_API_KEY must not be empty")
        _set_priority()
        loop = asyncio.get_running_loop()
        try:
            await asyncio.to_thread(TEXTFIX.load)  # Czech checker + dictionary, before ready; never fatal
        except Exception:  # noqa: BLE001
            LOG.warning("text post-processing unavailable")
        t0 = time.perf_counter()
        model = await loop.run_in_executor(_DECODE_POOL, load_model)
        STATE["load_s"] = round(time.perf_counter() - t0, 2)
        t0 = time.perf_counter()
        rng = np.random.default_rng(0)
        for seconds in (1.0, CFG["hard_win"]):  # real kernels for the shapes live dictation uses
            audio = (rng.standard_normal(int(SR * seconds)) * 1e-3).astype(np.float32)
            await loop.run_in_executor(_DECODE_POOL, decode, model, audio)
        STATE["warmup_s"] = round(time.perf_counter() - t0, 2)
        STATE["model"] = model
        STATE["ready"] = True
        LOG.warning("ready: variant=%s provider=%s cap_gb=%s load=%.1fs warmup=%.1fs czech_checker=%s (%.1fs) "
                    "replacements=%d", CFG["variant"], CFG["provider"], CFG["cap_gb"], STATE["load_s"],
                    STATE["warmup_s"], "on" if TEXTFIX.checker.available else "off", TEXTFIX.checker.load_s or 0.0,
                    len(TEXTFIX.store.current().map))
    except Exception as exc:  # noqa: BLE001 - report through /health, never crash-loop silently
        STATE["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        LOG.exception("startup failed")
    yield


app = FastAPI(title="Hermes Parakeet live dictation", lifespan=lifespan)


@app.get("/health")
async def health():
    now = time.monotonic()
    stream_age = None if STATE["stream_started"] is None else round(now - STATE["stream_started"], 1)
    decode_age = None if STATE["decode_started"] is None else round(now - STATE["decode_started"], 2)
    stuck = ((stream_age is not None and stream_age > CFG["max_stream_s"] + 60) or
             (decode_age is not None and decode_age > STUCK_DECODE_S))
    return {"ok": STATE["ready"] and not stuck, "ready": STATE["ready"], "resident_ready": STATE["ready"],
            "warmup_complete": STATE["warmup_s"] is not None, "streaming_ready": STATE["ready"], "stuck": stuck,
            "service": "parakeet-diktovani", "model": "parakeet-tdt-0.6b-v3", "variant": CFG["variant"],
            "engine": CFG["engine"], "cpu_threads": CFG["cpu_threads"],
            "ggml_model": os.path.basename(CFG["ggml_model"]) if CFG["engine"] == "ggml" else None,
            "live_step_s": CFG["step"], "pause_commit_s": CFG["pause_commit"],
            "device": CFG["provider"], "providers": STATE["providers"],
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES", ""), "gpu_cap_gb": CFG["cap_gb"],
            "file_upstream": CFG["upstream"], "active_streams": STATE["active_streams"],
            "active_files": STATE["active_files"], "decode_active": STATE["decode_active"],
            "stream_age_s": stream_age, "decode_age_s": decode_age, "pid": os.getpid(),
            "load_seconds": STATE["load_s"], "warmup_seconds": STATE["warmup_s"],
            "streams_total": STATE["streams_total"], "decode_seconds_last": STATE["decode_s_last"],
            "files_total": STATE["files_total"], "file_audio_seconds_total": STATE["file_audio_s_total"],
            "file_fallbacks_to_whisper": STATE["file_fallbacks"], "file_engine": CFG["file_engine"],
            "files_forwarded_to_whisper": STATE["files_forwarded"],
            "max_window_s": CFG["max_win"], "hard_window_s": CFG["hard_win"], "error": STATE["error"],
            "dictate_log": {"enabled": bool(CFG["dictate_log_dir"]), "saved": STATE.get("dictate_logged", 0)},
            "dictionary": TEXTFIX.health()}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # never re-send the bearer token elsewhere
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _json_error(status: int, message: str) -> tuple[int, bytes, str]:
    return status, json.dumps({"error": message}).encode(), "application/json"


def _forward(method: str, path: str, body: Optional[bytes], headers: dict[str, str]) -> tuple[int, bytes, str]:
    try:
        req = urllib.request.Request(CFG["upstream"] + path, data=body, method=method,
                                     headers={k: v for k, v in headers.items() if v})
        with _OPENER.open(req, timeout=610) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "application/json")
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            return _json_error(502, "file transcription upstream redirected; refused")
        try:
            data = e.read()
        except (OSError, http.client.HTTPException):
            data = b""
        ctype = (e.headers.get("Content-Type") if e.headers else None) or "application/json"
        return e.code, data or json.dumps({"error": f"upstream HTTP {e.code}"}).encode(), ctype
    except (OSError, http.client.HTTPException, ValueError) as e:
        return _json_error(502, f"file transcription upstream unavailable ({type(e).__name__})")


async def _forward_file(request: Request) -> Response:
    """file_engine=whisper: the request goes to the Whisper server byte for byte (it checks the token again)."""
    sem = _proxy_sem()
    if sem.locked():
        return JSONResponse({"error": "file proxy is busy; retry later"}, status_code=503)
    async with sem:
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                return JSONResponse({"error": "Audio upload exceeds 100 MiB"}, status_code=413)
            chunks.append(chunk)
        headers = {"Content-Type": request.headers.get("content-type", ""),
                   "Authorization": request.headers.get("authorization", ""), "Accept": "application/json"}
        STATE["active_files"] += 1
        try:
            status, data, ctype = await asyncio.to_thread(_forward, "POST", "/v1/audio/transcriptions",
                                                          b"".join(chunks), headers)
        finally:
            STATE["active_files"] -= 1
    STATE["files_forwarded"] += 1
    return Response(content=data, status_code=status, media_type=ctype)


@app.post("/v1/audio/transcriptions")
async def transcriptions(request: Request):
    """OpenAI-style file transcription. file_engine=whisper (default): forwarded unchanged to the Whisper server.
    file_engine=parakeet: decoded here with the Whisper server's fields and reply shape (model/language accepted,
    `response_format` json|text|verbose_json); a Parakeet failure is retried once on Whisper."""
    return await _transcribe_request(request, CFG["file_engine"])


@app.post("/dictate/v1/audio/transcriptions")
async def dictate_transcriptions(request: Request):
    """Push-to-talk dictation from an OpenAI-compatible desktop dictation client: always decoded on Parakeet
    (model + textfix), whatever file_engine says. Same fields, replies, limits and upstream fallback as the native
    route. Not used by the Hermes plugin."""
    return await _transcribe_request(request, "parakeet", log=True)


_DICTATE_FILE_RE = re.compile(r"(\d{8}T\d{6}Z)-[0-9a-f-]{36}\.(json|wav)")
_DICTATE_MAX_CHARS = 200_000


def _write_private(dir_fd: int, name: str, payload: bytes) -> None:
    tmp = f".{name}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        try:
            os.unlink(tmp, dir_fd=dir_fd)
        except OSError:
            pass
        raise


def _write_dictate_log(audio: np.ndarray, text: str, started: float, client: str) -> None:
    """<UTC yyyymmddThhmmssZ>-<uuid4>.wav (16 kHz mono int16) + .json in PARAKEET_DICTATE_LOG_DIR, 0700/0600,
    then prune own files past the retention by the time in the name. Same record shape as the Desktop plugin's log
    with source "dictate". Never raises; logs no text."""
    root = CFG["dictate_log_dir"]
    if not root or not text.strip():
        return
    try:
        os.makedirs(root, mode=0o700, exist_ok=True)
        os.chmod(root, 0o700)
        dir_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            stem = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(started)) + f"-{uuid.uuid4()}"
            pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes(pcm)
            now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            record = {"schema": 1, "id": stem.split("-", 1)[1], "source": "dictate", "client": client[:80],
                      "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started)),
                      "updated_at": now_iso, "duration_s": round(len(audio) / SR, 2),
                      "text": text[:_DICTATE_MAX_CHARS], "chars": len(text), "audio": f"{stem}.wav",
                      "audio_truncated": False, "server": "hermes-parakeet-live", "model_dir": CFG["model_dir"]}
            _write_private(dir_fd, f"{stem}.wav", buf.getvalue())
            _write_private(dir_fd, f"{stem}.json", (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
            now = time.time()
            for entry in os.scandir(dir_fd):
                m = _DICTATE_FILE_RE.fullmatch(entry.name)
                if m is None or not entry.is_file(follow_symlinks=False):
                    continue
                created = calendar.timegm(time.strptime(m.group(1), "%Y%m%dT%H%M%SZ"))
                days = CFG["dictate_log_text_days"] if m.group(2) == "json" else CFG["dictate_log_audio_days"]
                if now - created > days * 86400:
                    os.unlink(entry.name, dir_fd=dir_fd)
        finally:
            os.close(dir_fd)
        STATE["dictate_logged"] = STATE.get("dictate_logged", 0) + 1
    except Exception as exc:  # noqa: BLE001 - the dictation already succeeded; never fail it for the log
        LOG.warning("dictate log not saved (%s)", type(exc).__name__)


async def _transcribe_request(request: Request, engine: str, log: bool = False):
    started = time.time()
    if request.headers.get("authorization") != f"Bearer {CFG['api_key']}":
        return JSONResponse({"error": "Invalid or missing API key"}, status_code=401)
    length = request.headers.get("content-length", "")
    if not length.isdigit():
        return JSONResponse({"error": "Content-Length required"}, status_code=411)
    if int(length) > MAX_FILE_BYTES:
        return JSONResponse({"error": "Audio upload exceeds 100 MiB"}, status_code=413)
    if engine != "parakeet":
        return await _forward_file(request)
    if STATE["active_files"] >= MAX_ACTIVE_FILES:
        return JSONResponse({"error": "Local STT file queue is full; retry later"}, status_code=503)
    STATE["active_files"] += 1
    form = None
    try:
        body = await request.body()
        if len(body) > MAX_FILE_BYTES:
            return JSONResponse({"error": "Audio upload exceeds 100 MiB"}, status_code=413)
        form = await request.form(max_files=1, max_fields=16)
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            return JSONResponse({"error": "multipart field 'file' is required"}, status_code=400)
        data = await upload.read()
        if not data:
            return JSONResponse({"error": "Empty audio file"}, status_code=400)
        fmt = str(form.get("response_format") or "json").strip()
        lang = str(form.get("language") or "").strip() or None
        try:
            if not STATE["ready"]:
                raise RuntimeError("Parakeet is not ready")
            audio = await asyncio.to_thread(_load_audio, data)
            text, segments = await transcribe_file(audio)
        except Exception as exc:  # noqa: BLE001 - never lose a voice note: retry on Whisper
            LOG.warning("file transcription on Parakeet failed: %s", type(exc).__name__)
            if not FILE_FALLBACK:
                return JSONResponse({"error": f"transcription failed ({type(exc).__name__})"}, status_code=500)
            STATE["file_fallbacks"] += 1
            headers = {"Content-Type": request.headers.get("content-type", ""),
                       "Authorization": request.headers.get("authorization", ""), "Accept": "application/json"}
            status, out, ctype = await asyncio.to_thread(_forward, "POST", "/v1/audio/transcriptions", body, headers)
            return Response(content=out, status_code=status, media_type=ctype)
        STATE["files_total"] += 1
        STATE["file_audio_s_total"] = round(STATE["file_audio_s_total"] + len(audio) / SR, 1)
        if log and CFG["dictate_log_dir"]:
            await asyncio.to_thread(_write_dictate_log, audio, text, started,
                                    request.headers.get("user-agent", "")[:200])
        if fmt == "text":
            return JSONResponse(content=text)
        result: dict[str, Any] = {"text": text, "language": lang or "auto", "duration": round(len(audio) / SR, 3),
                                  "model": "parakeet-tdt-0.6b-v3"}
        if fmt == "verbose_json":
            result["segments"] = segments
        return result
    finally:
        STATE["active_files"] -= 1
        if form is not None:
            await form.close()


@app.get("/v1/models")
async def models(request: Request):
    if CFG["file_engine"] != "parakeet":
        status, data, ctype = await asyncio.to_thread(
            _forward, "GET", "/v1/models", None, {"Authorization": request.headers.get("authorization", "")})
        return Response(content=data, status_code=status, media_type=ctype)
    # 'large-v3' stays listed because existing clients are configured with that name; Parakeet serves it.
    return {"object": "list", "data": [{"id": "parakeet-tdt-0.6b-v3", "object": "model", "owned_by": "local"},
                                       {"id": "large-v3", "object": "model", "owned_by": "local"}]}


@app.get("/dictate/v1/models")
async def dictate_models(request: Request):
    if request.headers.get("authorization") != f"Bearer {CFG['api_key']}":
        return JSONResponse({"error": "Invalid or missing API key"}, status_code=401)
    return {"object": "list", "data": [{"id": "parakeet-tdt-0.6b-v3", "object": "model", "owned_by": "local"}]}


def _rms(a: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(a)))) if len(a) else 0.0


SPEECH_FRAME = SR // 50  # 20 ms
SPEECH_ONSET_KEEP = 0.3  # seconds of audio kept before detected speech (onset protection)
SPEECH_END_KEEP = 0.5    # seconds decoded after the last speech frame (quiet word endings)


def _speech_span(window: np.ndarray) -> Optional[tuple[float, float]]:
    """(first, end) of frames carrying speech energy, in seconds into the window; None if all quiet.

    Threshold: above max(-48 dBFS, min(3 x 20th-percentile frame RMS, 0.1 x 95th percentile)), robust both for
    windows that are mostly silence and for windows that are all speech."""
    n = len(window) // SPEECH_FRAME
    if n == 0:
        return None
    rms = np.sqrt(np.mean(np.square(window[:n * SPEECH_FRAME].reshape(n, SPEECH_FRAME)), axis=1))
    thr = max(0.004, min(3.0 * float(np.percentile(rms, 20)), 0.1 * float(np.percentile(rms, 95))))
    idx = np.flatnonzero(rms > thr)
    if not len(idx):
        return None
    return idx[0] * 0.02, (idx[-1] + 1) * 0.02


async def decode_locked(window: np.ndarray) -> tuple[list[str], list[float]]:
    """One decode on the dedicated thread; the lock is held until the GPU work has really finished, even if the
    awaiting task is cancelled, so live streams and file jobs never decode concurrently."""
    loop = asyncio.get_running_loop()
    async with _lock():
        STATE["decode_active"] += 1
        STATE["decode_started"] = time.monotonic()
        fut = loop.run_in_executor(_DECODE_POOL, decode, STATE["model"], window)
        try:
            return await asyncio.shield(fut)
        except asyncio.CancelledError:
            while not fut.done():
                try:
                    await asyncio.wait({fut})
                except asyncio.CancelledError:
                    continue
            raise
        finally:
            STATE["decode_s_last"] = round(time.monotonic() - STATE["decode_started"], 3)
            STATE["decode_started"] = None
            STATE["decode_active"] -= 1


def _load_audio_ffmpeg(data: bytes) -> np.ndarray:
    """PyAV-free decoder: the bytes go to ffmpeg through a private temp file (webm/opus needs a seekable input),
    16 kHz mono s16le comes back on stdout. Same contract as _load_audio, including the 3 h cap."""
    import subprocess
    import tempfile
    fd, path = tempfile.mkstemp(prefix="diktovani-", suffix=".bin")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run([CFG["ffmpeg"], "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "1", "-ar", str(SR),
                               "-t", str(MAX_FILE_SECONDS + 1), "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=600, check=False, creationflags=flags)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if proc.returncode != 0:
        raise ValueError(f"ffmpeg could not decode the audio (exit {proc.returncode})")
    pcm = proc.stdout[: len(proc.stdout) - len(proc.stdout) % 2]
    if len(pcm) // 2 > MAX_FILE_SECONDS * SR:
        raise ValueError("audio longer than 3 hours")
    if not pcm:
        raise ValueError("no audio stream")
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


def _load_audio(data: bytes) -> np.ndarray:
    """Decode any container/codec ffmpeg knows (webm/opus, ogg, wav, mp3, m4a ...) to 16 kHz mono float32."""
    try:
        import av
    except ImportError:
        return _load_audio_ffmpeg(data)
    parts, total = [], 0
    with av.open(io.BytesIO(data), mode="r") as container:
        streams = [s for s in container.streams if s.type == "audio"]
        if not streams:
            raise ValueError("no audio stream")
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SR)
        for frame in container.decode(streams[0]):
            for out in resampler.resample(frame):
                a = out.to_ndarray().reshape(-1)
                parts.append(a)
                total += len(a)
                if total > MAX_FILE_SECONDS * SR:
                    raise ValueError("audio longer than 3 hours")
        for out in resampler.resample(None):
            parts.append(out.to_ndarray().reshape(-1))
    return np.concatenate(parts).astype(np.float32) if parts else np.zeros(0, dtype=np.float32)


def _file_chunks(audio: np.ndarray) -> list[tuple[int, int]]:
    """Sample ranges of speech chunks <= FILE_CHUNK_MAX s: split at pauses >= LIVE_PAUSE_COMMIT_S (silence dropped,
    0.3 s kept before / 0.5 s after speech), long phrases cut at the quietest 20 ms frame 10-18 s in. Parakeet never
    sees long silence (it drops speech followed by ~12-15 s of it)."""
    n = len(audio) // SPEECH_FRAME
    if n == 0:
        return []
    rms = np.sqrt(np.mean(np.square(audio[:n * SPEECH_FRAME].reshape(n, SPEECH_FRAME)), axis=1))
    thr = max(0.004, min(3.0 * float(np.percentile(rms, 20)), 0.1 * float(np.percentile(rms, 95))))
    idx = np.flatnonzero(rms > thr)
    if not len(idx):
        return []
    gap = int(CFG["pause_commit"] / 0.02)
    regions, start, prev = [], int(idx[0]), int(idx[0])
    for k in idx[1:]:
        k = int(k)
        if k - prev > gap:
            regions.append((start, prev + 1))
            start = k
        prev = k
    regions.append((start, prev + 1))
    onset, tail = int(SPEECH_ONSET_KEEP / 0.02), int(SPEECH_END_KEEP / 0.02)
    lo_f, hi_f = int(FILE_CHUNK_MIN / 0.02), int(FILE_CHUNK_MAX / 0.02)
    chunks = []
    for s, e in regions:
        s, e = max(0, s - onset), min(n, e + tail)
        while e - s > hi_f:
            cut = s + lo_f + int(np.argmin(rms[s + lo_f:s + hi_f]))
            chunks.append((s, cut))
            s = cut
        chunks.append((s, e))
    return [(a * SPEECH_FRAME, min(len(audio), b * SPEECH_FRAME)) for a, b in chunks]


async def transcribe_file(audio: np.ndarray) -> tuple[str, list[dict[str, Any]]]:
    texts, segments = [], []
    for a, b in _file_chunks(audio):
        toks, _ = await decode_locked(audio[a:b].copy())
        text = "".join(toks).strip()
        if text:
            prev = texts[-1] if texts else ""
            text = TEXTFIX.fix_boundary(prev, text)  # every chunk is a fresh window, like a live pause commit
            texts.append(text)
            segments.append({"id": len(segments), "start": round(a / SR, 2), "end": round(b / SR, 2),
                             "text": TEXTFIX.replace(text, prev)})
    return TEXTFIX.replace(" ".join(texts)), segments


class _Committed(list):
    """Committed tokens. Every `+=` appends tokens that start a newly decoded window (pause commit, cut, forced
    progress, final flush); Parakeet capitalizes such a first word as a sentence start, so when it continues the
    committed text TEXTFIX lowercases that one character. Token boundaries and timestamps are untouched."""

    def __iadd__(self, toks):
        toks = list(toks)
        if toks and self:
            toks = TEXTFIX.fix_tokens(self, toks)
        return super().__iadd__(toks)


class LiveStream:
    """One utterance: uncommitted audio window, committed tokens and the current hypothesis."""

    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.buf = np.zeros(0, dtype=np.float32)   # audio since the commit point
        self.total = 0.0                            # seconds received
        self.decoded_upto = 0.0
        self.committed: list[str] = _Committed()
        self.hyp: list[str] = []
        self.sent: Optional[tuple[str, str]] = None
        self.last_send = time.monotonic()
        self.wake = asyncio.Event()
        self.eof = False

    def add(self, pcm: bytes) -> None:
        a = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        self.buf = np.concatenate([self.buf, a])
        self.total += len(a) / SR
        if len(self.buf) > 3 * int(CFG["hard_win"] * SR):
            raise RuntimeError("live transcription fell behind the incoming audio")
        self.wake.set()

    def texts(self) -> tuple[str, str]:
        committed, pending = "".join(self.committed).strip(), "".join(self.hyp).strip()
        if committed and pending:  # the pending window also starts fresh after the committed text
            pending = TEXTFIX.fix_boundary(committed, pending)
        return committed, pending

    def output(self) -> tuple[str, str]:
        """What the client sees: texts() after the replacement dictionary (committed and pending separately)."""
        return TEXTFIX.render(*self.texts())

    async def _decode(self, window: np.ndarray) -> tuple[list[str], list[float]]:
        return await decode_locked(window)

    @staticmethod
    def _boundary(window: np.ndarray, prev: float, start: float) -> float:
        """Cut point between the previous token and the word starting at `start`: the quietest 5 ms frame in
        [max(prev + FRAME, start - 0.24), start + FRAME] (middle of the quietest run), so neither the previous
        word's tail nor the next word's onset is split. The search reaches one frame past `start` because TDT
        timestamps are frame-quantized: the real onset can lie up to one frame later."""
        lo, hi = max(prev + FRAME, start - 0.24), start + FRAME
        a, b = int(lo * SR), min(int(hi * SR), len(window))
        hop = int(0.005 * SR)
        if b - a < 2 * hop:
            return max(start - MARGIN, (prev + start) / 2)
        n = (b - a) // hop
        energy = np.mean(np.square(window[a:a + n * hop].reshape(n, hop)), axis=1)
        quietest = np.flatnonzero(energy <= energy.min() * 1.0001 + 1e-12)
        k = int(quietest[len(quietest) // 2])
        return (a + k * hop + hop / 2) / SR

    def _cut(self, toks: list[str], i: int, cut: float) -> None:
        self.committed += toks[:i]
        self.hyp = toks[i:]
        self.buf = self.buf[int(cut * SR):]

    def _commit(self, window: np.ndarray, toks: list[str], stamps: list[float], limit: float) -> bool:
        """Commit before the latest usable word start <= limit; prefer one that follows real silence."""
        speech = _rms(window) or 1e-9
        candidates = []
        for i in range(1, len(toks)):
            if not toks[i].startswith(" "):
                continue
            start, prev = stamps[i], stamps[i - 1]
            if start > limit:
                break
            if start - prev <= MARGIN + FRAME:   # too close: no room for a cut between the two tokens
                continue
            cut = self._boundary(window, prev, start)
            if cut < MIN_PROGRESS:
                continue
            around = window[max(0, int((cut - 0.02) * SR)):int((cut + 0.02) * SR)]
            quiet = start - prev >= CFG["pause"] and _rms(around) < 0.3 * speech
            candidates.append((i, cut, quiet))
        if not candidates:
            return False
        i, cut, _ = ([c for c in candidates if c[2]] or candidates)[-1]
        self._cut(toks, i, cut)
        return True

    def _force(self, window: np.ndarray, toks: list[str], stamps: list[float]) -> None:
        """The window reached the hard limit without a usable cut: make progress no matter what.

        A cut is only ever placed at a clean word boundary (gap to the previous token > MARGIN + FRAME), so no
        token is split and re-heard in the next window. Without any clean boundary (e.g. 'a tak' then silence),
        all words are kept once and only the audio after them is dropped."""
        win_len = len(window) / SR
        clean = []
        for i in range(1, len(toks)):
            if toks[i].startswith(" ") and stamps[i] - stamps[i - 1] > MARGIN + FRAME:
                cut = self._boundary(window, stamps[i - 1], stamps[i])
                if cut >= 0.3:
                    clean.append((i, cut))
        if clean:
            i, cut = ([c for c in clean if c[1] <= win_len - CFG["keep_tail"]] or clean[:1])[-1]
            self._cut(toks, i, cut)
            return
        # No clean boundary: keep the words once, drop the audio after them, keep the last tail in case
        # speech is just starting there.
        self.committed += toks
        self.hyp = []
        drop = max((stamps[-1] + 0.6) if toks else 0.0, win_len - CFG["keep_tail"])
        self.buf = self.buf[int(min(drop, win_len) * SR):]

    async def step(self) -> None:
        if len(self.buf) < int(0.3 * SR):
            return
        upto = self.total
        hard = int(CFG["hard_win"] * SR)
        span = _speech_span(self.buf[:hard])
        if span is None:
            # Only silence so far: nothing to decode; keep a short tail for the next onset.
            keep = int(SPEECH_ONSET_KEEP * SR)
            if len(self.buf) > keep:
                self.buf = self.buf[len(self.buf) - keep:]
            self.decoded_upto = upto
            self.hyp = []
            return
        first, end = span
        if first > SPEECH_ONSET_KEEP + 0.2:  # leading silence would skew the model's feature normalization
            shift = first - SPEECH_ONSET_KEEP
            self.buf = self.buf[int(shift * SR):]
            end -= shift
        window = self.buf[:hard].copy()
        win_len = len(window) / SR
        if win_len - end >= CFG["pause_commit"]:
            # A pause ended this phrase: decode it without the silence after it and commit all of it.
            eff = min(win_len, end + SPEECH_END_KEEP)
            toks, _ = await self._decode(window[: int(eff * SR)])
            self.decoded_upto = upto
            self.committed += toks
            self.hyp = []
            self.buf = self.buf[int(eff * SR):]
            return
        toks, stamps = await self._decode(window)
        self.decoded_upto = upto
        self.hyp = toks
        done = False
        if win_len > CFG["max_win"] and toks:
            done = self._commit(window, toks, stamps, win_len - CFG["keep_tail"])
        if not done and (win_len >= CFG["hard_win"] - 0.05 or (not toks and win_len > CFG["max_win"])):
            self._force(window, toks, stamps)

    async def send_snapshot(self, force: bool = False) -> None:
        committed, pending = self.output()
        if force or (committed, pending) != self.sent:
            self.sent = (committed, pending)
            self.last_send = time.monotonic()
            await self.ws.send_json({"status": "active_transcription",
                                     "lines": [{"speaker": 1, "text": committed}] if committed else [],
                                     "buffer_transcription": pending})

    async def worker(self) -> None:
        while not self.eof:
            await self.wake.wait()
            self.wake.clear()
            if self.eof:
                break
            if self.total - self.decoded_upto >= CFG["step"]:
                await self.step()
                await self.send_snapshot()
            if time.monotonic() - self.last_send >= HEARTBEAT_S:
                # The plugin's websocket keeps the 10 s timeout of its connect() socket, so a silent server
                # gets dropped (code 1006) during a long pause. WhisperLiveKit streams continuously; so do we.
                await self.send_snapshot(force=True)

    async def finalize(self) -> None:
        hard = int(CFG["hard_win"] * SR)
        for _ in range(100):  # only a slow backend leaves > hard_win; every step() on a full window progresses
            if len(self.buf) <= hard:
                break
            before = len(self.buf)
            await self.step()
            if len(self.buf) >= before:  # defensive: never loop without progress
                self.committed += self.hyp
                self.hyp = []
                self.buf = self.buf[hard:]
        span = _speech_span(self.buf[:hard])
        if span is not None:  # decode only the speech, never the silence around it
            first, end = span
            a = int(max(0.0, first - SPEECH_ONSET_KEEP) * SR)
            b = int(min(len(self.buf) / SR, end + SPEECH_END_KEEP) * SR)
            toks, _ = await self._decode(self.buf[a:b].copy())
            self.committed += toks
        self.hyp = []
        self.buf = np.zeros(0, dtype=np.float32)
        await self.send_snapshot(force=True)
        committed, _ = self.output()
        await self.ws.send_json({"type": "ready_to_stop", "buffer_transcription": "",
                                 "lines": [{"speaker": 1, "text": committed}] if committed else []})


async def _reject(ws: WebSocket, code: int, reason: str) -> None:
    # Accept first so the client sees the close code (before accept, uvicorn turns it into a bare HTTP 403).
    await ws.accept()
    await ws.close(code=code, reason=reason)


@app.websocket("/asr")
async def asr(ws: WebSocket):
    if not STATE["ready"]:
        return await _reject(ws, 1013, "STT is not ready")
    if ws.headers.get("authorization") != f"Bearer {CFG['api_key']}":
        return await _reject(ws, 4401, "invalid or missing API token")
    if STATE["active_streams"]:
        return await _reject(ws, 4409, "live dictation already active; use file fallback")
    if ws.query_params.get("mode", "full") != "full":
        return await _reject(ws, 4400, "This deployment supports full snapshots only")
    STATE["active_streams"] += 1
    STATE["streams_total"] += 1
    STATE["stream_started"] = time.monotonic()
    stream = LiveStream(ws)
    worker: Optional[asyncio.Task] = None
    try:
        await ws.accept()
        await ws.send_json({"type": "config", "useAudioWorklet": True, "mode": "full"})
        worker = asyncio.create_task(stream.worker())
        while True:
            frame = await asyncio.wait_for(ws.receive_bytes(), timeout=IDLE_S)
            if len(frame) > MAX_FRAME or len(frame) % 2:
                raise ValueError("Expected bounded 16 kHz mono s16le PCM frames")
            if frame == b"":
                break
            stream.add(frame)
            if stream.total > CFG["max_stream_s"]:
                raise ValueError("live dictation exceeded the maximum stream length")
            if worker.done():
                worker.result()  # surface a worker failure
        stream.eof = True
        stream.wake.set()
        await worker
        await asyncio.wait_for(stream.finalize(), CFG["finalize_timeout"])
        LOG.warning("stream %d done: %.1f s audio", STATE["streams_total"], stream.total)
    except WebSocketDisconnect as exc:
        LOG.warning("stream %d: client disconnected (code %s) after %.1f s audio, eof=%s", STATE["streams_total"],
                    getattr(exc, "code", "?"), stream.total, stream.eof)
    except Exception as exc:  # noqa: BLE001 - report to the client, never leak audio/text
        LOG.warning("live stream failed: %s", type(exc).__name__)
        try:
            await ws.send_json({"type": "error", "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        except Exception:  # noqa: BLE001
            pass
    finally:
        try:
            stream.eof = True
            stream.wake.set()
            if worker is not None:
                if not worker.done():
                    worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
        finally:
            STATE["active_streams"] -= 1
            STATE["stream_started"] = None
            try:
                await ws.close()
            except Exception:  # noqa: BLE001
                pass
