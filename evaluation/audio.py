"""Local-only probing and decoding. No recognition or provider clients."""
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from evaluation.paths import backend_path
from evaluation.schemas import AudioInspection

MIME={".wav":"audio/wav",".mp3":"audio/mpeg",".m4a":"audio/mp4",".ogg":"audio/ogg",".opus":"audio/ogg"}
MAX_BYTES=20*1024*1024
MAX_SECONDS=300
ANALYSIS_SAMPLE_RATE=16000


class AudioInputError(ValueError):
    """Safe diagnostic code; no decoder stderr or file content is returned."""


def audio_tools():
    return {name:str(Path(path).resolve()) if (path:=shutil.which(name)) else None for name in ("ffmpeg","ffprobe")}


def _run(command):
    try:
        result=subprocess.run(command,capture_output=True,timeout=60,check=False,shell=False)
    except subprocess.TimeoutExpired:
        raise AudioInputError("AUDIO_DECODE_TIMEOUT") from None
    except OSError:
        raise AudioInputError("LOCAL_AUDIO_TOOL_UNAVAILABLE") from None
    if result.returncode: raise AudioInputError("AUDIO_DECODE_FAILED")
    return result.stdout


def inspect_audio(filename):
    """Probe original properties, decode bounded PCM, preserve original bytes.

    Analysis PCM is temporary memory, not a replacement recording or speech detector.
    """
    path=Path(filename).resolve()
    if not path.is_file(): raise AudioInputError("AUDIO_FILE_MISSING")
    suffix=path.suffix.lower()
    if suffix not in MIME: raise AudioInputError("UNSUPPORTED_AUDIO_FORMAT")
    size=path.stat().st_size
    if not size: raise AudioInputError("EMPTY_AUDIO_FILE")
    if size>MAX_BYTES: raise AudioInputError("AUDIO_FILE_TOO_LARGE")
    data=path.read_bytes();digest=sha256(data).hexdigest()
    backend_path()
    from app.services.audio_validation import validate_audio
    try: validate_audio(data,path.stem+".ogg" if suffix==".opus" else path.name,MIME[suffix])
    except ValueError: raise AudioInputError("AUDIO_SIGNATURE_INVALID") from None
    tools=audio_tools()
    if not all(tools.values()): raise AudioInputError("FFMPEG_AND_FFPROBE_REQUIRED")
    probe=_run([tools["ffprobe"],"-v","error","-protocol_whitelist","file,pipe","-show_streams","-show_format","-of","json",str(path)])
    try:
        payload=json.loads(probe);streams=payload["streams"]
        audio=[s for s in streams if s.get("codec_type")=="audio"]
        if len(audio)!=1 or any(s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic") for s in streams): raise AudioInputError("EXPECTED_ONE_AUDIO_STREAM")
        stream=audio[0];rate=int(stream["sample_rate"]);channels=int(stream["channels"])
        declared=stream.get("duration",payload.get("format",{}).get("duration"))
        if declared is not None and math.isfinite(float(declared)) and float(declared)>MAX_SECONDS+0.25: raise AudioInputError("AUDIO_DURATION_TOO_LONG")
    except (KeyError,TypeError,ValueError) as exc:
        if isinstance(exc,AudioInputError): raise
        raise AudioInputError("AUDIO_METADATA_INVALID") from None
    # Bound decode size to 301 seconds; anything over 300 is rejected, not accepted
    # as a complete truncated recording. All accepted input is fully decoded.
    pcm=_run([tools["ffmpeg"],"-nostdin","-v","error","-xerror","-err_detect","explode","-protocol_whitelist","file,pipe","-i",str(path),"-map","0:a:0","-vn","-t",str(MAX_SECONDS+1),"-ac","1","-ar",str(ANALYSIS_SAMPLE_RATE),"-f","s16le","pipe:1"])
    if not pcm or len(pcm)%2: raise AudioInputError("EMPTY_DECODED_AUDIO")
    samples=array("h");samples.frombytes(pcm)
    if sys.byteorder!="little": samples.byteswap()
    duration=len(samples)/ANALYSIS_SAMPLE_RATE
    if duration>MAX_SECONDS: raise AudioInputError("AUDIO_DURATION_TOO_LONG")
    peak=max(abs(sample) for sample in samples)/32768
    if not peak: raise AudioInputError("SILENT_AUDIO")
    rms=math.sqrt(sum(sample*sample for sample in samples)/len(samples))/32768
    if sha256(path.read_bytes()).hexdigest()!=digest: raise AudioInputError("AUDIO_CHANGED_DURING_VALIDATION")
    try: return AudioInspection(audio_sha256=digest,byte_size=size,codec=stream["codec_name"],sample_rate=rate,channels=channels,duration_seconds=duration,decoded_samples=len(samples),peak_normalized=peak,rms_normalized=rms)
    except ValueError: raise AudioInputError("AUDIO_METADATA_INVALID") from None
