# CareLoop AI — Phase 1.5: Refine existing Expo UI and embed a conversational voice assistant

You are modifying an EXISTING React Native + Expo + TypeScript app in this repository. **Inspect the current code and AGENTS.md first. Do not initialize another project. Do not discard or rewrite working features.** Preserve the doctor/patient flows, patient records, appointment cards, clinical-note approval flow, care plan, task updates, and demo persistence.

## Goal and scope
Polish the current UI, replace all green/teal branding with a premium blue visual system, simplify authentication, and make the AI assistant central to BOTH home screens instead of a separate assistant destination. We are still in a frontend-focused milestone: create an honest, working demo with actual text-to-speech and typed commands; real STT/LLM/medical reasoning will come later via FastAPI + open-weight Hugging Face models. Do not pretend mock responses are real AI processing.

## 1) Visual direction (blue — not burgundy)
- Premium, modern, minimal healthcare product. Main canvas #F7F9FC; white cards #FFFFFF; primary navy text #13243A; secondary #64748B; accent #2563EB; cyan glow #37B6F6; deep assistant hero background #061832 / #0A244A; border #E7EDF5; pale blue #EAF3FF. Remove all green/teal from primary buttons, active tabs, progress, pills, and decorative gradients. Reserve semantic colors for warning/error/success only.
- Improve rhythm: spacing 8/12/16/24/32; large but restrained rounded corners, subtle borders, sparse shadows, thoughtful alignment and safe areas. Don't cram all content above the fold.
- Better Arabic font than the current one: use `IBM Plex Sans Arabic` if practical, or `Tajawal` as fallback; load consistently with Expo Font. Maintain correct RTL, readable Arabic strings, and mixed English medicine names. No font files from unknown sources.
- Build a coherent `theme`/design-tokens file and refactor EXISTING shared UI components. Do not scatter hard-coded colors.
- Provide calm button design: filled-blue primary, outlined secondary, ghost tertiary, 48px+ touch targets, consistent states, meaningful icons.

## 2) Orb asset and believable animation
- A blue, illuminated, particle-like Cortana-style orb reference image is supplied separately as `ai-orb-reference.png`. Copy it into `assets/images/ai-orb-reference.png` if it exists in the repository; otherwise explain how to add it and create a sensible placeholder until it is provided. Do not fetch remote copyrighted assets.
- The reference image has a dark opaque background and LOW resolution (~274x315), so never render its rectangular edges against a white surface. Place it within a deep-navy rounded hero surface, crop/mask appropriately, and use complementary layered blue glows/rings. Avoid enlarging it to a full-screen blurry image.
- Create a reusable `AIOrb` component with `idle`, `speaking`, `listening`, `processing`, `success`, and `error` states. Implement GPU-friendly breathing/scale/opacity/halo animations with React Native Reanimated and optional Expo-compatible SVG. Use restrained natural motion. Touching the orb focuses the inline conversation controls.
- `speaking` pulses while the TTS engine is speaking (use Expo Speech `onStart`, `onDone`, `onError`); `listening` activates only after a clear microphone action and permission. Stop animations and speech correctly on logout/unmount.
- A still reference image cannot truly morph into a 3D fluid particle simulation; favor convincing lightweight 2D animation compatible with Expo Go over fragile 3D libraries.

## 3) Authentication UX: ONE login
- Remove `Login as Doctor` and `Login as Patient` buttons from welcome/login.
- Show ONE login form: email or phone, password, `Sign in`, plus a subtle `Activate patient account` entry for invited patients. No public `register as doctor` flow in the current demo.
- In mock auth, resolve the role from seeded test credentials/approved invitation record, NOT a manual role selection; route to doctor vs patient dashboard automatically. Keep the demo accounts documented in README, clearly marked DEMO. Never expose real secrets or treat this as production security.
- Doctor account is seeded/invited by administrator in the planned production design; doctor creates a patient record/invite code; the patient activates their account once, then uses the same login form thereafter. Keep routes client-side protected; FastAPI must enforce authorization in the future.
- Hide developer-only role-switch tools behind an explicitly labeled DEV-only menu, not the normal user UI.

## 4) Home screen: voice-first but not voice-only
- Keep the existing dashboard cards, today schedule, next patient, approved instructions, medicines, and follow-up tasks.
- At top: compact greeting header, then an integrated **assistant hero section** with the animated blue orb and short assistant text. The orb is always on the home screen.
- Do NOT require the user to navigate to a standalone Assistant screen. Replace its bottom tab with a useful existing destination if needed, e.g. Notifications/History; preserve assistant access via a persistent orb/home hero and optional compact microphone floating action.
- Under the orb: an inline chat composer with text input, send button, visible mic button, voice state indicator, mute/volume toggle, and optional `Expand conversation` bottom sheet. Chat should stay in context with the dashboard, not switch to a new route.
- Example suggested actions on doctor home: `افتح ملف أحمد`, `مين المريض التالي؟`, `اعرض مواعيد النهاردة`.
- Example suggested actions on patient home: `فكرني بتعليمات الدكتور`, `إمتى المتابعة؟`, `إيه المهام اللي لسه عليا؟`.

## 5) Spoken welcome and turn-taking (honest capabilities)
- On a successful login / first home entry in a new app session, play ONE SHORT spoken welcome, keyed to user role/name using device TTS via `expo-speech` if an Arabic voice is available:
  Doctor: `أهلًا يا دكتور عمر، عامل إيه النهارده؟ تحب نبدأ بإيه؟`
  Patient: `أهلًا يا أحمد، تحب نراجع خطة المتابعة بتاعتك؟`
- Show the text visually at the same time, animate orb in `speaking`, then return to `idle`. Avoid repeating speech on every re-render, tab visit, or resumed screen. Persist an `Auto greeting voice` preference and offer immediate `Mute/Stop`.
- Never auto-enable the microphone just because the app opened. Ask permission and enable recording only on explicit tap to start a voice turn, with an obvious microphone state and Stop button. Do not automatically record a clinic conversation.
- For THIS FRONTEND milestone: typed chat must work using a real local demo command router grounded in shared demo state (patient names, next appointments, follow-up tasks). Support simple text commands like `هاتلي أحمد` by opening the selected patient profile; handle ambiguity and missing info. Implement TTS playback for locally generated DEMO responses. Avoid scripted fake transcription of a recorded utterance.
- Provide a microphone capture UI with `expo-audio` if compatible with the installed Expo SDK; it can record and stop locally with permission, but if there is no STT backend yet, **explicitly label voice interpretation as `قريبًا` or `التعرف على الكلام غير متصل بعد`**. No simulated conversation masquerading as live recognition.
- Provide a service interface such as `AssistantService.sendText(...)` and `AssistantService.sendAudio(...)`, plus a UI state machine (`idle → listening → processing → speaking → idle`) for upcoming real integration. Future real voice turn flow: `mobile recording -> FastAPI -> faster-whisper transcription -> LLM/tool selection -> approved database lookup -> response -> TTS`. Support eventual WebSocket/streaming implementation but do not pretend it exists today.
- TTS availability and Egyptian-Arabic voice quality vary with installed device voices; gracefully fall back to text if Arabic TTS is unavailable.

## 6) Doctor / patient screens polish
- Doctor: compact top header, assistant hero, next-patient card with one prominent `ابدأ الجلسة` action, day appointments, follow-up alerts. Match the improved blue system across patients list, session recorder, note review and approvals.
- Patient: personalized header, assistant hero, clear `Today` care-plan summary, doctor-approved medication cards (name, dose and timing ONLY from approved mock data), pending tasks, appointment, uploaded documents. No AI-generated dosing or advice.
- Keep doctors' approval gate: nothing generated from a draft session should reach patients until explicit approval. Preserve consent notice before any session recording.
- For the demo, use ONLY fictional patient data. Mark mock summaries as demo (not generated from the recorded audio).

## 7) Implementation standards and deliverables
1. Inspect relevant files, note the existing SDK/router and dependency versions, and briefly list exactly what will change.
2. Modify the existing code incrementally, using the current router and state libraries. Do not add large dependencies for the orb, or change Expo SDK unnecessarily.
3. Ensure shared data updates survive navigation; keep current functional flows intact.
4. Implement working login-by-demo-credential routing, embedded assistant UI, typed command router, TTS greetings, animated orb and visual redesign.
5. Run `npx tsc --noEmit` and compatible project checks, fix errors; if you cannot run an actual Android device, say so. Don't claim device testing you didn't perform.
6. Update `README.md` with demo credentials, how to disable auto-greeting, voice limitations, and instructions to copy orb asset.
7. Summarize changed files, completed behavior, deliberately unimplemented real voice/LLM features, and exact steps to run with `npx expo start` in Expo Go.

## Acceptance tests
- No green or teal brand UI remains; blue/white style and legible Arabic typography everywhere.
- No role selector at login. Doctor demo account goes to doctor home; invited patient demo account goes to patient home.
- The supplied dark-blue orb is visually integrated on each home screen without visible rectangular edges, and animates by assistant state.
- On login, a single SHORT greeting speaks (if device voice works), with visible mute/disable, and does not repeat on navigation.
- Doctor can TYPE `هاتلي أحمد` and open Ahmed's local demo profile; patient can TYPE a follow-up question and receive a data-grounded local demo response + optional speech.
- Pressing a mic button never fakes STT; the user sees exactly what voice features are and are not implemented.
- Existing session->doctor review->approve->patient plan->task update demo remains functional.
- Expo Go app starts without a red error screen.
