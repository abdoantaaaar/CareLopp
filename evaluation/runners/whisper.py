"""Future opt-in recording pilot. Never called by validation/tests/plan mode."""
from hashlib import sha256
import logging
from time import perf_counter
import time
from evaluation.paths import ROOT,BACKEND,within
from evaluation.safety import EvaluationBlocked
from evaluation.runners.common import planned_result
from evaluation.metrics.text import error_rates

MIME={".wav":"audio/wav",".mp3":"audio/mpeg",".m4a":"audio/mp4",".ogg":"audio/ogg",".opus":"audio/ogg"}


def preflight(cases,config,*,enabled,max_requests):
    if not enabled or "whisper" not in config["live_authorized_stages"]:
        raise EvaluationBlocked("LIVE_NOT_AUTHORIZED: separate approval, local stage allowlist and --enable-provider-calls are all required")
    if not 0<len(cases)<=max_requests<=config["max_requests"]: raise EvaluationBlocked("REQUEST_BUDGET_INVALID")
    if not 0<=config["max_retries"]<=1: raise EvaluationBlocked("RETRY_LIMIT_INVALID")
    from app.services.audio_validation import validate_audio
    for case in cases:
        if case.status!="ready" or not case.original_audio or not case.ground_truth.verified: raise EvaluationBlocked("RECORDINGS_AND_MANUALLY_VERIFIED_REFERENCES_REQUIRED")
        path=within(ROOT/case.original_audio,ROOT/"datasets/whisper/audio")
        if not path.is_file() or path.suffix.lower() not in MIME: raise EvaluationBlocked("RECORDING_FORMAT_OR_PATH_INVALID")
        digest=sha256(path.read_bytes()).hexdigest()
        if digest!=case.original_sha256 or digest!=case.ground_truth.audio_sha256: raise EvaluationBlocked("RECORDING_REFERENCE_HASH_MISMATCH")
        try:
            validate_audio(path.read_bytes(),path.stem+".ogg" if path.suffix.lower()==".opus" else path.name,MIME[path.suffix.lower()])
        except ValueError:
            raise EvaluationBlocked("RECORDING_SIGNATURE_INVALID") from None


def execute(cases,config,*,run_id,max_requests):
    # Preflight must finish for every case BEFORE credentials/client initialization.
    from app.core.config import Settings
    from app.services.speech_to_text import SpeechToTextService,SpeechProviderRateLimitError,SpeechProviderAuthError,SpeechProviderTimeoutError,SpeechProviderUnavailableError
    from app.services.audio_validation import validate_audio
    settings=Settings(_env_file=BACKEND/".env",database_url="sqlite:///:memory:",direct_database_url=None)
    if not settings.groq_api_key: raise EvaluationBlocked("GROQ_API_KEY_MISSING_FROM_BACKEND_ENV")
    service=SpeechToTextService(settings=settings)
    for case in cases:
        if (ROOT/case.original_audio).stat().st_size>settings.stt_max_upload_bytes:
            raise EvaluationBlocked("RECORDING_TOO_LARGE")
    result=[];attempts_total=0;stop=False
    # No raw SDK exceptions/requests or HTTP logs in evaluation output.
    previous=logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        for case in cases:
            row=planned_result("whisper",case,run_id)
            if stop or attempts_total>=max_requests:
                row.status="BLOCKED";row.error_category="STAGE_STOPPED_OR_BUDGET_EXHAUSTED";result.append(row);continue
            path=within(ROOT/case.original_audio,ROOT/"datasets/whisper/audio")
            content=path.read_bytes();filename=path.stem+".ogg" if path.suffix.lower()==".opus" else path.name
            validate_audio(content,filename,MIME[path.suffix.lower()])
            row.model=settings.groq_stt_model
            started=perf_counter()
            for attempt in range(config["max_retries"]+1):
                if attempts_total>=max_requests: break
                row.request_attempts+=1;attempts_total+=1
                try:
                    output=service.transcribe(filename=filename,content_type=MIME[path.suffix.lower()],data=content)
                    row.actual={"text":output.text,"language":output.language}
                    raw=error_rates(case.ground_truth.text,output.text)
                    normalized=error_rates(case.ground_truth.text,output.text,normalized=True)
                    row.metrics={"raw_wer":raw["wer"],"raw_cer":raw["cer"],"normalized_wer":normalized["wer"],"normalized_cer":normalized["cer"]}
                    row.status="SUCCEEDED";row.error_category=None;break
                except Exception as exc:
                    row.status="FAILED";row.error_category=type(exc).__name__
                    if isinstance(exc,(SpeechProviderRateLimitError,SpeechProviderAuthError)): stop=True;break
                    retryable=isinstance(exc,(SpeechProviderTimeoutError,SpeechProviderUnavailableError))
                    if not retryable or attempt>=config["max_retries"] or attempts_total>=max_requests: break
                    time.sleep(0.5)  # At most one bounded retry; never retry 429/auth.
            row.latency_ms=round((perf_counter()-started)*1000,3)
            result.append(row)
    finally:
        logging.disable(previous)
        if service._client is not None: service._client.close()
    return result
