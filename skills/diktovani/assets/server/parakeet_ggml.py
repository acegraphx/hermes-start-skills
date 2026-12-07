"""ctypes binding to whisper.cpp's Parakeet C API (parakeet.dll / libparakeet.so / libparakeet.dylib), CPU only.

Loads one ggml Parakeet TDT model (a Q4_K file as produced by `parakeet-quantize`, the same format `parakeet-cli`
reads) and decodes 16 kHz mono float32 windows into onnx-asr-style results: `tokens` (a leading space marks a word
start), `timestamps` (token start in seconds, 0.08 s encoder frames) and `text`. Not thread safe: the server calls it
from one thread.

Struct layouts mirror include/parakeet.h of whisper.cpp release b5907 (commit 5eaee0c); `check_layout()` verifies the
defaults the library itself returns, so a different build fails loudly at load time instead of corrupting memory.
"""
from __future__ import annotations

import ctypes
import os
import re
import sys
import threading
from ctypes import CFUNCTYPE, POINTER, Structure, c_bool, c_char_p, c_float, c_int, c_int32, c_int64, c_void_p
from typing import Any, Callable, Optional

import numpy as np

SPM_SPACE = "\u2581"
_CONTROL = re.compile(r"^<[^<>]+>$")  # <unk>, <s>, ... (dropped like sentencepiece_piece_to_text does)


class ContextParams(Structure):
    _fields_ = [("use_gpu", c_bool), ("gpu_device", c_int)]


class FullParams(Structure):
    # Header order (parakeet.h). The library's default initializer lists token callbacks first in its comments but
    # initializes positionally; every callback is NULL by default, so only the scalar fields matter here.
    _fields_ = [("strategy", c_int), ("n_threads", c_int), ("offset_ms", c_int), ("duration_ms", c_int),
                ("no_context", c_bool), ("audio_ctx", c_int),
                ("new_segment_callback", c_void_p), ("new_segment_callback_user_data", c_void_p),
                ("new_token_callback", c_void_p), ("new_token_callback_user_data", c_void_p),
                ("progress_callback", c_void_p), ("progress_callback_user_data", c_void_p),
                ("encoder_begin_callback", c_void_p), ("encoder_begin_callback_user_data", c_void_p),
                ("abort_callback", c_void_p), ("abort_callback_user_data", c_void_p)]


class TokenData(Structure):
    _fields_ = [("id", c_int32), ("duration_idx", c_int), ("duration_value", c_int), ("frame_index", c_int),
                ("p", c_float), ("plog", c_float), ("t0", c_int64), ("t1", c_int64), ("is_word_start", c_bool)]


LOG_CALLBACK = CFUNCTYPE(None, c_int, c_char_p, c_void_p)  # ggml_log_callback(level, text, user_data)
GGML_LOG_LEVEL_WARN, GGML_LOG_LEVEL_ERROR = 3, 4


class Result:
    def __init__(self, tokens: list[str], timestamps: list[float]):
        self.tokens = tokens
        self.timestamps = timestamps
        self.text = "".join(tokens).strip()


def _lib_names() -> tuple[str, str, str]:
    if sys.platform == "win32":
        return "parakeet.dll", "ggml.dll", "ggml-base.dll"
    if sys.platform == "darwin":  # not tested yet (no macOS build in this package)
        return "libparakeet.dylib", "libggml.dylib", "libggml-base.dylib"
    return "libparakeet.so", "libggml.so", "libggml-base.so"


class GgmlParakeet:
    """One loaded model. `recognize(audio)` mirrors onnx-asr's `.with_timestamps().recognize()` result shape."""

    def __init__(self, runtime_dir: str, model_path: str, n_threads: int = 4,
                 log: Optional[Callable[[int, str], None]] = None):
        self.runtime_dir = os.path.abspath(runtime_dir)
        self.model_path = os.path.abspath(model_path)
        self.n_threads = max(1, int(n_threads))
        self._lock = threading.Lock()
        self._dll_dir = None
        if sys.platform == "win32":
            self._dll_dir = os.add_dll_directory(self.runtime_dir)  # ggml*.dll next to parakeet.dll
        lib_name, ggml_name, base_name = _lib_names()
        self.lib = ctypes.CDLL(os.path.join(self.runtime_dir, lib_name))
        self.ggml = ctypes.CDLL(os.path.join(self.runtime_dir, ggml_name))
        self.ggml_base = ctypes.CDLL(os.path.join(self.runtime_dir, base_name))
        self._log_user = log
        self._log_cb = LOG_CALLBACK(self._on_log)  # keep a reference for the library's lifetime
        self._bind()
        self.ggml_base.ggml_log_set(self._log_cb, None)
        self.lib.parakeet_log_set(self._log_cb, None)
        if hasattr(self.ggml, "ggml_backend_load_all_from_path"):
            # parakeet-cli calls ggml_backend_load_all() (exe dir + cwd); a Python host must name the directory.
            self.ggml.ggml_backend_load_all_from_path(self.runtime_dir.encode("utf-8"))
        self.check_layout()
        cparams = self.lib.parakeet_context_default_params()
        cparams.use_gpu = False
        self.ctx = self.lib.parakeet_init_from_file_with_params(self.model_path.encode("utf-8"), cparams)
        if not self.ctx:
            raise RuntimeError("parakeet_init_from_file_with_params failed (see server log)")
        self.blank = int(self.lib.parakeet_token_blank(self.ctx))

    # ── library plumbing ──
    def _on_log(self, level: int, text: Optional[bytes], _user: Any) -> None:
        if self._log_user is None or not text or level < GGML_LOG_LEVEL_WARN:
            return
        try:
            self._log_user(level, text.decode("utf-8", "replace").rstrip())
        except Exception:  # noqa: BLE001 - never raise into C
            pass

    def _bind(self) -> None:
        lib = self.lib
        lib.parakeet_context_default_params.restype = ContextParams
        lib.parakeet_context_default_params.argtypes = []
        lib.parakeet_init_from_file_with_params.restype = c_void_p
        lib.parakeet_init_from_file_with_params.argtypes = [c_char_p, ContextParams]
        lib.parakeet_free.restype = None
        lib.parakeet_free.argtypes = [c_void_p]
        lib.parakeet_full_default_params.restype = FullParams
        lib.parakeet_full_default_params.argtypes = [c_int]
        lib.parakeet_full.restype = c_int
        lib.parakeet_full.argtypes = [c_void_p, FullParams, POINTER(c_float), c_int]
        lib.parakeet_full_n_segments.restype = c_int
        lib.parakeet_full_n_segments.argtypes = [c_void_p]
        lib.parakeet_full_n_tokens.restype = c_int
        lib.parakeet_full_n_tokens.argtypes = [c_void_p, c_int]
        lib.parakeet_full_get_token_data.restype = TokenData
        lib.parakeet_full_get_token_data.argtypes = [c_void_p, c_int, c_int]
        lib.parakeet_token_to_str.restype = c_char_p
        lib.parakeet_token_to_str.argtypes = [c_void_p, c_int32]
        lib.parakeet_token_blank.restype = c_int32
        lib.parakeet_token_blank.argtypes = [c_void_p]
        lib.parakeet_log_set.restype = None
        lib.parakeet_log_set.argtypes = [LOG_CALLBACK, c_void_p]
        self.ggml_base.ggml_log_set.restype = None
        self.ggml_base.ggml_log_set.argtypes = [LOG_CALLBACK, c_void_p]
        if hasattr(self.ggml, "ggml_backend_load_all_from_path"):
            self.ggml.ggml_backend_load_all_from_path.restype = None
            self.ggml.ggml_backend_load_all_from_path.argtypes = [c_char_p]

    def check_layout(self) -> None:
        """The library's own defaults must read back as parakeet.h documents them (strategy greedy, threads
        min(4, cores), offsets 0, no_context true, every callback NULL)."""
        p = self.lib.parakeet_full_default_params(0)
        callbacks = [getattr(p, f) for f, _ in FullParams._fields_[6:]]
        cores = os.cpu_count() or 4
        if (p.strategy != 0 or p.n_threads != min(4, cores) or p.offset_ms != 0 or p.duration_ms != 0
                or p.no_context is not True or p.audio_ctx != 0 or any(callbacks)):
            raise RuntimeError("parakeet_full_params layout mismatch: this binding does not fit the loaded library")
        if ctypes.sizeof(FullParams) != 104 or ctypes.sizeof(TokenData) != 48:
            raise RuntimeError("unexpected struct sizes on this platform")

    # ── API ──
    def recognize(self, audio: np.ndarray, sample_rate: int = 16000) -> Result:
        if sample_rate != 16000:
            raise ValueError("16 kHz input required")
        samples = np.ascontiguousarray(audio, dtype=np.float32)
        if samples.size == 0:
            return Result([], [])
        params = self.lib.parakeet_full_default_params(0)
        params.n_threads = self.n_threads
        params.no_context = True
        with self._lock:
            ret = self.lib.parakeet_full(self.ctx, params, samples.ctypes.data_as(POINTER(c_float)), int(samples.size))
            if ret != 0:
                raise RuntimeError(f"parakeet_full failed ({ret})")
            tokens: list[str] = []
            stamps: list[float] = []
            for i in range(self.lib.parakeet_full_n_segments(self.ctx)):
                for j in range(self.lib.parakeet_full_n_tokens(self.ctx, i)):
                    data = self.lib.parakeet_full_get_token_data(self.ctx, i, j)
                    if data.id == self.blank:
                        continue
                    raw = self.lib.parakeet_token_to_str(self.ctx, data.id)
                    piece = (raw or b"").decode("utf-8", "replace")
                    if not piece or _CONTROL.match(piece):
                        continue
                    tokens.append(piece.replace(SPM_SPACE, " "))
                    stamps.append(round(float(data.t0) * 0.01, 3))  # t0 = encoder frame x 8 mel hops of 10 ms
        return Result(tokens, stamps)

    def close(self) -> None:
        with self._lock:
            if getattr(self, "ctx", None):
                self.lib.parakeet_free(self.ctx)
                self.ctx = None
        if self._dll_dir is not None:
            try:
                self._dll_dir.close()
            except OSError:
                pass
            self._dll_dir = None
