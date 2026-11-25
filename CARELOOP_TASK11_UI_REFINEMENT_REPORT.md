# CareLoop AI — UI/UX Redesign and Assistant Refinement

> Updated on **2026-11-02** (Africa/Cairo).

## Status

**IMPLEMENTED AND EXPO BUILD VERIFIED**

The application now uses a modern burgundy visual system, redesigned public authentication screens, and a floating text-only CareLoop AI chat sheet. The large dashboard chatbot block and suggested-question chips were removed.

## Visual system

- Primary burgundy: `#7A1F3D`; dark interaction tones: `#5D162E` and `#471023`.
- Warm background and off-white surfaces replace the old blue/white treatment.
- Muted rose accents, softer borders, larger radii, and burgundy-tinted shadows are applied globally.
- Tab bars, splash/background configuration, notification cards, upload states, and the retained AI Orb were aligned with the new palette.
- The login and patient-activation routes were rebuilt as modern, mobile-first screens with clear hierarchy, restrained trust messaging, and a centered maximum width for Web.

## Floating assistant

- `FloatingAssistant` renders a burgundy button above the tab bar on doctor and patient dashboards.
- Tapping it opens an RTL modal bottom sheet with keyboard avoidance and safe-area padding.
- The conversation includes user/assistant bubbles, a grounded-source card, clear processing feedback, connection/error state, and a compact composer.
- There are no suggested questions, microphone controls, automatic TTS, large Orb, or technical visit identifiers.
- The modal closes before navigating to an authorized source record.

## Doctor role and patient context

The doctor assistant is no longer pre-bound to the next scheduled patient or the first patient in state.

- General operational questions about appointments, patient count, unread notifications, and new documents are answered from the authenticated doctor's current synchronized state.
- A medical-record request only calls the existing doctor RAG Answer API when the typed question contains a linked patient's recognizable name.
- A unique matched patient ID is selected from the authenticated linked-patient list; it is never supplied by the model.
- Ambiguous name matches return a clarification response instead of guessing.
- Questions without a patient context receive a clear scope response and cannot leak or mix records.
- Source navigation carries the locally authorized patient ID, not an LLM-generated identifier.

The patient assistant remains scoped to the authenticated patient's own approved history through `POST /api/v1/patient/assistant/answer`.

## Conversational context and dashboard corrections

- The doctor assistant remembers the last uniquely identified linked patient for follow-up questions in the same dashboard session. A question such as `أنا طلبت منه إيه آخر مرة؟` is therefore sent to the same authorized patient route instead of falling back to the general helper response.
- Full-name matches take priority over partial-name matches. Ambiguous first names return the matching linked names and require clarification.
- Follow-up questions are augmented with the locally resolved patient name and retrieval intent before calling the existing RAG Answer API. The patient ID still comes only from authenticated synchronized state.
- Simple greetings, assistant-name questions, thanks, and role questions receive natural role-aware local responses without unnecessary provider calls.
- Doctor dashboard `مواعيد اليوم` now filters by the current Cairo calendar date. `الموعد التالي اليوم` ignores completed and past appointments and has an explicit empty state.
- `متابعات اليوم` is separate from booked appointments. Explicit follow-up dates and confirmed numeric intervals such as `بعد 3 أيام` can become due on the calculated date, but they do not create a booked appointment without an explicit date/time booking action.
- `مستندات للمراجعة` counts linked-patient documents whose server status is `submitted`.
- The development account-settings block was removed. Logout is now a header action next to notifications.
- The repeated doctor name was removed by using initials in the avatar and neutral header copy.
- Login trust badges and the redundant storage sentence were removed and replaced by one concise CareLoop AI capability note.

## Files changed in this refinement

- `src/theme/index.ts`
- `app.json`
- `src/app/index.tsx`
- `src/app/auth/activate.tsx`
- `src/app/doctor/(tabs)/index.tsx`
- `src/app/patient/(tabs)/index.tsx`
- `src/app/doctor/(tabs)/_layout.tsx`
- `src/app/patient/(tabs)/_layout.tsx`
- `src/components/assistant-hero.tsx`
- `src/components/floating-assistant.tsx`
- `src/components/dev-tools-menu.tsx`
- `src/components/ai-orb.tsx`
- `src/components/notifications-center.tsx`
- `src/components/session-recorder.tsx`
- `src/app/patient/upload.tsx`
- `src/services/assistant-service.ts`
- `src/services/assistant-conversation.ts`
- `src/components/header.tsx`
- `backend/app/services/state.py`
- `scripts/check-chatbot-ui.mjs`

## Verification

| Check | Result |
| --- | --- |
| `npx tsc --noEmit` | Passed. |
| `npx expo lint` | Passed. |
| `node scripts/check-chatbot-ui.mjs` | Passed. |
| `npx expo-doctor` | 20/20 passed. |
| `npx expo export --platform web --output-dir .expo-web-ui-check` | Passed. |
| `backend/.venv/Scripts/python.exe -m pytest -q` | 68 passed; 122 existing dependency deprecation warnings. |
| `backend/.venv/Scripts/python.exe -m scripts.task11_live_verify` | Passed with real Neon retrieval, OpenRouter embeddings, Groq answers, valid sources, and authorization checks. |

The Web export completed successfully. A physical Android/iOS keyboard and layout walkthrough was not run during this refinement.
