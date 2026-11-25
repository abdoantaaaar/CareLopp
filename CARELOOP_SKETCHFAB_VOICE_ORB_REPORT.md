# CareLoop — Sketchfab voice orb integration

> **Superseded on 2026-11-14:** the active UI now uses the original local `CareLoopVoiceOrb` renderer. The hosted player was removed from all active screens in response to the user's requirement for no loading screen or branding. Historical Sketchfab findings below are retained for reference, not current runtime behavior. The local geometry is not the exact Sketchfab asset and does not download/reconstruct it. See `CARELOOP_END_TO_END_FUNCTIONAL_TEST_REPORT.md` for the current audit and verification boundaries.

## Current status

### Latest UI and speech follow-up

- Welcome now uses the same `CareLoopSketchfabOrb` as Doctor Voice and the shared Patient initial/follow-up voice screen. There are no remaining direct `AIOrb` usages in route screens. Native/network-failure fallbacks are intentionally retained; actual native Sketchfab rendering remains unverified.
- Removed CareLoop's extra attribution line below the visual. The hosted model/creator remain identified in the iframe title and this report. Requested `ui_watermark=0` through the official API; the selected embed **still displays its own icon**. No masking or cropping was added. Completely removing the provider's logo/controls still requires eligible account/embed permissions.
- Doctor Home fills the available content height. The visual is centered within a flexible stage, with voice actions below. Patient voice uses the same flexible stage. The chatbot launcher is now a 58px circle with a visible **جرّب اسألني** hint, positioned above the voice controls so it does not cover Start Voice.
- Browser acceptance used the actual Expo application at 390×844 with intercepted synthetic login/state responses and no real account. The Doctor iframe center was **Y=384px**, width **342px**. The circular launcher radius was **29px**; opening the chat and hint/button separation passed. Welcome and Doctor screenshots are `.expo/orb-visual-test/welcome-updated.png` and `.expo/orb-visual-test/doctor-centered.png`.
- Speech loading now waits up to 15 seconds while still loading/buffering, rather than declaring failure after four seconds. A timeout pauses playback and cannot trigger an unsolicited microphone restart. The End Voice button keeps its label while recording.
- Doctor WebSocket speech errors now return specific allowlisted codes for credits, authentication/permissions, missing configuration, unavailable voice, rate limiting, timeout, and rejected input. Logs contain only these codes and exception class names. A provider `401/quota_exceeded` is correctly classified as credit exhaustion rather than an invalid key. There are no automatic provider retries.

**Speech verification:** after explicit authorization, exactly **one** live ElevenLabs streaming request was made with a short synthetic Arabic greeting. It returned **HTTP 200**, **audio/mpeg**, **38,496 bytes**, about **1,297ms**. `ffprobe` confirmed MP3, 44,100Hz, mono, **2.403250 seconds**. File: `.expo/orb-visual-test/doctor-tts-once.mp3`. This demonstrates that the configured provider/voice worked for this request; it does not establish the cause of the earlier generic error or prove all future requests succeed.

A read-only provider check found the configured voice available (HTTP 200), while the subscription endpoint returned `401/missing_permissions`. Therefore account quota could not be inspected, and quota exhaustion is **not** claimed as the cause. No keys or provider response details were exposed.

The already-generated MP3 was then played through the actual Doctor Voice frontend with a mocked WebSocket and synthetic microphone stream in isolated Chrome. Playback completed, recording resumed, and End Voice worked. The test made **no additional TTS requests** and used no real microphone or medical data. This is not a live clinical WebSocket/provider E2E test or physical-device certification.

Latest checks:

```powershell
# Backend: isolated SQLite and mocked providers only
cd backend
& 'C:\Users\Administrator\miniconda3\envs\careloop-ai\python.exe' -m pytest -q tests/test_ai_services.py tests/test_doctor_agent_tool_calling.py
# 58 passed; one existing Starlette/AnyIO deprecation warning

# Repository root
npx tsc --noEmit
npx expo lint
node scripts/check-sketchfab-orb.mjs
node scripts/check-doctor-voice-loop.mjs
node scripts/check-doctor-voice-socket.mjs
node scripts/check-chatbot-ui.mjs
npx expo export --platform web --output-dir .expo/orb-web-export
```

All listed checks passed. Expo and the combined FastAPI/RAG development server remain running; both status/liveness probes returned HTTP 200. Database schema and clinical records were not modified by this work. AI/provider selection, voice protocol, authorization, and onboarding workflow were preserved.

Additional files changed in this follow-up: `src/app/index.tsx`, `src/components/floating-assistant.tsx`, `backend/app/api/doctor_assistant_voice.py`, `backend/app/services/text_to_speech.py`, `backend/tests/test_ai_services.py`, and `backend/tests/test_doctor_agent_tool_calling.py`, along with the orb/voice/layout/tests listed below. Local acceptance scripts and screenshots live under ignored `.expo/orb-visual-test/`.

### Earlier integration evidence and architecture

The actual hosted model is now visible on white and its animation transitions were verified in an isolated, live headless Chrome browser. TypeScript, lint, Web export, mocked controller/loader/SSR checks, and the existing mocked two-turn Doctor voice regression passed. Physical Android/iOS and real microphone/provider calls were not tested.

**Remaining limitation:** the selected hosted embed still displays Sketchfab controls/hints despite the official hide-UI parameters. Those parameters require an eligible Premium account. A completely control-free result is **not achieved** with the current hosted model. No CSS cropping, overlays, iframe DOM access, branding removal, or asset extraction was used to bypass this restriction.

The displayed screenshot was caused by the previous Web component explicitly returning the old orb while `isCallActive=false`. Web now mounts the selected hosted viewer as soon as the voice surface opens, including before a call. Ending a call returns the visual state to idle; leaving the mounted surface unloads its iframe and stops the viewer. No microphone is activated by loading the visual.

The later screenshot showing an empty white viewer had a separate, reproduced cause: the real material named `effect` has `Opacity.type="additive"`. Its light disappears against white even while animation time advances. The controller now uses the official `getMaterialList` / `setMaterial` API to change additive opacity to `alphaBlend` **in this viewer instance only**. It retains the original textures, geometry and animation; it does not save changes to the hosted model. A real post-change query confirmed `alphaBlend`, and desktop/mobile-size screenshots confirmed the model is visible. The result has less additive glow than the original dark-background presentation.

## Asset and rendering

- Hosted asset: **Wavy lines effect**, creator **tamminen**.
- Model ID: `d4f0692c13d748c78426be370c734df8`.
- Public metadata and official SDK checks returned HTTP 200 in the preceding integration work. Metadata reports one animation.
- No local GLB, extracted model assets, Three.js, or alternative model is used.
- Web uses the official Sketchfab Viewer API, version 1.12.1, with the official iframe.
- Android/iOS retain the existing visualization as the native fallback. No native hosted-viewer success is claimed. Expo SDK 58 supports DOM components and WebView approaches, but those require actual native acceptance before replacing the fallback.

## White scene and centering

The iframe, its surrounding layout, and the Doctor/Patient voice scenes use white. `setBackground({color: [1, 1, 1]})` requests an opaque white background inside the viewer. The model is centered in a responsive, borderless layout. The dark scene and decorative orb frame have been removed; controls have contrasting text and buttons on white.

This is a matching opaque background, **not transparent rendering**. Sketchfab transparency and removal of particular branding/controls have account-tier limitations. Official `ui_controls=0`, `ui_animations=0`, `ui_infos=0`, `ui_hint=0`, `ui_watermark=0`, and `ui_stop=0` are requested, but the live embed ignored the Premium UI options. The iframe has `pointer-events:none`, `tabIndex=-1`, and camera interaction disabled through the official API: clicking/tapping the visual cannot manually pause or manipulate it. The third-party controls may still be visible. An eligible owner-provided embed is required to hide them through supported settings. A brief default background during third-party initialization is still possible.

## Voice-state mapping

| Existing state | Animation speed |
| --- | --- |
| Idle, including pre-call preview | 0.65 |
| Listening / user speech | Paused, per the latest user request |
| Transcribing, processing, generating audio, buffering | 1.0 |
| Actual assistant audio playback | 1.3 |
| Recoverable error | 0.2 |

Doctor uses `speaking && playerStatus.playing`; Patient uses the existing conversation state and `useAudioPlayerStatus(player).playing`. Audio generation alone does not select the speaking animation. No voice WebSocket protocol, VAD, AI service, authorization, prescription action, scheduling, report, or backend behavior was changed.

## Lifecycle, failure, and privacy

- Initialize once per mounted viewer; state updates call the animation API.
- Wait for `viewerready`, discover the real animation, select it, and set `loopOne`.
- SDK timeout: 12 seconds; viewer initialization timeout: 35 seconds; no automatic retry loop.
- Unsupported animation/API failure shows the existing fallback and leaves voice controls usable.
- Late callbacks cannot revive a disposed viewer. Cleanup pauses/stops the API and unloads the iframe.
- Reduced motion and a hidden browser document pause animation.
- A render error boundary prevents a visual error from removing voice controls.
- Only presentation state reaches the controller. No names, clinical data, transcripts, recordings, or authentication tokens are passed to Sketchfab.
- SDK script and iframe use `no-referrer`; embed analytics are disabled with `dnt=1`. Microphone, camera, and autoplay audio permissions are denied in the iframe.

## Files

| Path | Responsibility |
| --- | --- |
| `src/components/careloop-sketchfab-orb.web.tsx` | Hosted Web viewer, pre-call mounting, fallback, lifecycle and error boundary |
| `src/components/careloop-sketchfab-orb.native.tsx` | Existing native visualization fallback |
| `src/components/careloop-sketchfab-orb.tsx` | Platform resolution export |
| `src/components/careloop-sketchfab-orb.types.ts` | Shared visual props |
| `src/services/sketchfab-viewer.web.ts` | Single official SDK loader |
| `src/services/sketchfab-orb-controller.ts` | Animation discovery, white-background material adaptation, listening pause, state speeds, cleanup |
| `src/components/ui/careloop-orb-stage.tsx` | Invisible centered layout without a decorative card |
| `src/components/ui/screen.tsx` | Optional scene background override |
| `src/components/doctor-voice-call.tsx` | Hosted component and actual playback visual state |
| `src/app/doctor/(tabs)/index.tsx` | White voice surface and readable controls/text |
| `src/app/patient/onboarding/conversation.tsx` | Shared initial/follow-up visual and playback state |
| `scripts/check-sketchfab-orb.mjs` | Mocked API/loader lifecycle plus actual React initial-render regression |
| `scripts/check-doctor-voice-loop.mjs` | Updated visual import stub; existing two-turn audio regression |
| `scripts/preview-sketchfab-orb.mjs` | Local public-asset-only live visual acceptance harness |

## Verification executed

- `npx tsc --noEmit`: passed.
- `npx expo lint`: passed.
- `npx expo export --platform web --output-dir .expo/orb-web-export`: passed.
- Development runtime: restarted the identified stalled CareLoop Expo process, cleared Metro cache, and left `npx expo start --web --port 8081` running. Metro returned `packager-status:running`; the Web page returned HTTP **200** after its initial bundles finished. The existing backend `/health` returned HTTP **200**; backend code/configuration was not changed. Initial HTTP probes timed out during the cold bundle and caused a request-aborted development log; the later completed page request succeeded.
- `node scripts/check-sketchfab-orb.mjs`: passed. Covers pre-call iframe presence, white background, animation state speeds, loop selection, no reinitialization per state, reduced motion, disposal, late callbacks, unsupported animations, SDK network failure and explicit reload.
- `node scripts/check-doctor-voice-loop.mjs`: passed. Mocked two-turn playback/recording loop.
- Real public hosted viewer: verified in isolated headless Chrome, including 390px mobile-size and 900px desktop-size viewports. This is a live visual/controller test, not authenticated clinical E2E.
- Real animation: UID `979d35431003457d9984e362a98883f0`, name `Animation`, duration **4.125 seconds**; exactly one initialization during all state changes.
- Observed API times (seconds): idle `0.1618 → 0.4833`; listening `0.4942 → 0.4942`; processing `0.6442 → 1.1442`; speaking `1.3609 → 2.0321`; reduced motion and hidden-page state both stayed at `2.0321`. After another 7.2 seconds at idle speed, time was `2.5759`, confirming looping rather than stopping at the clip end. Local acceptance diagnostic: `liveStates=PASS`.
- Real material query: `effect`, opacity `alphaBlend`, factor `1`, enabled. Screenshots: `.expo/orb-visual-test/orb-white-alpha.png` and `.expo/orb-visual-test/orb-mobile-states.png` (local ignored test artifacts).
- Real hide-UI result: **not supported by the current selected embed**. Timeline/info/hint UI remained visible; this is not reported as passed.
- No Groq, OpenRouter, ElevenLabs, microphone, database mutation, or migration was invoked. Only the public Sketchfab asset was loaded over the network.
- Real microphone/provider E2E, physical touch behavior, Android and iOS remain unverified. Native retains its existing fallback.

Exact live visual commands, from the repository root (Playwright is ephemeral test tooling, not an app dependency):

```powershell
node scripts/preview-sketchfab-orb.mjs
# Separate terminal; this loads only the public model and simulated visual states.
npx --yes --package=playwright playwright screenshot --channel=chrome '--viewport-size=390,1100' '--wait-for-selector=body[data-scenario]' --timeout=60000 'http://127.0.0.1:8891/?autoload=1&verify-states=1' '.expo/orb-visual-test/orb-mobile-states.png'
# Public animation/material diagnostics only:
(Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8891/diagnostics').Content
```

## Manual acceptance

1. Start Expo with `npx expo start --web`. Open Doctor Home and refresh. The selected hosted model should load before Start Voice, centered on white.
2. For an isolated visual test without CareLoop data or AI calls: run `node scripts/preview-sketchfab-orb.mjs`, open `http://127.0.0.1:8891`, click **Load viewer**, then exercise Idle, Listening, Thinking, Speaking, Error, Reduce motion, Read animation time, and End/unload. These are simulated visual states only. Listening must pause; idle must resume. The visual itself must not accept pause/drag gestures.
3. In Doctor Voice, manually start a call and verify the orb changes with real playback and listening. No automatic microphone activation should occur.
4. Repeat in Patient initial onboarding and an existing eligible follow-up session. Verify report review navigation continues working.
5. Block Sketchfab requests in a test browser and reload the voice screen. Confirm the fallback appears and voice buttons remain usable.

Sketchfab hosting/network availability, browser WebGL support, model availability, and account-tier UI controls remain external dependencies. Native WebView/DOM implementation and real-device acceptance remain separate work.

## Official references

- [Sketchfab Viewer API initialization](https://sketchfab.com/developers/viewer/initialization)
- [Sketchfab animation and background functions](https://sketchfab.com/developers/viewer/functions)
- [Expo SDK 58 WebView](https://docs.expo.dev/versions/v58.0.0/sdk/webview/)
- [Expo DOM components](https://docs.expo.dev/guides/dom-components/)
