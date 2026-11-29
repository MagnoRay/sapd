from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from backend.db.db import SessionLocal
from backend.db.models import (
    Company,
    GeminiWalletLog,
    PricingConfig,
    User,
    UserRole,
    WalletMovementType,
)


def run_seed() -> None:
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        with db.begin():
            # 1. Empresa base de administración SAPD (idempotente por RUC)
            company = db.scalar(select(Company).where(Company.ruc == "20000000001"))
            if not company:
                company = Company(
                    name="SAPD Administración",
                    ruc="20000000001",
                    prompt_template=(
                        "Extrae los datos de asistencia/tareo de la imagen en formato JSON "
                        "respetando campos, fechas y códigos de trabajador."
                    ),
                    is_active=True,
                )
                db.add(company)
                db.flush()

            # 2. Tarifa activa en PEN (exchange_rate = 1.000000 porque Gemini cobra en soles)
            model_name = "gemini-2.5-flash"
            active_pricing = db.scalar(
                select(PricingConfig).where(
                    PricingConfig.model_name == model_name,
                    PricingConfig.is_active.is_(True),
                )
            )
            if not active_pricing:
                active_pricing = PricingConfig(
                    model_name=model_name,
                    gemini_in_usd_1m=Decimal("1.125000"),
                    gemini_out_usd_1m=Decimal("9.375000"),
                    user_in_pen_1k=Decimal("0.002000"),
                    user_out_pen_1k=Decimal("0.008000"),
                    exchange_rate=Decimal("1.000000"),
                    is_active=True,
                    start_date=now,
                )
                db.add(active_pricing)
                db.flush()

            # 3. Administrador principal de SAPD (idempotente por gmail_email)
            admin_email = "mraymundodiaz@gmail.com"
            admin_user = db.scalar(select(User).where(User.gmail_email == admin_email))
            if not admin_user:
                admin_user = User(
                    company_id=company.id,
                    gmail_email=admin_email,
                    google_sub="pending-oauth-mraymundodiaz",
                    full_name="Magno Raymundo Diaz",
                    role=UserRole.PLATFORM_ADMIN,
                    balance_pen=Decimal("0.00"),
                    is_active=True,
                )
                db.add(admin_user)
                db.flush()

            # 4. Saldo inicial de control de billetera Gemini en PEN si está vacía
            has_wallet_logs = db.scalar(select(GeminiWalletLog.id).limit(1))
            if not has_wallet_logs:
                initial_pen = Decimal("50.00000000")
                wallet_log = GeminiWalletLog(
                    tareo_job_id=None,
                    type=WalletMovementType.TOP_UP,
                    amount_usd=initial_pen,
                    balance_after_usd=initial_pen,
                    description="Carga inicial de control de saldo Gemini (PEN)",
                )
                db.add(wallet_log)

    print("Seed completado correctamente (100% en PEN).")


if __name__ == "__main__":
    run_seed()