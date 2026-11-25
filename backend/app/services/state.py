from datetime import datetime, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    CarePlan,
    ClinicalNote,
    DoctorPatientLink,
    Document,
    FollowUpTask,
    MedicationInstruction,
    MedicalSummary,
    Notification,
    PatientRecord,
    Prescription,
    PrescriptionImage,
    User,
    UserRole,
    Visit,
)

CAIRO_TIMEZONE = ZoneInfo("Africa/Cairo")


def _cairo_datetime(value: datetime) -> datetime:
    aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return aware.astimezone(CAIRO_TIMEZONE)


def _age(patient: PatientRecord | None) -> int:
    if not patient or not patient.date_of_birth:
        return 0
    now = datetime.now(timezone.utc)
    dob = patient.date_of_birth
    return max(0, now.year - dob.year - ((now.month, now.day) < (dob.month, dob.day)))


def _summary(db: Session, visit: Visit) -> dict:
    note = db.get(ClinicalNote, visit.id)
    plan = db.query(CarePlan).filter_by(visit_id=visit.id).first()
    visible_plan = plan if plan and (visit.status.value != "approved" or plan.status == "approved") else None
    meds = db.query(MedicationInstruction).filter_by(care_plan_id=visible_plan.id).all() if visible_plan else []
    return {
        "symptoms": note.symptoms if note else "",
        "previousMedications": note.previous_medications if note else "",
        "doctorInstructions": note.follow_up_instructions if note else "",
        "prescribedMedications": [
            {
                "id": str(item.id),
                "name": item.medication_name,
                "strength": item.strength_text,
                "dose": item.dosage_text or None,
                "doseUnit": item.dose_unit,
                "quantity": item.quantity_text,
                "timing": item.frequency_text or None,
                "duration": item.duration_text or None,
                "instructions": item.administration_instructions or item.additional_instructions,
                "startDate": item.start_date.isoformat() if item.start_date else None,
                "endDate": item.end_date.isoformat() if item.end_date else None,
                "status": item.status,
                "approvedAt": item.approved_at.isoformat() if item.approved_at else None,
            }
            for item in meds
        ],
        "followUpDate": visible_plan.follow_up_date.isoformat() if visible_plan and visible_plan.follow_up_date else "",
        "followUpInterval": visible_plan.follow_up_interval_text if visible_plan else "",
        "followUpInstructions": visible_plan.follow_up_instructions if visible_plan else "",
        "followUpStatus": visible_plan.follow_up_status if visible_plan else "",
        "followUpIsAppointment": False,
        "doctorNotes": note.physician_notes if note else "",
    }


def build_state(db: Session, user: User) -> dict:
    if user.role == UserRole.DOCTOR:
        links = db.query(DoctorPatientLink).filter_by(doctor_id=user.id, is_active=True).all()
        patient_ids = [link.patient_id for link in links]
    elif user.role == UserRole.PATIENT:
        patient_record = db.query(PatientRecord).filter_by(portal_user_id=user.id).first()
        patient_ids = [patient_record.id] if patient_record else []
    else:
        patient_ids = []
    patient_records = db.query(PatientRecord).filter(PatientRecord.id.in_(patient_ids)).all() if patient_ids else []
    portal_user_ids = [item.portal_user_id for item in patient_records if item.portal_user_id]
    portal_users = {item.id: item for item in db.query(User).filter(User.id.in_(portal_user_ids)).all()} if portal_user_ids else {}
    patients = [
        {
            "id": str(item.id),
            "name": item.full_name,
            "age": _age(item),
            "phone": item.phone or "",
            "email": portal_users[item.portal_user_id].email if item.portal_user_id in portal_users else "",
            "avatarInitials": "".join(part[0] for part in item.full_name.split()[:2] if part),
            "lastVisitDate": "",
            "followUpStatus": "on-track",
            "invitationCode": "",
            "accountStatus": "active" if item.portal_user_id else "not_activated",
        }
        for item in patient_records
    ]
    appointment_query = db.query(Appointment).filter(Appointment.patient_id.in_(patient_ids)) if patient_ids else db.query(Appointment).filter(False)
    if user.role == UserRole.DOCTOR:
        appointment_query = appointment_query.filter(Appointment.doctor_id == user.id)
    appointments = appointment_query.order_by(Appointment.starts_at.asc()).all()
    visit_query = db.query(Visit).filter(Visit.patient_id.in_(patient_ids)) if patient_ids else db.query(Visit).filter(False)
    if user.role == UserRole.PATIENT:
        visit_query = visit_query.filter(Visit.status == "approved")
    else:
        visit_query = visit_query.filter(Visit.doctor_id == user.id)
    visits = visit_query.order_by(Visit.created_at.desc()).all()
    plan_query = db.query(CarePlan).filter(CarePlan.patient_id.in_(patient_ids)) if patient_ids else db.query(CarePlan).filter(False)
    if user.role == UserRole.DOCTOR:
        plan_query = plan_query.filter(CarePlan.doctor_id == user.id)
    plans = {item.visit_id: item for item in plan_query.all()}
    plans_by_id = {item.id: item for item in plans.values()}
    task_query = db.query(FollowUpTask).filter(FollowUpTask.care_plan_id.in_(list(plans_by_id))) if plans_by_id else db.query(FollowUpTask).filter(False)
    if user.role == UserRole.PATIENT:
        approved_plan_ids = [item.id for item in db.query(CarePlan).filter(CarePlan.patient_id.in_(patient_ids), CarePlan.status == "approved").all()]
        task_query = task_query.filter(FollowUpTask.care_plan_id.in_(approved_plan_ids)) if approved_plan_ids else task_query.filter(False)
    tasks = task_query.order_by(FollowUpTask.due_at.asc()).all()
    documents = db.query(Document).filter(Document.owner_patient_id.in_(patient_ids)).order_by(Document.uploaded_at.desc()).all() if patient_ids else []
    prescriptions = db.query(Prescription).filter(Prescription.patient_id.in_(patient_ids)).order_by(Prescription.created_at.desc()).all() if patient_ids else []
    prescription_images = db.query(PrescriptionImage).filter(PrescriptionImage.prescription_id.in_([item.id for item in prescriptions])).all() if prescriptions else []
    prescription_sides = {(item.prescription_id, item.side) for item in prescription_images}
    prescription_doctor_ids = [item.doctor_id for item in prescriptions if item.doctor_id]
    prescription_doctors = {item.id: item.display_name for item in db.query(User).filter(User.id.in_(prescription_doctor_ids)).all()} if prescription_doctor_ids else {}
    notifications = db.query(Notification).filter_by(recipient_user_id=user.id).order_by(Notification.created_at.desc()).all()
    return {
        "active_role": user.role.value,
        "active_account_id": user.id,
        "active_patient_id": patient_ids[0] if patient_ids else None,
        "user": user,
        "patients": patients,
        "appointments": [
            {
                "id": str(item.id),
                "patientId": str(item.patient_id),
                "date": _cairo_datetime(item.starts_at).date().isoformat(),
                "time": _cairo_datetime(item.starts_at).strftime("%H:%M"),
                "type": item.reason or "",
                "status": item.status.value,
            }
            for item in appointments
        ],
        "visits": [
            {
                "id": str(item.id),
                "patientId": str(item.patient_id),
                "date": item.created_at.isoformat(),
                "title": "زيارة متابعة",
                "summary": _summary(db, item),
                "approved": item.status.value == "approved",
                "hasAiSummary": db.get(MedicalSummary, item.id) is not None if user.role == UserRole.DOCTOR else False,
                "isDemo": False,
            }
            for item in visits
        ],
        "tasks": [
            {
                "id": str(item.id),
                "patientId": str(item.patient_id),
                "visitId": str(plans_by_id[item.care_plan_id].visit_id) if item.care_plan_id in plans_by_id else "",
                "title": item.title or item.description,
                "detail": item.description,
                "category": item.category,
                "dueLabel": item.due_at.isoformat() if item.due_at else "",
                "status": item.status.value,
                "completedAt": item.completed_at.isoformat() if item.completed_at else None,
            }
            for item in tasks
        ],
        "documents": [
            {
                "id": str(item.id),
                "patientId": str(item.owner_patient_id),
                "title": item.filename,
                "uri": "",
                "createdAt": item.uploaded_at.isoformat(),
                "status": item.status.value,
            }
            for item in documents
        ],
        "prescriptions": [
            {
                "id": str(item.id),
                "patientId": str(item.patient_id),
                "doctorId": str(item.doctor_id) if item.doctor_id else None,
                "doctorName": prescription_doctors.get(item.doctor_id),
                "visitId": str(item.visit_id) if item.visit_id else None,
                "createdAt": item.created_at.isoformat(),
                "ocrStatus": item.ocr_status,
                "hasFront": (item.id, "front") in prescription_sides,
                "hasBack": (item.id, "back") in prescription_sides,
            }
            for item in prescriptions
        ],
        "notifications": [
            {
                "id": str(item.id),
                "role": user.role.value,
                "title": item.title,
                "body": item.body,
                "createdAt": item.created_at.isoformat(),
                "read": item.read_at is not None,
                "kind": "follow_up" if item.type.startswith("follow_up") else item.type,
            }
            for item in notifications
        ],
    }
