"""Explicit, developer-only OpenRouter check with a fixed synthetic conversation."""

import argparse
import asyncio
import json

from app.core.config import get_settings
from app.services.medical_summarization import MedicalSummarizationService, SummarizationError


SYNTHETIC_TRANSCRIPT = """المريض: بقالي 3 أيام عندي دوخة وصداع. لا توجد سخونية أو ألم في الصدر.
المريض: أخذت قرص باراسيتامول 500 مجم أمس من نفسي.
الطبيب: سنقيس ضغط الدم ونعمل صورة دم كاملة CBC. لا تبدأ علاجًا جديدًا من نفسك.
الطبيب: ارجع بعد 3 أيام ومعك نتيجة التحليل."""


async def run() -> int:
    settings = get_settings()
    if not settings.medical_summarization_enabled or not settings.openrouter_api_key:
        print("Set MEDICAL_SUMMARIZATION_ENABLED=true and OPENROUTER_API_KEY in backend/.env first.")
        return 2
    try:
        summary = await MedicalSummarizationService(settings=settings).summarize(SYNTHETIC_TRANSCRIPT)
    except SummarizationError as exc:
        print(f"OpenRouter smoke test failed: {type(exc).__name__}")
        return 1
    # ASCII escaping keeps the developer command usable in Windows consoles
    # whose active encoding cannot render Arabic.
    print(json.dumps(summary.model_dump(), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-synthetic", action="store_true", help="Confirm the fixed transcript may be sent to OpenRouter")
    args = parser.parse_args()
    if not args.confirm_synthetic:
        parser.error("Explicit --confirm-synthetic is required before any provider call")
    raise SystemExit(asyncio.run(run()))
