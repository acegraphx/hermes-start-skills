# NOTICE: původ a licence součástí balíku diktovani

Kód tohoto balíku (skripty, server, plugin, testovací klient) je pod licencí MIT, stejně jako ostatní skills.

## Model (stahuje se, soubor `ggml-parakeet-tdt-0.6b-v3-cs-a2-q4_k.bin`)

This model is a derivative of "parakeet-tdt-0.6b-v3" by NVIDIA Corporation,
https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3 (revision 541d1f99c6b0c3cd0b11a95167540bb8edefd82b),
used under the Creative Commons Attribution 4.0 International license (CC BY 4.0),
https://creativecommons.org/licenses/by/4.0/.

Changes: fine-tuned for Czech dictation with LoRA (rank 32 on the encoder and joint network, merged into the weights),
with Czech FLEURS training data replayed during fine-tuning; converted to ggml with `convert-parakeet-to-ggml.py`
(whisper.cpp release b5907) and quantized to Q4_K with `parakeet-quantize`. The derived model is distributed under
CC BY 4.0. No warranties are given; see the license for the disclaimer.

Česky: model je odvozený z modelu „parakeet-tdt-0.6b-v3“ společnosti NVIDIA (CC BY 4.0). Změny: doladění na českou
řeč (LoRA r=32, sloučeno do vah), převod do formátu ggml a kvantizace Q4_K. Šíří se pod CC BY 4.0, bez záruky.

## Stahuje se při instalaci přímo od autorů (balík je nešíří)

| Součást | Zdroj | Licence |
| --- | --- | --- |
| whisper.cpp b5907, `whisper-bin-x64.zip` (parakeet.dll, ggml) | github.com/ggml-org/whisper.cpp | MIT |
| uv 0.13.13 | github.com/astral-sh/uv | MIT nebo Apache-2.0 |
| CPython 3.12 (python-build-standalone přes uv) | github.com/astral-sh/python-build-standalone | PSF License (+ licence přibalených knihoven) |
| fastapi, starlette, pydantic, uvicorn, websockets, numpy, python-multipart, av (PyAV s FFmpeg), spylls a jejich závislosti; verze a kontrolní součty v `assets/server/requirements-windows.txt` | pypi.org | MIT, BSD, Apache-2.0; PyAV BSD s FFmpeg pod LGPL; spylls MPL-2.0 |
| Český slovník hunspell `cs_CZ` | github.com/LibreOffice/dictionaries (commit b3a1c0be) | GNU GPL (texty licence `README_cs.txt`, `README_en.txt` se stahují s ním) |

## Přibaleno

| Soubor | Původ | Licence |
| --- | --- | --- |
| `assets/test-audio/fleurs-cs-1677.wav`, `.txt` | FLEURS (Google), cs_cz, testovací věta 1677, převedeno na 16bit PCM | CC BY 4.0 |
