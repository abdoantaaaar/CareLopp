import argparse
import getpass

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Clinic, ClinicStaffMembership, User, UserRole


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision an authorized CareLoop receptionist account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--clinic", default="CareLoop Clinic")
    args = parser.parse_args()
    password = getpass.getpass("Password (min 8 characters): ")
    if len(password) < 8:
        raise SystemExit("Password must be at least 8 characters")
    with SessionLocal() as db:
        if db.query(User).filter(User.email == args.email.lower()).first():
            raise SystemExit("Email already exists")
        clinic = db.query(Clinic).filter(Clinic.name == args.clinic).first()
        if not clinic:
            raise SystemExit("Clinic does not exist. Create a doctor for it first or use the existing clinic name")
        user = User(email=args.email.lower(), display_name=args.name, password_hash=hash_password(password), role=UserRole.RECEPTIONIST)
        db.add(user)
        db.flush()
        db.add(ClinicStaffMembership(clinic_id=clinic.id, user_id=user.id))
        db.commit()
    print("Receptionist account created")


if __name__ == "__main__":
    main()
