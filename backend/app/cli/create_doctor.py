import argparse
import getpass

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Clinic, ClinicStaffMembership, DoctorProfile, User, UserRole


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision a CareLoop doctor account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--specialty", default="Internal medicine")
    parser.add_argument("--clinic", default="CareLoop Clinic")
    args = parser.parse_args()
    password = getpass.getpass("Password (min 8 characters): ")
    if len(password) < 8:
        raise SystemExit("Password must be at least 8 characters")
    with SessionLocal() as db:
        if db.query(User).filter(User.email == args.email.lower()).first():
            raise SystemExit("Email already exists")
        user = User(email=args.email.lower(), display_name=args.name, password_hash=hash_password(password), role=UserRole.DOCTOR)
        db.add(user)
        db.flush()
        db.add(DoctorProfile(user_id=user.id, specialty=args.specialty))
        clinic = db.query(Clinic).filter(Clinic.name == args.clinic).first()
        if not clinic:
            clinic = Clinic(name=args.clinic)
            db.add(clinic)
            db.flush()
        db.add(ClinicStaffMembership(clinic_id=clinic.id, user_id=user.id))
        db.commit()
    print("Doctor account created")


if __name__ == "__main__":
    main()
