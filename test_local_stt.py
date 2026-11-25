"""
CareLoop AI
Local Speech-to-Text Test

Model:
Omar Whisper Large V3 Turbo Arabic INT8

Features:
- NVIDIA GPU support
- Automatic CPU fallback
- 128 Mel Features fix
- Transcription
- Performance measurement
"""

import argparse
import ctypes
import os
import time

from pathlib import Path

from faster_whisper import WhisperModel
from faster_whisper.feature_extractor import FeatureExtractor


# ==========================================
# 1. CONFIGURATION
# ==========================================

MODEL_ID = (
    "Omar10lfc/"
    "whisper-large-v3-turbo-arabic-ct2-int8"
)

DEFAULT_AUDIO = (
    Path(__file__).resolve().parent
    / "medical_conversation.mp3"
)


# ==========================================
# 2. CHECK CUDA LIBRARIES
# ==========================================

def check_windows_cuda_libraries():

    if os.name != "nt":
        return []

    required_libraries = [
        "cublas64_12.dll",
        "cudnn64_9.dll"
    ]

    missing_libraries = []

    for library in required_libraries:

        try:
            ctypes.WinDLL(library)

        except OSError:
            missing_libraries.append(library)

    return missing_libraries


# ==========================================
# 3. LOAD MODEL AND TRANSCRIBE
# ==========================================

def run_transcription(
    audio_path,
    device,
    beam_size
):

    if device == "cuda":
        compute_type = "int8_float32"

    else:
        compute_type = "int8"

    print("\n================================")
    print("CareLoop AI - Local Speech To Text")
    print("================================")

    print("\nModel:", MODEL_ID)
    print("Device:", device)
    print("Compute Type:", compute_type)

    # --------------------------------------
    # Load model
    # --------------------------------------

    print("\nLoading Omar Whisper Model...")

    load_start = time.perf_counter()

    model = WhisperModel(
        MODEL_ID,
        device=device,
        compute_type=compute_type,
        cpu_threads=6,
        num_workers=1
    )

    load_time = (
        time.perf_counter() - load_start
    )

    print("\nModel loaded successfully!")

    print(
        f"Model Loading Time: "
        f"{load_time:.2f} seconds"
    )

    # --------------------------------------
    # Fix 128 Mel Features
    # --------------------------------------

    print("\nChecking Audio Feature Extractor...")

    required_mels = int(
        model.model.n_mels
    )

    current_mels = int(
        model.feature_extractor.mel_filters.shape[0]
    )

    print(
        "Model requires:",
        required_mels,
        "Mel Features"
    )

    print(
        "Current extractor:",
        current_mels,
        "Mel Features"
    )

    if current_mels != required_mels:

        print("\nFixing Feature Extractor...")

        model.feature_extractor = FeatureExtractor(
            feature_size=required_mels
        )

    print(
        "Final Mel Features:",
        model.feature_extractor.mel_filters.shape[0]
    )

    # --------------------------------------
    # Transcription
    # --------------------------------------

    print("\nStarting transcription...")

    start_time = time.perf_counter()

    segments, info = model.transcribe(
        str(audio_path),
        language="ar",
        beam_size=beam_size,
        vad_filter=False
    )

    # Faster-Whisper processes segments lazily.
    # Consume all segments to measure inference time.

    segments = list(segments)

    processing_time = (
        time.perf_counter() - start_time
    )

    # --------------------------------------
    # Create Transcript
    # --------------------------------------

    transcript = " ".join(
        segment.text.strip()
        for segment in segments
    ).strip()

    # --------------------------------------
    # Display Transcript
    # --------------------------------------

    print("\n================================")
    print("LOCAL TRANSCRIPTION RESULT")
    print("================================\n")

    if transcript:

        print(transcript)

    else:

        print("No speech detected.")

    # --------------------------------------
    # Performance
    # --------------------------------------

    print("\n================================")
    print("PERFORMANCE")
    print("================================")

    print(
        f"Audio Duration: "
        f"{info.duration:.2f} seconds"
    )

    print(
        f"Model Loading Time: "
        f"{load_time:.2f} seconds"
    )

    print(
        f"Processing Time: "
        f"{processing_time:.2f} seconds"
    )

    if processing_time > 0:

        realtime_speed = (
            info.duration / processing_time
        )

        print(
            f"Realtime Speed: "
            f"{realtime_speed:.2f}x"
        )

    print("\nDevice Used:", device)
    print("Compute Type:", compute_type)

    return transcript


# ==========================================
# 4. MAIN FUNCTION
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="CareLoop Local STT Test"
    )

    parser.add_argument(
        "--device",
        choices=["auto", "cuda", "cpu"],
        default="auto"
    )

    parser.add_argument(
        "--audio",
        type=Path,
        default=DEFAULT_AUDIO
    )

    parser.add_argument(
        "--beam-size",
        type=int,
        default=5
    )

    args = parser.parse_args()

    audio_path = (
        args.audio.expanduser().resolve()
    )

    # --------------------------------------
    # Check Audio File
    # --------------------------------------

    if not audio_path.is_file():

        parser.error(
            f"Audio file not found: {audio_path}"
        )

    print("\nAudio File:", audio_path)

    # --------------------------------------
    # Check CUDA
    # --------------------------------------

    missing_libraries = (
        check_windows_cuda_libraries()
    )

    if args.device == "cpu":

        device = "cpu"

    elif missing_libraries:

        print("\nCUDA Libraries Missing:")

        for library in missing_libraries:

            print("-", library)

        if args.device == "cuda":

            raise SystemExit(
                "GPU requested but CUDA libraries "
                "are unavailable. Install CUDA 12 "
                "and compatible cuDNN 9, or use "
                "--device cpu."
            )

        print(
            "\nCUDA is not ready."
            "\nSwitching to CPU INT8..."
        )

        device = "cpu"

    else:

        device = "cuda"

    # --------------------------------------
    # Run Inference
    # --------------------------------------

    try:

        run_transcription(
            audio_path,
            device,
            args.beam_size
        )

    except (RuntimeError, OSError) as error:

        error_message = str(error).lower()

        gpu_error = any(
            word in error_message
            for word in [
                "cuda",
                "cudnn",
                "cublas",
                "out of memory"
            ]
        )

        if (
            args.device == "auto"
            and device == "cuda"
            and gpu_error
        ):

            print("\nGPU inference failed:")
            print(error)

            print(
                "\nRetrying on CPU INT8..."
            )

            run_transcription(
                audio_path,
                "cpu",
                args.beam_size
            )

        else:

            raise


# ==========================================
# 5. START PROGRAM
# ==========================================

if __name__ == "__main__":

    main()