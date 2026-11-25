"""Explicit, opt-in live smoke checks for CareLoop AI providers.

This script never runs in pytest and never touches the database. Use only
synthetic inputs. Provider calls may consume account quota/credits.
"""

import argparse
import asyncio
import mimetypes
from pathlib import Path

from app.services.rag_answer_provider import GroqRagAnswerProvider
from app.services.speech_to_text import SpeechToTextService
from app.services.text_to_speech import ElevenLabsTextToSpeechService


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run explicit live provider checks with synthetic input only.")
    parser.add_argument("--tts-output", type=Path, help="Generate the fixed synthetic Arabic TTS phrase to this MP3 path.")
    parser.add_argument("--stt-file", type=Path, help="Transcribe a synthetic Arabic audio file with the existing Whisper service.")
    parser.add_argument("--llm", action="store_true", help="Call the existing GPT-OSS model with a fixed non-medical prompt.")
    args = parser.parse_args()
    if not any((args.tts_output, args.stt_file, args.llm)):
        parser.error("choose at least one of --tts-output, --stt-file, or --llm")

    if args.stt_file:
        data = args.stt_file.read_bytes()
        content_type = mimetypes.guess_type(args.stt_file.name)[0] or "audio/mpeg"
        transcript = await SpeechToTextService().transcribe_audio(
            filename=args.stt_file.name,
            content_type=content_type,
            data=data,
        )
        print(f"STT_LIVE=VERIFIED characters={len(transcript)}")

    if args.llm:
        answer = await GroqRagAnswerProvider().generate_text(
            'Respond naturally in Egyptian Arabic: "أهلًا يا محمد، احكيلي إيه اللي حصل معاك عند الدكتور."'
        )
        print(f"GPT_OSS_LIVE=VERIFIED characters={len(answer)}")

    if args.tts_output:
        result = await ElevenLabsTextToSpeechService().synthesize_speech(
            "إزيك يا محمد، عامل إيه النهارده؟",
            cacheable=False,
        )
        args.tts_output.parent.mkdir(parents=True, exist_ok=True)
        args.tts_output.write_bytes(result.audio)
        print(f"ELEVENLABS_TTS_LIVE=VERIFIED bytes={len(result.audio)} format={result.output_format}")


if __name__ == "__main__":
    asyncio.run(main())
