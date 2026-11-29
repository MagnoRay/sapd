from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from backend.db.db import SessionLocal
from backend.db.models import (
    Company,
    GeminiWalletLog,
    PricingConfig,
    TareoJob,
    TokenLog,
    User,
    WalletMovementType,
)

LOW_BALANCE_THRESHOLD_PEN = Decimal("5.00")
THOUSAND = Decimal("1000")
MILLION = Decimal("1000000")


class PricingBillingError(Exception):
    """Error controlado en validación de saldo, cálculo de tarifas o cobro atómico."""


def _to_decimal_non_negative(value: Decimal | str | int, field_name: str) -> Decimal:
    if isinstance(value, float):
        raise PricingBillingError(f"{field_name} no puede ser float; usa Decimal, str o int.")
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    if dec < Decimal("0"):
        raise PricingBillingError(f"{field_name} no puede ser negativo.")
    return dec


def _round_pen(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _round_ledger(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)


def _get_wallet_balance_pen(last_wallet: GeminiWalletLog | None) -> Decimal:
    if last_wallet is None:
        return Decimal("0.00000000")
    val = getattr(last_wallet, "balance_after_pen", None)
    if val is None:
        val = getattr(last_wallet, "balance_after_usd", Decimal("0.00000000"))
    return Decimal(str(val))


def get_company_prompt_and_pricing(company_id: int, model_name: str = "gemini-2.5-flash") -> dict:
    """Obtiene el prompt configurado de la empresa y la tarifa activa en PEN."""
    with SessionLocal() as db:
        company = db.scalar(select(Company).where(Company.id == company_id))
        if company is None or not company.is_active:
            raise PricingBillingError("Empresa no encontrada o inactiva.")

        pricing = db.scalar(
            select(PricingConfig)
            .where(
                PricingConfig.model_name == model_name,
                PricingConfig.is_active.is_(True),
            )
            .order_by(PricingConfig.id.desc())
        )
        if pricing is None:
            raise PricingBillingError(f"No existe PricingConfig activa para el modelo {model_name}.")

        return {
            "company_id": company.id,
            "prompt_template": company.prompt_template,
            "model_name": pricing.model_name,
            "pricing_config_id": pricing.id,
            "user_in_pen_1k": Decimal(str(pricing.user_in_pen_1k)),
            "user_out_pen_1k": Decimal(str(pricing.user_out_pen_1k)),
            "gemini_in_usd_1m": Decimal(str(pricing.gemini_in_usd_1m)),
            "gemini_out_usd_1m": Decimal(str(pricing.gemini_out_usd_1m)),
            "exchange_rate": Decimal(str(pricing.exchange_rate)) if pricing.exchange_rate else None,
        }


def validate_pre_processing_balance(
    *,
    user_id: int,
    estimated_user_charge_pen: Decimal | str = Decimal("0.10"),
    estimated_gemini_cost_pen: Decimal | str = Decimal("0.05"),
) -> dict:
    """Valida saldo del usuario y saldo de billetera Gemini antes de invocar al modelo."""
    min_user_pen = _to_decimal_non_negative(estimated_user_charge_pen, "estimated_user_charge_pen")
    min_gemini_pen = _to_decimal_non_negative(estimated_gemini_cost_pen, "estimated_gemini_cost_pen")

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.id == user_id))
        if user is None or not user.is_active:
            raise PricingBillingError("Usuario no encontrado o inactivo.")

        if user.balance_pen < min_user_pen:
            raise PricingBillingError(
                f"Saldo insuficiente en SAPD: disponible S/ {user.balance_pen}, requerido al menos S/ {min_user_pen}."
            )

        last_wallet = db.scalar(
            select(GeminiWalletLog).order_by(GeminiWalletLog.id.desc()).limit(1)
        )
        gemini_balance = _get_wallet_balance_pen(last_wallet)
        if gemini_balance < min_gemini_pen:
            raise PricingBillingError(
                f"Saldo insuficiente en billetera Gemini: disponible S/ {gemini_balance}."
            )

        return {
            "user_id": user.id,
            "user_balance_pen": user.balance_pen,
            "gemini_wallet_balance_pen": gemini_balance,
            "low_balance_alert": user.balance_pen <= LOW_BALANCE_THRESHOLD_PEN,
        }


def settle_tareo_usage_atomic(
    *,
    tareo_job_id: int,
    user_id: int,
    input_tokens: int,
    output_tokens: int,
    model_name: str = "gemini-2.5-flash",
) -> dict:
    """
    Calcula costos en PEN a partir de tokens reales y descuenta de forma atómica
    el saldo del usuario y la billetera global de Gemini, registrando TokenLog y totales del TareoJob.
    """
    if input_tokens < 0 or output_tokens < 0:
        raise PricingBillingError("Los tokens de entrada y salida no pueden ser negativos.")

    with SessionLocal() as db:
        with db.begin():
            user = db.scalar(select(User).where(User.id == user_id).with_for_update())
            if user is None or not user.is_active:
                raise PricingBillingError("Usuario no encontrado o inactivo.")

            job = db.scalar(select(TareoJob).where(TareoJob.id == tareo_job_id).with_for_update())
            if job is None:
                raise PricingBillingError("TareoJob no encontrado.")

            pricing = db.scalar(
                select(PricingConfig)
                .where(
                    PricingConfig.model_name == model_name,
                    PricingConfig.is_active.is_(True),
                )
                .order_by(PricingConfig.id.desc())
            )
            if pricing is None:
                raise PricingBillingError(f"No hay tarifa activa para {model_name}.")

            in_tok = Decimal(input_tokens)
            out_tok = Decimal(output_tokens)

            # Cobro al usuario en PEN (tarifa por 1k tokens)
            user_charge_raw = (
                (in_tok / THOUSAND) * Decimal(str(pricing.user_in_pen_1k))
                + (out_tok / THOUSAND) * Decimal(str(pricing.user_out_pen_1k))
            )
            user_charged_pen = _round_pen(user_charge_raw)

            # Costo base en USD por 1M tokens y conversión a PEN vía exchange_rate
            gemini_cost_usd_raw = (
                (in_tok / MILLION) * Decimal(str(pricing.gemini_in_usd_1m))
                + (out_tok / MILLION) * Decimal(str(pricing.gemini_out_usd_1m))
            )
            gemini_cost_usd = _round_ledger(gemini_cost_usd_raw)

            rate = Decimal(str(pricing.exchange_rate)) if pricing.exchange_rate else Decimal("1")
            gemini_cost_pen = _round_ledger(gemini_cost_usd * rate)

            if user.balance_pen < user_charged_pen:
                raise PricingBillingError(
                    f"Saldo insuficiente para cobrar S/ {user_charged_pen} (saldo actual: S/ {user.balance_pen})."
                )

            new_user_balance = _round_pen(user.balance_pen - user_charged_pen)
            user.balance_pen = new_user_balance

            last_wallet = db.scalar(
                select(GeminiWalletLog)
                .order_by(GeminiWalletLog.id.desc())
                .with_for_update()
                .limit(1)
            )
            prev_gemini_balance = _get_wallet_balance_pen(last_wallet)
            new_gemini_balance = _round_ledger(prev_gemini_balance - gemini_cost_pen)

            wallet_kwargs = {
                "tareo_job_id": tareo_job_id,
                "type": WalletMovementType.USAGE_DEDUCTION,
                "description": f"Consumo tokens TareoJob #{tareo_job_id} ({model_name})",
            }
            if hasattr(GeminiWalletLog, "amount_pen"):
                wallet_kwargs["amount_pen"] = -gemini_cost_pen
            if hasattr(GeminiWalletLog, "balance_after_pen"):
                wallet_kwargs["balance_after_pen"] = new_gemini_balance
            if hasattr(GeminiWalletLog, "amount_usd"):
                wallet_kwargs["amount_usd"] = -gemini_cost_usd
            if hasattr(GeminiWalletLog, "balance_after_usd"):
                wallet_kwargs["balance_after_usd"] = new_gemini_balance

            wallet_log = GeminiWalletLog(**wallet_kwargs)
            db.add(wallet_log)

            token_log = TokenLog(
                tareo_job_id=tareo_job_id,
                user_id=user.id,
                company_id=job.company_id,
                pricing_config_id=pricing.id,
                model_name=model_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                gemini_cost_usd=gemini_cost_usd,
                gemini_cost_pen=gemini_cost_pen,
                user_charged_pen=user_charged_pen,
            )
            db.add(token_log)

            job.total_gemini_cost_pen = _round_ledger(
                Decimal(str(job.total_gemini_cost_pen or Decimal("0"))) + gemini_cost_pen
            )
            job.total_user_charged_pen = _round_pen(
                Decimal(str(job.total_user_charged_pen or Decimal("0"))) + user_charged_pen
            )

            db.flush()

            return {
                "token_log_id": token_log.id,
                "tareo_job_id": tareo_job_id,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "gemini_cost_usd": gemini_cost_usd,
                "gemini_cost_pen": gemini_cost_pen,
                "user_charged_pen": user_charged_pen,
                "user_balance_pen": new_user_balance,
                "gemini_wallet_balance_pen": new_gemini_balance,
                "low_balance_alert": new_user_balance <= LOW_BALANCE_THRESHOLD_PEN,
            }