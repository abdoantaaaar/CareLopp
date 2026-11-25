# Backend handoff

The FastAPI/Neon integration is now implemented under `backend/`. Follow [backend/README.md](backend/README.md) to configure `.env`, run Alembic, provision a doctor, and start Uvicorn.

The mobile app uses `src/services/api-client.ts` and `expo-secure-store` for JWTs. `src/state/demo-context.tsx` is retained as the UI-facing state contract, but its active source is `/api/v1/sync/state`; it no longer seeds or persists clinical fixtures. Operations refetch after server confirmation.

The assistant/orb remains a visual and scripted-TTS surface only. A future AI phase can implement the service interfaces in `src/services/assistant-service.ts` and backend service boundaries without changing the approved clinical workflow.
