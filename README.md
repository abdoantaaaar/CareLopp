<p align="center">
  <img src="docs/assets/careloop-banner.png" alt="CareLoop AI — voice-first doctor and patient care" width="100%" />
</p>

<p align="center">
  <strong>Voice-first patient care. A grounded AI assistant for doctors.</strong><br />
  <sub>React Native · Expo · FastAPI · GPT-OSS · Neon PostgreSQL · pgvector</sub>
</p>


<div align="center">
  <video
    src="https://github.com/user-attachments/assets/e619b5a7-0e26-4e3b-b0f1-f6c58447840e"
    width="300"
    controls
    autoplay>
  </video>
</div>

---

## ✨ About CareLoop AI

**CareLoop AI** connects clinic staff, patients, and doctors in a mobile-first healthcare experience. Patients share updates through an Egyptian Arabic voice assistant; doctors use a text-and-voice AI agent to access their **authorized** patient history and documents.

## 🏥 Reception & QR Onboarding

Reception staff register or link a patient and issue a one-time QR invitation to activate the patient account. Prescription images remain protected attachments.

**Flow:** `Reception → Patient record → QR invitation → Account activation`  
**Core:** FastAPI · JWT · Role-Based Access Control

## 🎙️ Patient AI — Voice & Follow-Up

**First call:** The assistant asks about symptoms and relevant history, extracts a structured patient-reported story, and lets the patient review and confirm it.  
**Follow-up:** The assistant uses the earlier confirmed story to ask what has changed and capture a new report.

**Flow:** `Voice → Whisper STT → GPT-OSS → Pydantic + Question Policy → Patient confirmation`  
**Voice response:** ElevenLabs TTS · **Status:** Patient-reported, *not clinically verified*



<div align="center">
  <video
    src="https://github.com/user-attachments/assets/48de142e-5445-457d-ac4b-54770ac10b7f"
    width="300"
    controls>
  </video>
</div>

## 🩺 Doctor AI Agent — Chat & Voice

Doctors can ask about linked patients, visits, reports and follow-ups, or request an authorized prescription view. The agent chooses from predefined tools; **Python executes them with server-side permission checks**. Voice and text use the same agent.

**Flow:** `Doctor request → GPT-OSS tool call → Authorized tool → Records / documents → Answer`  
**Core:** GPT-OSS (Groq) · FastAPI tool executor · Whisper STT · ElevenLabs TTS



<div align="center">
  <video
    src="PUT_VIDEO_URL_HERE"
    width="300"
    controls>
  </video>
</div><div align="center">
  <video
    src="https://github.com/user-attachments/assets/3c5caaf0-8145-498f-b165-9331b4cced21"
    width="300"
    controls>
  </video>
</div>

## 🔎 Medical RAG

CareLoop uses semantic search over patient-confirmed reports and eligible visit records, keeping each source's verification status clear. Exact lookups can use SQL instead of vector search.

**Flow:** `Question → Nemotron embedding (2048D) → Neon pgvector → Source evidence → GPT-OSS`  
**Core:** Nemotron embeddings (OpenRouter) · PostgreSQL / pgvector

## 📎 Private Prescriptions

Doctors and patients can access permitted documents through protected routes. Prescription images are **not OCR-processed, summarized, or embedded**.

**Flow:** `Authorized request → Protected file → In-app viewer`

## 🧰 Tech Stack

| Area | Technology |
|---|---|
| Application | React Native, Expo Router, TypeScript |
| Backend | FastAPI, SQLAlchemy, Pydantic, Alembic |
| Authentication & storage | JWT, RBAC, Neon PostgreSQL |
| AI reasoning & speech | GPT-OSS (Groq), Whisper, ElevenLabs |
| Retrieval | Nemotron embeddings, pgvector |

## ⚡ Getting Started

**App** — from the repository root:

```bash
npm install
npx expo start
```

**API** — in a separate terminal:

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Configure your own environment variables and provider credentials before running. Never commit `.env` files, private data, or database backups.

---

<sub>**Note:** CareLoop AI is a software project demonstration, not an autonomous diagnostic or prescribing system. Only synthetic or properly anonymized patient information should appear in public demos.</sub>
