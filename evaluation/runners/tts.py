"""Preparation-only; human listening must remain separate from timing metrics."""
from evaluation.runners.contracts import ADAPTER_REQUIREMENTS
STAGE="tts"
REQUIREMENTS=ADAPTER_REQUIREMENTS[STAGE]
PRODUCTION_ENTRYPOINT="app.services.text_to_speech:ElevenLabsTextToSpeechService"
FUTURE_MEASUREMENTS=("generation_latency_ms","http_first_audio_byte_ms","audio_duration_seconds","api_success_rate")
DEVICE_PLAYBACK_MEASURED=False
