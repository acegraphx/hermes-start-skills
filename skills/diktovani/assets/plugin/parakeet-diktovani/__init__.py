"""Hermes STT provider ``parakeet_diktovani`` (plugin ``parakeet-diktovani``, package ``diktovani``).

One ``stt.provider`` for all speech of the profile, on a local Parakeet model on this computer's CPU first:

* **Desktop live dictation** (``stt.streaming: true``): ``open_stream_session`` streams the microphone PCM to the local
  Parakeet server (``ws://127.0.0.1:<port>/asr``, WhisperLiveKit full-snapshot protocol), so words appear while the
  user speaks.
* **Files** (``transcribe``): Telegram voice notes, Desktop's file fallback and Desktop voice mode go to the same
  server's ``/v1/audio/transcriptions`` (resident model; a 15 s note takes about 1 s). Only when that local path
  fails (server down or busy, undecodable audio, or no words in a Telegram note) does the file go, unchanged, to the
  provider named by ``stt.parakeet_diktovani.file_provider``: the speech-to-text provider the profile used before
  (default ``local``, Hermes's own faster-whisper), run through Hermes's own dispatcher exactly as when it was
  ``stt.provider`` itself. ``file_route: provider`` sends Telegram files straight to that provider again.
  An empty local result for a Desktop recording is silence and is never sent anywhere else; the
  ``pre_transcription`` hook tells Desktop/voice-mode recordings (``source == "voice_mode"``) apart, as does
  Desktop's temp file name.

Audio goes only to loopback; proxies are never used and redirects never followed. No audio or text is logged.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import math
import mimetypes
import os
import queue
import re
import socket
import stat
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlencode, urlsplit, urlunsplit

from agent.transcription_provider import TranscriptionProvider, TranscriptionStreamSession

LOGGER = logging.getLogger(__name__)
PROVIDER_NAME = "parakeet_diktovani"
PLUGIN_VERSION = "1.0.0"
DESKTOP_MODEL = "parakeet-local"          # set by the pre_transcription hook for Desktop/voice-mode recordings
DESKTOP_PREFIX = "hermes-desktop-voice-"  # hermes_cli/web_routers/audio.py temp file of /api/audio/transcribe
DESKTOP_SOURCES = frozenset({"voice_mode"})
DEFAULT_BASE_URL = "http://127.0.0.1:8017"
DEFAULT_LANGUAGE = "cs"
DEFAULT_API_TOKEN = "local-dummy"
DEFAULT_FILE_PROVIDER = "local"  # Hermes default stt.provider
DEFAULT_HTTP_TIMEOUT = 600.0
DEFAULT_CONNECT_TIMEOUT = 10.0
DEFAULT_FINAL_TIMEOUT = 18.0
_MAX_HTTP_TIMEOUT = 600.0
_MAX_CONNECT_TIMEOUT = 30.0
_MAX_FINAL_TIMEOUT = 18.0  # return before Hermes StreamingSession's 20-second deadline
_OWNER_IDLE_TIMEOUT = 3.0  # Hermes polls at least every 0.25 s; a silent owner has cancelled
_MAX_AUDIO_FILE_BYTES = 100 * 1024 * 1024
_MAX_RESPONSE_BYTES = 1024 * 1024
_MAX_PCM_FRAME_BYTES = 256 * 1024
_AUDIO_QUEUE_CHUNKS = 256
_RECEIVE_TIMEOUT = 0.05
_LANGUAGE_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_NAME_RE = re.compile(r"^[a-z0-9_-]{1,64}$")


# ── settings ──────────────────────────────────────────────────────────────────────────────

def _read_stt_config() -> dict[str, Any]:
    """The active profile's ``stt`` section, read the way Hermes's own dispatcher reads it."""
    for module in ("speech.transcription.transcriber", "tools.transcription_tools"):
        try:
            loader = getattr(__import__(module, fromlist=["_load_stt_config"]), "_load_stt_config")
            value = loader()
            return value if isinstance(value, dict) else {}
        except Exception:
            continue
    return {}


def _seconds(value: Any, default: float, maximum: float) -> float:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("timeout settings must be numeric")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError("timeout settings must be finite and positive")
    return min(max(result, 0.1), maximum)


def _settings(stt_config: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    config = _read_stt_config() if stt_config is None else stt_config
    section = config.get(PROVIDER_NAME)
    if section is None:
        section = {}
    if not isinstance(section, dict):
        raise ValueError(f"stt.{PROVIDER_NAME} must be a mapping")
    base_url = section.get("base_url", DEFAULT_BASE_URL)
    language = section.get("language", config.get("language", DEFAULT_LANGUAGE))
    token = section.get("api_token", DEFAULT_API_TOKEN)
    file_provider = section.get("file_provider", DEFAULT_FILE_PROVIDER)
    file_route = section.get("file_route", "local_first")
    if not isinstance(base_url, str):
        raise ValueError("base_url must be a string")
    if language is not None and (not isinstance(language, str) or not _LANGUAGE_RE.fullmatch(language.strip())):
        raise ValueError("language must contain only letters, digits, '_' or '-'")
    if not isinstance(token, str) or not token.strip() or any(ord(c) < 32 or ord(c) == 127 for c in token):
        raise ValueError("api_token is empty or invalid")
    if not isinstance(file_provider, str) or not _NAME_RE.fullmatch(file_provider.strip().lower()):
        raise ValueError("file_provider must name a speech-to-text provider (for example local)")
    if file_provider.strip().lower() == PROVIDER_NAME:
        raise ValueError("file_provider must not name this provider")
    if file_route not in ("local_first", "provider"):
        raise ValueError("file_route must be 'local_first' or 'provider'")
    return {
        "base_url": base_url,
        "language": language.strip() if isinstance(language, str) else None,
        "api_token": token.strip(),
        "file_provider": file_provider.strip().lower(),
        "file_route": file_route,
        "timeout": _seconds(section.get("timeout"), DEFAULT_HTTP_TIMEOUT, _MAX_HTTP_TIMEOUT),
        "connect_timeout": _seconds(section.get("connect_timeout"), DEFAULT_CONNECT_TIMEOUT, _MAX_CONNECT_TIMEOUT),
        "final_timeout": _seconds(section.get("final_timeout"), DEFAULT_FINAL_TIMEOUT, _MAX_FINAL_TIMEOUT),
    }


def _result(text: str) -> dict[str, Any]:
    return {"success": True, "transcript": text, "provider": PROVIDER_NAME}


def _error(message: str) -> dict[str, Any]:
    return {"success": False, "transcript": "", "provider": PROVIDER_NAME, "error": message[:500]}


# ── loopback-only transport ───────────────────────────────────────────────────────────────

def _resolve_local_target(base_url: str) -> tuple[str, int, str, tuple[str, ...]]:
    """Plain ``http://<loopback>:<port>`` only; returns numeric loopback addresses to connect to directly."""
    if not isinstance(base_url, str) or len(base_url) > 2048:
        raise ValueError("local base_url is invalid")
    try:
        parsed = urlsplit(base_url)
        port = parsed.port or 80
    except ValueError as exc:
        raise ValueError("local base_url has an invalid port") from exc
    if (parsed.scheme.lower() != "http" or not parsed.hostname or parsed.username is not None or
            parsed.password is not None or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
        raise ValueError("local base_url must be a plain HTTP origin without credentials or extra path")
    host = parsed.hostname.lower()
    try:
        literal = str(ipaddress.ip_address(host))
    except ValueError:
        literal = None
    if literal is not None:
        if not ipaddress.ip_address(literal).is_loopback:
            raise ValueError("local base_url must target loopback")
        addresses: tuple[str, ...] = (literal,)
    elif host == "localhost":
        try:
            addresses = tuple(dict.fromkeys(info[4][0] for info in
                                            socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
        except OSError as exc:
            raise ValueError("localhost could not be resolved") from exc
        if not addresses or any(not ipaddress.ip_address(a).is_loopback for a in addresses):
            raise ValueError("localhost resolved outside loopback; refusing audio egress")
    else:
        raise ValueError("local base_url host must be loopback")
    authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return host, port, authority, addresses


def _connect_pinned(addresses: tuple[str, ...], port: int, timeout: float) -> socket.socket:
    last: Optional[OSError] = None
    deadline = time.monotonic() + timeout
    for address in addresses:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            return socket.create_connection((address, port), timeout=remaining)
        except OSError as exc:
            last = exc
    raise OSError("could not connect to the local dictation server") from last


def _multipart_field(boundary: str, name: str, value: str) -> bytes:
    return (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n").encode("utf-8")


def _transcribe_local_file(file_path: str, settings: dict[str, Any], language: Optional[str]) -> dict[str, Any]:
    """One multipart POST of the recording to the local server's /v1/audio/transcriptions (Parakeet)."""
    try:
        host, port, authority, addresses = _resolve_local_target(settings["base_url"])
        path = Path(file_path)
        boundary = "----HermesDiktovani" + uuid.uuid4().hex
        with path.open("rb") as audio_file:
            info = os.fstat(audio_file.fileno())
            if not stat.S_ISREG(info.st_mode):
                return _error("audio input is not a regular file")
            if info.st_size > _MAX_AUDIO_FILE_BYTES:
                return _error("audio input exceeds the local transcription size limit")
            safe_name = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in path.name)[:200]
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            prefix = bytearray()
            prefix += _multipart_field(boundary, "model", "parakeet-tdt-0.6b-v3")
            if language:
                prefix += _multipart_field(boundary, "language", language)
            prefix += _multipart_field(boundary, "response_format", "json")
            prefix += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\""
                       f"{safe_name or 'audio.bin'}\"\r\nContent-Type: {content_type}\r\n\r\n").encode("ascii")
            suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
            deadline = time.monotonic() + settings["timeout"]
            sock = _connect_pinned(addresses, port, settings["connect_timeout"])
            connection = http.client.HTTPConnection(host, port, timeout=settings["timeout"])
            connection.sock = sock
            try:
                connection.putrequest("POST", "/v1/audio/transcriptions", skip_host=True, skip_accept_encoding=True)
                connection.putheader("Host", authority)
                connection.putheader("Authorization", f"Bearer {settings['api_token']}")
                connection.putheader("Accept", "application/json")
                connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
                connection.putheader("Content-Length", str(len(prefix) + info.st_size + len(suffix)))
                connection.endheaders()
                connection.send(bytes(prefix))
                remaining = info.st_size
                while remaining:
                    chunk = audio_file.read(min(64 * 1024, remaining))
                    if not chunk:
                        raise OSError("audio input changed while being uploaded")
                    connection.send(chunk)
                    remaining -= len(chunk)
                connection.send(suffix)
                sock.settimeout(max(0.1, deadline - time.monotonic()))
                response = connection.getresponse()
                body = response.read(_MAX_RESPONSE_BYTES + 1)
            finally:
                connection.close()
        if response.status < 200 or response.status >= 300:
            return _error(f"local dictation server returned HTTP {response.status}")
        if len(body) > _MAX_RESPONSE_BYTES:
            return _error("local dictation server response exceeded the size limit")
        decoded = json.loads(body)
        if not isinstance(decoded, dict) or not isinstance(decoded.get("text"), str):
            return _error("local dictation server response is missing string 'text'")
        return _result(decoded["text"].strip())
    except Exception as exc:  # noqa: BLE001 - never raise into Hermes
        LOGGER.debug("Local dictation file transcription failed (%s)", type(exc).__name__)
        return _error(f"local transcription failed ({type(exc).__name__})")


# ── delegation to the profile's previous speech-to-text provider ──────────────────────────────

def _delegate_to_fallback(file_path: str, name: str, stt_config: dict[str, Any], *,
                          prompt: Optional[str] = None) -> dict[str, Any]:
    """Run provider ``name`` the way Hermes runs it when it is ``stt.provider`` itself: a built-in (``local``,
    ``openai``, ``groq``, ...) after Hermes's own availability check, a ``stt.providers.<name>`` command provider, or
    another plugin provider, all through Hermes's dispatcher (``speech.transcription.transcriber``) with the
    provider's own model and language settings. ``none`` means no fallback."""
    key = name.strip().lower()
    if key == "nous":  # the managed selection is the OpenAI backend, as in transcriber._get_provider
        key = "openai"
    if key in ("", "none"):
        return _error("local transcription failed and no fallback provider is configured")
    if key == PROVIDER_NAME:
        return _error("file_provider must not name this provider")
    try:
        from speech.transcription import transcriber as tt
        from speech.transcription.settings import BUILTIN_STT_PROVIDERS
        if key in BUILTIN_STT_PROVIDERS:
            resolved = tt._resolve_explicit_provider(key)  # local -> local / local_command / none; cloud key checks
            if resolved == "none":
                return _error(f"fallback provider '{key}' is not available on this computer")
            key = resolved
        result = tt._route_stt_provider(file_path, key, stt_config, None, None, prompt)
    except Exception as exc:  # noqa: BLE001 - never raise into Hermes (also: internals renamed in a newer Hermes)
        LOGGER.warning("Fallback STT provider %s failed (%s)", key, type(exc).__name__)
        return _error(f"fallback provider '{key}' failed ({type(exc).__name__})")
    if not isinstance(result, dict):
        return _error(f"fallback provider '{key}' returned no result")
    result.setdefault("provider", key)
    return result


def is_desktop_recording(file_path: str, model: Optional[str]) -> bool:
    return model == DESKTOP_MODEL or Path(str(file_path)).name.startswith(DESKTOP_PREFIX)


def pre_transcription(file_path: str = "", provider: str = "", model: Optional[str] = None,
                      language: Optional[str] = None, prompt: Optional[str] = None,
                      source: Optional[str] = None, **_: Any) -> Optional[dict[str, Any]]:
    """Mark Desktop/voice-mode recordings for this provider (the provider cannot see ``source`` otherwise)."""
    if str(provider or "").strip().lower() == PROVIDER_NAME and source in DESKTOP_SOURCES:
        return {"model": DESKTOP_MODEL}
    return None


# ── live stream session (WhisperLiveKit /asr full snapshots) ───────────────────────────────

class DiktovaniStreamSession(TranscriptionStreamSession):
    """One bounded PCM16k utterance over the local server's ``/asr`` socket (adapted from ace-whisper-live 0.1.2,
    without its POSIX-only recovery/dictation logs)."""

    def __init__(self, settings: dict[str, Any], language: Optional[str]):
        self._settings = dict(settings)
        self._language = language
        self._audio: queue.Queue[Optional[bytes]] = queue.Queue(maxsize=_AUDIO_QUEUE_CHUNKS)
        self._lock = threading.Lock()
        self._lines: list[str] = []
        self._buffer = ""
        self._partial = ""
        self._result: Optional[dict[str, Any]] = None
        self._done = threading.Event()
        self._abort = threading.Event()
        self._finalize_requested = False
        self._eof_sent = False
        self._last_owner_activity = time.monotonic()
        self._socket: Optional[socket.socket] = None
        self._ws: Any = None
        self._thread = threading.Thread(target=self._run, name="parakeet-diktovani-stream", daemon=True)
        self._thread.start()

    def push_audio(self, chunk: bytes) -> None:
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            self._fail("audio frame must be bytes")
            return
        data = bytes(chunk)
        if not data:
            return
        if len(data) > _MAX_PCM_FRAME_BYTES or len(data) % 2:
            self._fail("audio frame is too large or not aligned to 16-bit PCM samples")
            return
        with self._lock:
            self._last_owner_activity = time.monotonic()
            if self._result is not None or self._finalize_requested:
                return
            try:
                self._audio.put_nowait(data)
                overflow = False
            except queue.Full:
                overflow = True
        if overflow:
            self._fail("local dictation audio queue is full")

    def partial_transcript(self) -> str:
        with self._lock:
            self._last_owner_activity = time.monotonic()
            return self._partial

    def finalize(self) -> dict[str, Any]:
        with self._lock:
            if self._result is not None:
                return dict(self._result)
            enqueue_failed = False
            if not self._finalize_requested:
                self._finalize_requested = True
                try:
                    self._audio.put_nowait(None)
                except queue.Full:
                    enqueue_failed = True
        if enqueue_failed:
            self._fail("local dictation audio queue is full at end of speech")
            return self._current_result()
        if not self._done.wait(self._settings["final_timeout"]):
            self._abort.set()
            self._finish(_error("local dictation finalization timed out"))
            self._close_socket(graceful=True)
        return self._current_result()

    def _current_result(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._result or _error("local dictation stream did not finish"))

    def _finish(self, result: dict[str, Any]) -> None:
        with self._lock:
            if self._result is None:
                self._result = result
                self._done.set()

    def _close_socket(self, *, graceful: bool = False) -> None:
        with self._lock:
            sock, ws = self._socket, self._ws
        if graceful and ws is not None:
            try:
                ws.close()
            except Exception:  # noqa: BLE001
                pass
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _fail(self, message: str) -> None:
        self._abort.set()
        self._finish(_error(message))
        self._close_socket()

    def _snapshot_text(self) -> str:
        with self._lock:
            committed = " ".join(self._lines).strip()
            pending = self._buffer.strip()
        if not pending:
            return committed
        if not committed:
            return pending
        return f"{committed} {pending}"

    def _read_update(self, message: Any) -> tuple[bool, Optional[str]]:
        if not isinstance(message, str):
            return False, "local dictation server sent a non-text control message"
        try:
            event = json.loads(message)
        except json.JSONDecodeError:
            return False, "local dictation server sent invalid JSON"
        if not isinstance(event, dict):
            return False, "local dictation server sent an invalid message"
        kind = event.get("type")
        if kind == "config":
            return False, None
        if event.get("error") or event.get("status") == "error" or kind == "error":
            detail = str(event.get("error") or event.get("message") or "unspecified")
            return False, "local dictation server error: " + detail.replace(self._settings["api_token"], "[redacted]")[:300]
        if "lines" in event:
            raw_lines = event.get("lines")
            if not isinstance(raw_lines, list):
                return False, "local dictation snapshot has invalid lines"
            lines: list[str] = []
            for line in raw_lines:
                if not isinstance(line, dict):
                    return False, "local dictation snapshot contains an invalid line"
                if line.get("speaker") == -2:
                    continue
                text = line.get("text")
                if text is None:
                    continue
                if not isinstance(text, str):
                    return False, "local dictation line text is not a string"
                if text.strip():
                    lines.append(text.strip())
            with self._lock:
                self._lines = lines
        if "buffer_transcription" in event:
            buffer_text = event.get("buffer_transcription") or ""
            if not isinstance(buffer_text, str):
                return False, "local dictation buffer text is not a string"
            with self._lock:
                self._buffer = buffer_text.strip()
        snapshot = self._snapshot_text()
        with self._lock:
            self._partial = snapshot
        if kind == "ready_to_stop":
            if not self._eof_sent:
                return False, "local dictation server stopped before end-of-audio was sent"
            self._finish(_result(snapshot))
            return True, None
        return False, None

    def _run(self) -> None:
        ws = None
        try:
            host, port, authority, addresses = _resolve_local_target(self._settings["base_url"])
            query = {"mode": "full"}
            if self._language:
                query["language"] = self._language
            ws_url = urlunsplit(("ws", authority, "/asr", urlencode(query), ""))
            sock = _connect_pinned(addresses, port, self._settings["connect_timeout"])
            sock.settimeout(None)  # the websocket's own recv timeouts govern from here (no 10 s idle drop)
            with self._lock:
                self._socket = sock
            if self._abort.is_set():
                return
            from websockets.sync.client import connect
            ws = connect(ws_url, sock=sock, open_timeout=self._settings["connect_timeout"], close_timeout=0.25,
                         ping_interval=20, ping_timeout=20, max_size=_MAX_RESPONSE_BYTES, max_queue=16, proxy=None,
                         additional_headers={"Authorization": f"Bearer {self._settings['api_token']}"})
            with self._lock:
                self._ws = ws
            config = json.loads(ws.recv(timeout=self._settings["connect_timeout"]))
            if (not isinstance(config, dict) or config.get("type") != "config" or
                    config.get("useAudioWorklet") is not True or config.get("mode") not in (None, "full")):
                self._fail("local dictation server is not configured for PCM16k input")
                return
            while not self._abort.is_set():
                with self._lock:
                    abandoned = (not self._finalize_requested and
                                 time.monotonic() - self._last_owner_activity > _OWNER_IDLE_TIMEOUT)
                if abandoned:
                    self._fail("dictation owner stopped feeding/polling the stream")
                    return
                for _ in range(32):
                    try:
                        chunk = self._audio.get_nowait()
                    except queue.Empty:
                        break
                    if chunk is None:
                        ws.send(b"")
                        with self._lock:
                            self._eof_sent = True
                        break
                    ws.send(chunk)
                try:
                    message = ws.recv(timeout=_RECEIVE_TIMEOUT)
                except TimeoutError:
                    continue
                finished, reason = self._read_update(message)
                if reason:
                    self._fail(reason)
                    return
                if finished:
                    return
        except TimeoutError:
            self._fail("timed out connecting to the local dictation server")
        except Exception as exc:  # noqa: BLE001
            if not self._abort.is_set():
                stage = "before ready_to_stop" if self._eof_sent else "before end-of-audio"
                self._fail(f"local dictation server disconnected {stage} ({type(exc).__name__})")
        finally:
            if ws is not None:
                try:
                    ws.close()
                except Exception:  # noqa: BLE001
                    pass
            self._close_socket()
            with self._lock:
                self._socket = None
                self._ws = None
            if self._result is None:
                self._finish(_error("local dictation stream ended without ready_to_stop"))


# ── provider ──────────────────────────────────────────────────────────────────────────────

class ParakeetDiktovaniProvider(TranscriptionProvider):
    @property
    def name(self) -> str:
        return PROVIDER_NAME

    @property
    def streaming_capable(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True  # no network probe during discovery; failures surface per request

    def list_models(self) -> list[dict[str, Any]]:
        return [{"id": "parakeet-tdt-0.6b-v3", "display": "Parakeet (místní)"}]

    def default_model(self) -> Optional[str]:
        return None

    def transcribe(self, file_path: str, *, model: Optional[str] = None, language: Optional[str] = None,
                   **extra: Any) -> dict[str, Any]:
        try:
            stt_config = _read_stt_config()
            settings = _settings(stt_config)
            desktop = is_desktop_recording(file_path, model)
            prompt = extra.get("prompt") if isinstance(extra.get("prompt"), str) else None
            if settings["file_route"] == "local_first" or desktop:
                chosen = language if isinstance(language, str) and _LANGUAGE_RE.fullmatch(language) else \
                    settings["language"]
                result = _transcribe_local_file(file_path, settings, chosen)
                if result.get("success") and (result.get("transcript") or desktop):
                    return result  # an empty Desktop recording is silence: never worth a cloud request
                reason = "no words" if result.get("success") else str(result.get("error", ""))[:120]
                LOGGER.warning("Local Parakeet file transcription failed (%s); using %s", reason,
                               settings["file_provider"])
            # Fallback (or file_route: provider): the profile's previous provider with its own settings. A model
            # passed to this provider (the Desktop marker) is not meant for it.
            return _delegate_to_fallback(file_path, settings["file_provider"], stt_config, prompt=prompt)
        except Exception as exc:  # noqa: BLE001 - must not raise
            LOGGER.warning("parakeet_diktovani transcribe failed (%s)", type(exc).__name__)
            return _error(f"transcription failed ({type(exc).__name__})")

    def open_stream_session(self, *, language: Optional[str] = None,
                            prompt: Optional[str] = None) -> TranscriptionStreamSession:
        settings = _settings()
        chosen = language.strip() if isinstance(language, str) and language.strip() else settings["language"]
        if chosen and not _LANGUAGE_RE.fullmatch(chosen):
            raise ValueError("language must contain only letters, digits, '_' or '-'")
        return DiktovaniStreamSession(settings, chosen)


def register(ctx: Any) -> None:
    ctx.register_transcription_provider(ParakeetDiktovaniProvider())
    ctx.register_hook("pre_transcription", pre_transcription)
