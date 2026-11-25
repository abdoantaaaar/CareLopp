"""CareLoop AI: independent Groq Whisper Large V3 Turbo evaluation.

Usage (Windows):
    python test_groq_whisper_turbo.py
    python test_groq_whisper_turbo.py --audio path/to/recording.mp3

Optional: put the exact reference transcription in reference.txt
beside this script to calculate normalized WER and CER.
Uses a hosted API only; does NOT download Whisper model weights.
Use only synthetic, non-sensitive testing audio.
"""

import argparse
import json
import os
import re
import time
from getpass import getpass
from pathlib import Path

from groq import Groq
from jiwer import cer, wer

MODEL = "whisper-large-v3-turbo"
ROOT = Path(__file__).resolve().parent
DEFAULT_AUDIO = ROOT / "medical_conversation.mp3"
REFERENCE_FILE = ROOT / "reference.txt"


def normalize_arabic(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", text)  # diacritics + tatweel
    text = re.sub(r"[إأآٱ]", "ا", text)
    text = text.replace("ى", "ي")
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def main():
    parser = argparse.ArgumentParser(description="Test Groq Whisper Turbo STT")
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO)
    args = parser.parse_args()
    audio_path = args.audio.expanduser().resolve()

    if not audio_path.is_file():
        parser.error(f"Audio file not found: {audio_path}")

    file_size_mb = audio_path.stat().st_size / (1024 * 1024)
    if file_size_mb > 25:
        parser.error("File exceeds Groq Free Tier's 25 MB upload limit")

    key = os.getenv("GROQ_API_KEY") or getpass("Groq API Key (hidden): ").strip()
    if not key:
        parser.error("Missing Groq API Key")

    print(f"\nModel      : {MODEL}")
    print(f"Audio      : {audio_path.name}")
    print(f"File size  : {file_size_mb:.2f} MB")
    print("Language   : Arabic (ar)")
    print("Sending audio to Groq...\n")

    client = Groq(api_key=key, timeout=180)
    started = time.perf_counter()
    try:
        with audio_path.open("rb") as audio_file:
            result = client.audio.transcriptions.create(
                file=audio_file,
                model=MODEL,
                language="ar",
                temperature=0.0,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
    except Exception as error:
        print(f"API request failed: {error}")
        raise SystemExit(1) from error
    elapsed = time.perf_counter() - started

    text = result.text.strip()
    payload = result.to_dict() if hasattr(result, "to_dict") else result.model_dump()
    (ROOT / "groq_turbo_transcript.txt").write_text(text, encoding="utf-8")
    (ROOT / "groq_turbo_verbose.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("===== TRANSCRIPT =====\n")
    print(text or "[Empty transcription]")
    print("\n===== PERFORMANCE =====")
    print(f"Total request time (upload + processing + response): {elapsed:.2f} s")
    duration = payload.get("duration")
    if duration is not None and elapsed > 0:
        print(f"Audio duration: {float(duration):.2f} s")
        print(f"Real-time speed: {float(duration) / elapsed:.2f}x")

    if REFERENCE_FILE.is_file():
        reference = normalize_arabic(REFERENCE_FILE.read_text(encoding="utf-8"))
        hypothesis = normalize_arabic(text)
        if reference:
            print("\n===== TEXT ACCURACY (normalized) =====")
            print(f"WER: {wer(reference, hypothesis) * 100:.2f}% (lower is better)")
            print(f"CER: {cer(reference, hypothesis) * 100:.2f}% (lower is better)")
        else:
            print("\nreference.txt is empty. Skipping WER/CER.")
    else:
        print("\nTo calculate WER/CER, add reference.txt with exact spoken text.")

    segments = payload.get("segments") or []
    print(f"\nTimestamped segments: {len(segments)}")
    print("Saved: groq_turbo_transcript.txt and groq_turbo_verbose.json")


if __name__ == "__main__":
    main()
