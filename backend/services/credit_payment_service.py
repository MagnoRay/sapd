from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select

from backend.db.db import SessionLocal
from backend.db.models import (
    Company,
    GeminiWalletLog,
    TareoJob,
    TokenLog,
    Transaction,
    User,
    UserRole,
    WalletMovementType,
)

LOW_BALANCE_THRESHOLD_PEN = Decimal("5.00")
ALLOWED_PAYMENT_METHODS = {"YAPE", "PLIN", "TRANSFERENCIA", "ADMIN_ADJUST"}


class CreditPaymentError(Exception):
    """Error controlado en operaciones de crédito, recargas o consultas de saldo."""


def _quantize_pen(amount: Decimal | str | int) -> Decimal:
    if isinstance(amount, float):
        raise CreditPaymentError("No se permite float para montos monetarios; usa Decimal o str.")
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _quantize_ledger_pen(amount: Decimal | str | int) -> Decimal:
    if isinstance(amount, float):
        raise CreditPaymentError("No se permite float para montos monetarios; usa Decimal o str.")
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    return value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)


def top_up_user_credit(
    *,
    user_id: int,
    amount_pen: Decimal | str,
    payment_method: str = "ADMIN_ADJUST",
    payment_reference: str | None = None,
    approved_by: int | None = None,
) -> dict:
    """
    Acredita saldo en soles (PEN) a un usuario y registra la transacción de forma atómica.
    """
    credit_pen = _quantize_pen(amount_pen)
    if credit_pen <= Decimal("0.00"):
        raise CreditPaymentError("El monto de recarga debe ser mayor a S/ 0.00.")

    clean_method = payment_method.strip().upper()
    if clean_method not in ALLOWED_PAYMENT_METHODS:
        raise CreditPaymentError(
            f"Método de pago no válido: {payment_method}. Usa uno de: {sorted(ALLOWED_PAYMENT_METHODS)}"
        )

    with SessionLocal() as db:
        with db.begin():
            user = db.scalar(select(User).where(User.id == user_id).with_for_update())
            if user is None:
                raise CreditPaymentError("Usuario no encontrado.")
            if not user.is_active:
                raise CreditPaymentError("El usuario se encuentra inactivo.")

            company = db.scalar(select(Company).where(Company.id == user.company_id))
            if company is None or not company.is_active:
                raise CreditPaymentError("La empresa asociada se encuentra inactiva.")

            new_balance = (user.balance_pen + credit_pen).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            user.balance_pen = new_balance

            clean_ref = (
                payment_reference.strip()
                if payment_reference and payment_reference.strip()
                else None
            )

            tx = Transaction(
                user_id=user.id,
                company_id=user.company_id,
                approved_by=approved_by,
                amount_pen=credit_pen,
                payment_method=clean_method,
                operation_ref=clean_ref,
                status="APPROVED",
            )
            db.add(tx)
            db.flush()

            return {
                "transaction_id": tx.id,
                "user_id": user.id,
                "credited_pen": credit_pen,
                "balance_pen": new_balance,
                "low_balance_alert": new_balance <= LOW_BALANCE_THRESHOLD_PEN,
            }


def top_up_gemini_wallet(
    *,
    admin_user_id: int,
    amount_pen: Decimal | str,
    description: str = "Recarga de saldo API Gemini (PEN)",
) -> dict:
    """
    Registra una carga de saldo en soles (PEN) en la billetera global de Gemini (solo PLATFORM_ADMIN).
    """
    credit_pen = _quantize_ledger_pen(amount_pen)
    if credit_pen <= Decimal("0.00000000"):
        raise CreditPaymentError("El monto en PEN debe ser mayor a S/ 0.00.")

    with SessionLocal() as db:
        with db.begin():
            admin_user = db.scalar(select(User).where(User.id == admin_user_id))
            if admin_user is None or admin_user.role != UserRole.PLATFORM_ADMIN:
                raise CreditPaymentError("Solo PLATFORM_ADMIN puede recargar la billetera Gemini.")

            last_wallet_log = db.scalar(
                select(GeminiWalletLog).order_by(GeminiWalletLog.id.desc()).limit(1)
            )
            current_pen = (
                last_wallet_log.balance_after_usd if last_wallet_log else Decimal("0.00000000")
            )
            new_balance_pen = (current_pen + credit_pen).quantize(
                Decimal("0.00000001"), rounding=ROUND_HALF_UP
            )

            log = GeminiWalletLog(
                tareo_job_id=None,
                type=WalletMovementType.TOP_UP,
                amount_usd=credit_pen,
                balance_after_usd=new_balance_pen,
                description=description.strip(),
            )
            db.add(log)
            db.flush()

            return {
                "wallet_log_id": log.id,
                "credited_pen": credit_pen,
                "balance_after_pen": new_balance_pen,
            }


def get_user_credit_summary(user_id: int, limit: int = 20) -> dict:
    """
    Vista individual para el usuario: saldo disponible, alerta preventiva y sus movimientos.
    """
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.id == user_id))
        if user is None:
            raise CreditPaymentError("Usuario no encontrado.")

        txs = db.scalars(
            select(Transaction)
            .where(Transaction.user_id == user.id)
            .order_by(Transaction.id.desc())
            .limit(limit)
        ).all()

        return {
            "user_id": user.id,
            "full_name": user.full_name,
            "gmail_email": user.gmail_email,
            "balance_pen": user.balance_pen,
            "low_balance_threshold_pen": LOW_BALANCE_THRESHOLD_PEN,
            "low_balance_alert": user.balance_pen <= LOW_BALANCE_THRESHOLD_PEN,
            "transactions": [
                {
                    "id": t.id,
                    "amount_pen": t.amount_pen,
                    "payment_method": (
                        t.payment_method.value
                        if hasattr(t.payment_method, "value")
                        else t.payment_method
                    ),
                    "operation_ref": t.operation_ref,
                    "status": t.status.value if hasattr(t.status, "value") else t.status,
                    "created_at": t.created_at,
                }
                for t in txs
            ],
        }


def get_platform_admin_overview(admin_user_id: int) -> dict:
    """
    Vista global para PLATFORM_ADMIN: saldo billetera Gemini en PEN, consumo general y por usuario.
    """
    with SessionLocal() as db:
        admin_user = db.scalar(select(User).where(User.id == admin_user_id))
        if admin_user is None or admin_user.role != UserRole.PLATFORM_ADMIN:
            raise CreditPaymentError("Acceso restringido a PLATFORM_ADMIN.")

        last_wallet = db.scalar(
            select(GeminiWalletLog).order_by(GeminiWalletLog.id.desc()).limit(1)
        )
        gemini_balance_pen = (
            last_wallet.balance_after_usd if last_wallet else Decimal("0.00000000")
        )

        totals = db.execute(
            select(
                func.coalesce(func.sum(TokenLog.gemini_cost_usd), Decimal("0.00000000")),
                func.coalesce(func.sum(TokenLog.user_charged_pen), Decimal("0.00")),
                func.count(TokenLog.id),
            )
        ).one()

        users_rows = db.execute(
            select(
                User.id,
                User.full_name,
                User.gmail_email,
                User.role,
                User.balance_pen,
                User.is_active,
                func.coalesce(func.sum(TokenLog.user_charged_pen), Decimal("0.00")).label(
                    "total_spent_pen"
                ),
                func.coalesce(func.sum(TokenLog.gemini_cost_usd), Decimal("0.00000000")).label(
                    "total_gemini_pen"
                ),
                func.count(func.distinct(TareoJob.id)).label("jobs_count"),
            )
            .outerjoin(TareoJob, TareoJob.user_id == User.id)
            .outerjoin(TokenLog, TokenLog.tareo_job_id == TareoJob.id)
            .group_by(User.id)
            .order_by(User.id.asc())
        ).all()

        return {
            "gemini_wallet_balance_pen": gemini_balance_pen,
            "total_gemini_spent_pen": totals[0],
            "total_user_billed_pen": totals[1],
            "total_api_calls": totals[2],
            "users": [
                {
                    "user_id": row.id,
                    "full_name": row.full_name,
                    "gmail_email": row.gmail_email,
                    "role": row.role.value if hasattr(row.role, "value") else str(row.role),
                    "balance_pen": row.balance_pen,
                    "is_active": row.is_active,
                    "total_spent_pen": row.total_spent_pen,
                    "total_gemini_pen": row.total_gemini_pen,
                    "jobs_count": row.jobs_count,
                }
                for row in users_rows
            ],
        }