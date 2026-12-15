#!/usr/bin/env python3
"""Turn a Telegram voice message into text on this PC. Added 2026-12-14. Audio never leaves the PC.

  python scripts/voice.py <audio file>

Needs two downloads that the user approves first: `pip install faster-whisper`, then the speech model
(`python scripts/voice.py --get-model`, about 145 MB from huggingface.co/Systran/faster-whisper-base.en).
Until then ready() is False and the bot says so. A normal run never downloads anything.
"""
import sys

MODEL = "base.en"
MAX_SECONDS = 300
_model = None


def _load(download=False):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(MODEL, device="cpu", compute_type="int8", local_files_only=not download)
    return _model


def ready():
    try:
        _load()
        return True
    except Exception:  # package or model is not installed
        return False


def transcribe(path):
    segments, _ = _load().transcribe(str(path), vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


if __name__ == "__main__":
    if sys.argv[1:] == ["--get-model"]:
        _load(download=True)
        print("Speech model ready.")
    elif len(sys.argv) == 2:
        print(transcribe(sys.argv[1]) if ready() else "Not installed yet. See the top of this file.")
    else:
        print(__doc__)
        sys.exit(1)
