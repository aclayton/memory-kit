#!/usr/bin/env python3
"""
Audio transcription via local faster-whisper.

Usage:
    python3 transcribe.py <audio_file> <output_text_file>

The first run downloads the Whisper model (~150 MB for 'base'); subsequent runs
are faster.  Falls back to a placeholder file if transcription fails so the
processor still has something to act on.
"""

import sys
from pathlib import Path


def transcribe(audio_path: str, output_path: str) -> bool:
    """Transcribe *audio_path* and write the text to *output_path*.

    Returns True on success, False when transcription failed (placeholder
    written regardless).
    """
    audio = Path(audio_path)
    out = Path(output_path)

    print(f"Transcribing: {audio}")
    print(f"Output:      {out}")

    try:
        from faster_whisper import WhisperModel

        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(str(audio), language="en")

        parts: list[str] = []
        for segment in segments:
            parts.append(segment.text)
        transcript = " ".join(parts).strip()

        out.write_text(
            f"Meeting Recording Transcription\n\n{transcript}\n",
            encoding="utf-8",
        )
        print(f"Transcription complete: {len(transcript)} chars")
        return True

    except Exception as exc:
        print(f"ERROR: Transcription failed: {exc}")
        out.write_text(
            f"Meeting Recording Transcription\n\n"
            f"[TRANSCRIPTION FAILED: {exc}]\n\n"
            f"Audio file: {audio_path}\n",
            encoding="utf-8",
        )
        return False


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: python3 transcribe.py <audio_file> <output_text_file>")
        return 1

    audio_path = sys.argv[1]
    output_path = sys.argv[2]

    if not Path(audio_path).exists():
        print(f"ERROR: Audio file not found: {audio_path}")
        return 1

    success = transcribe(audio_path, output_path)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
