"""CareLoop AI - synthetic doctor/patient two-voice ASR experiment.

Run on Windows:
  conda activate careloop-stt
  python -m pip install -U edge-tts imageio-ffmpeg groq jiwer
  python careloop_two_voices_test.py

No AI model is downloaded or run locally. TTS and STT use online services.
Uses fictional medical dialogue only. Groq key is entered securely at runtime.
"""

import asyncio
import json
import os
import re
import subprocess
import time
from getpass import getpass
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from groq import Groq
from jiwer import wer, cer

BASE = Path(__file__).resolve().parent
OUT = BASE / "two_voice_test"
PARTS = OUT / "audio_parts"
AUDIO = OUT / "doctor_patient_two_voices.mp3"
REFERENCE = OUT / "reference_exact.txt"
LABELS = OUT / "dialogue_with_speakers.txt"
TRANSCRIPT = OUT / "groq_two_voices_transcript.txt"
DETAILS = OUT / "groq_two_voices_details.json"
MODEL = "whisper-large-v3-turbo"

# Different Egyptian Arabic voices: doctor (male) and patient (female).
VOICES = {"doctor": "ar-EG-ShakirNeural", "patient": "ar-EG-SalmaNeural"}

# Synthetic demonstration only. The text is the exact reference for WER/CER.
DIALOGUE = [
    ("doctor", "أهلا وسهلا، إيه اللي تعبك النهارده؟"),
    ("patient", "بقالي حوالي أسبوعين بحس بدوخة وعطش كتير، وبصحى بالليل أدخل الحمام أكتر من المعتاد."),
    ("doctor", "الأعراض دي بدأت مرة واحدة ولا بالتدريج؟ وهل عندك سخونية أو كحة؟"),
    ("patient", "بدأت بالتدريج، ومفيش سخونية ولا كحة. أنا عندي السكر من خمس سنين."),
    ("doctor", "بتقيسي السكر في البيت؟ وبتاخدي علاج إيه بالضبط؟"),
    ("patient", "آه، والسكر ساعات بيطلع عالي. باخد ميتفورمين خمسمية ملي جرام مرتين في اليوم."),
    ("doctor", "هل غيرتي الجرعة من نفسك؟ وفيه أدوية تانية بتاخديها؟"),
    ("patient", "لا، مغيرتش الجرعة. باخد باراسيتامول أحيانا للصداع، وفيتامين دال بس مش فاكرة جرعته."),
    ("doctor", "آخر مرة عملتي تحليل السكر التراكمي كانت إمتى؟"),
    ("patient", "من حوالي تلات شهور، بس مش فاكرة النتيجة كانت كام."),
    ("doctor", "هنحتاج تحليل سكر صايم، وتحليل السكر التراكمي، وصورة دم كاملة."),
    ("patient", "طيب أغير جرعة الميتفورمين دلوقتي ولا أستنى؟"),
    ("doctor", "لا، مش هنغير أي دواء دلوقتي قبل ما نشوف نتائج التحاليل. وعايزك ترجعي بعد عشرة أيام ومعاكي النتايج."),
    ("patient", "حاضر يا دكتور، هعمل التحاليل وأرجع لحضرتك بالنتايج."),
]


def normalize_arabic(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", value)
    value = re.sub(r"[إأآٱ]", "ا", value).replace("ى", "ي")
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


async def create_clips():
    PARTS.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(3)

    async def one_clip(index: int, role: str, words: str):
        target = PARTS / f"turn_{index:02d}.mp3"
        if target.exists() and target.stat().st_size > 1000:
            return
        async with semaphore:
            # Online TTS: no locally downloaded TTS models.
            for attempt in range(1, 4):
                try:
                    await edge_tts.Communicate(
                        text=words,
                        voice=VOICES[role],
                        rate="-5%",
                    ).save(str(target))
                    if target.stat().st_size <= 1000:
                        raise RuntimeError("Audio clip was unexpectedly empty")
                    print(f"  Generated voice clip {index:02d}/{len(DIALOGUE)} ({role})", flush=True)
                    return
                except Exception:
                    target.unlink(missing_ok=True)
                    if attempt == 3:
                        raise
                    await asyncio.sleep(attempt)

    await asyncio.gather(
        *(one_clip(i, role, words) for i, (role, words) in enumerate(DIALOGUE, start=1))
    )


def make_audio():
    OUT.mkdir(exist_ok=True)
    REFERENCE.write_text(" ".join(words for _, words in DIALOGUE), encoding="utf-8")
    LABELS.write_text(
        "\n".join(
            f"{'DOCTOR' if role == 'doctor' else 'PATIENT'}: {words}"
            for role, words in DIALOGUE
        ),
        encoding="utf-8",
    )

    if AUDIO.exists() and AUDIO.stat().st_size > 1000:
        print(f"Audio already exists: {AUDIO}")
        return

    print("Creating a synthetic conversation with two different voices...")
    asyncio.run(create_clips())
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    # Generate short silent gaps to mark speaker changes naturally.
    silence = PARTS / "pause.mp3"
    subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", "0.35", "-c:a", "libmp3lame", "-b:a", "64k", str(silence),
        ],
        check=True,
    )

    concat_file = PARTS / "concat.txt"
    concat_lines = []
    for idx in range(1, len(DIALOGUE) + 1):
        concat_lines.append(f"file 'turn_{idx:02d}.mp3'")
        if idx < len(DIALOGUE):
            concat_lines.append("file 'pause.mp3'")
    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    print("Merging voices into one MP3...")
    subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-ar", "16000", "-ac", "1", "-c:a", "libmp3lame",
            "-b:a", "64k", str(AUDIO),
        ],
        check=True,
    )
    print(f"Saved synthetic audio: {AUDIO}")
    print(f"Saved script with speakers: {LABELS}")


def run_groq():
    if AUDIO.stat().st_size > 25 * 1024 * 1024:
        raise RuntimeError("Audio exceeds Groq free tier 25 MB file limit.")

    key = os.getenv("GROQ_API_KEY") or getpass("Groq API Key (hidden): ").strip()
    if not key:
        raise RuntimeError("Missing Groq API key")
    client = Groq(api_key=key, timeout=180)

    print(f"\nTranscribing {AUDIO.name} using {MODEL}...", flush=True)
    started = time.perf_counter()
    with AUDIO.open("rb") as infile:
        result = client.audio.transcriptions.create(
            file=infile,
            model=MODEL,
            language="ar",
            response_format="verbose_json",
            timestamp_granularities=["segment"],
            temperature=0.0,
        )
    seconds = time.perf_counter() - started
    text = result.text.strip()
    meta = result.to_dict() if hasattr(result, "to_dict") else result.model_dump()
    TRANSCRIPT.write_text(text, encoding="utf-8")
    DETAILS.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    reference = normalize_arabic(REFERENCE.read_text(encoding="utf-8"))
    hypothesis = normalize_arabic(text)
    print("\n========== TRANSCRIPT ==========")
    print(text or "[Empty transcript]")
    print("\n========== RESULTS ==========")
    print(f"Request time (upload + inference + response): {seconds:.2f} seconds")
    if meta.get("duration") and seconds:
        duration = float(meta["duration"])
        print(f"Audio duration: {duration:.2f} seconds")
        print(f"Real-time speed: {duration / seconds:.2f}x")
    print(f"WER (normalized): {wer(reference, hypothesis) * 100:.2f}%")
    print(f"CER (normalized): {cer(reference, hypothesis) * 100:.2f}%")
    print(f"Saved transcript: {TRANSCRIPT}")
    print(f"Saved detailed JSON: {DETAILS}")
    print("\nIMPORTANT: Whisper does NOT automatically identify doctor vs patient.")
    print("Manually check: speaker turns, metformin, 500 mg, no drug change, ten-day follow-up.")


def main():
    try:
        make_audio()
        print("\nListen to the MP3 to confirm that both voices are present.")
        run_groq()
    except Exception as exc:
        print(f"\nFAILED: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
