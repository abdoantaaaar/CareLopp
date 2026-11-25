"""Preparation-only; requires a future fixture executor bridge, not scripted selection."""
from evaluation.runners.contracts import ADAPTER_REQUIREMENTS
STAGE="doctor_agent"
REQUIREMENTS=ADAPTER_REQUIREMENTS[STAGE]
PRODUCTION_ENTRYPOINT="app.services.doctor_agent_service:DoctorAgentService.handle_doctor_agent_request"
WRITE_CONFIRMATION_ALLOWED=False
