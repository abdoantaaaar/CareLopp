"""Inspect production interfaces without instantiating clients, sessions or Settings."""
import importlib
import inspect
from hashlib import sha256
from pathlib import Path
from evaluation.paths import REPOSITORY

INTEGRATIONS={
    "whisper":{"provider":"Groq","model":"whisper-large-v3","symbols":[("app.services.speech_to_text","SpeechToTextService.transcribe"),("app.services.audio_validation","validate_audio")]},
    "patient_llm":{"provider":"Groq","model":"openai/gpt-oss-120b","symbols":[("app.services.rag_answer_provider","GroqRagAnswerProvider.generate_text"),("app.services.patient_story_service","PatientStoryExtractionService.extract_patient_story"),("app.services.patient_story_service","PatientStoryProcessingService.process_patient_story"),("app.services.patient_story_policy","PatientStoryQuestionPolicy"),("app.services.onboarding_manager","PatientOnboardingConversationManager.confirm")]},
    "doctor_agent":{"provider":"Groq","model":"openai/gpt-oss-120b","symbols":[("app.services.doctor_agent_service","DoctorAgentService.handle_doctor_agent_request"),("app.services.doctor_agent_service","DoctorAgentToolExecutor.execute")]},
    "rag":{"provider":"OpenRouter","model":"nvidia/nemotron-3.5-embed-1b:free","symbols":[("app.services.embedding_service","OpenRouterEmbeddingService.generate_document_embedding"),("app.services.embedding_service","OpenRouterEmbeddingService.generate_query_embedding"),("app.services.patient_report_document_service","build_patient_report_document"),("app.services.rag_service","RagRetrievalService.search_patient_history")]},
    "tts":{"provider":"ElevenLabs","model":"eleven_multilingual_v2","symbols":[("app.services.text_to_speech","ElevenLabsTextToSpeechService.synthesize_speech"),("app.services.text_to_speech","ElevenLabsTextToSpeechService.stream_speech")]},
}


def discover():
    result={}
    for stage,entry in INTEGRATIONS.items():
        symbols=[]
        for module,name in entry["symbols"]:
            obj=importlib.import_module(module)
            for part in name.split("."): obj=getattr(obj,part)
            path=inspect.getsourcefile(obj)
            symbols.append({"symbol":module+":"+name,"file":str(Path(path).relative_to(REPOSITORY)).replace("\\","/"),"line":inspect.getsourcelines(obj)[1],"signature":str(inspect.signature(obj)),"source_sha256":sha256(Path(path).read_bytes()).hexdigest()})
        result[stage]={"provider":entry["provider"],"audited_model":entry["model"],"integration_points":symbols}
    return result
