from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.db import SessionLocal
from backend.db.models import Company, Transaction, User, UserRole

WELCOME_BONUS_PEN = Decimal("50.00")


class AuthServiceError(Exception):
    """Error de autenticación, validación de estado o asignación de cuenta."""


def _resolve_active_company(db: Session, company_id: int | None = None) -> Company:
    if company_id is not None:
        company = db.scalar(select(Company).where(Company.id == company_id))
    else:
        company = db.scalar(
            select(Company).where(Company.is_active.is_(True)).order_by(Company.id.asc())
        )

    if company is None:
        raise AuthServiceError("No hay una empresa activa disponible para asignar al usuario.")
    if not company.is_active:
        raise AuthServiceError("La empresa asignada se encuentra inactiva.")
    return company


def login_or_register_user(
    *,
    gmail_email: str,
    google_sub: str,
    full_name: str | None = None,
    company_id: int | None = None,
) -> dict:
    """
    Inicia sesión con Gmail/Google o registra un usuario nuevo con bono de S/ 50.00.
    Retorna el contexto de sesión listo para el frontend o el pipeline.
    """
    clean_email = gmail_email.strip().lower()
    clean_sub = google_sub.strip()

    if not clean_email or not clean_sub:
        raise AuthServiceError("El correo de Gmail y el identificador de Google son obligatorios.")

    with SessionLocal() as db:
        with db.begin():
            user = db.scalar(select(User).where(User.google_sub == clean_sub))
            if user is None:
                user = db.scalar(select(User).where(User.gmail_email == clean_email))

            is_new_user = False

            if user is None:
                is_new_user = True
                company = _resolve_active_company(db, company_id=company_id)

                user = User(
                    company_id=company.id,
                    gmail_email=clean_email,
                    google_sub=clean_sub,
                    full_name=(full_name or clean_email.split("@")[0]).strip(),
                    role=UserRole.COMPANY_USER,
                    balance_pen=WELCOME_BONUS_PEN,
                    is_active=True,
                )
                db.add(user)
                db.flush()

                bonus_transaction = Transaction(
                    user_id=user.id,
                    company_id=company.id,
                    amount_pen=WELCOME_BONUS_PEN,
                    payment_method="ADMIN_ADJUST",
                    operation_ref=f"BONUS-WELCOME-50-U{user.id}",
                    status="APPROVED",
                )
                db.add(bonus_transaction)
            else:
                company = db.scalar(select(Company).where(Company.id == user.company_id))
                if not user.is_active:
                    raise AuthServiceError("El usuario está inactivo.")
                if company is None or not company.is_active:
                    raise AuthServiceError("La empresa del usuario está inactiva.")

                if not user.google_sub or user.google_sub.startswith("pending-oauth-"):
                    user.google_sub = clean_sub
                if full_name and full_name.strip():
                    user.full_name = full_name.strip()

            db.flush()
            role_value = user.role.value if hasattr(user.role, "value") else str(user.role)

            return {
                "user_id": user.id,
                "company_id": user.company_id,
                "company_name": company.name,
                "gmail_email": user.gmail_email,
                "full_name": user.full_name,
                "role": role_value,
                "balance_pen": user.balance_pen,
                "is_new_user": is_new_user,
                "bonus_granted_pen": WELCOME_BONUS_PEN if is_new_user else Decimal("0.00"),
            }