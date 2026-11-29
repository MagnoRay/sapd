from decimal import Decimal

import streamlit as st
from sqlalchemy import desc, select

from backend.db.db import SessionLocal
from backend.db.models import Company, GeminiWalletLog, PricingConfig


def render_configuracion_admin(usuario: dict) -> None:
    if usuario["role"] != "ADMIN":
        st.error("Acceso restringido a administradores.")
        return

    with SessionLocal() as db:
        wallet_ultimo = db.scalar(select(GeminiWalletLog).order_by(desc(GeminiWalletLog.id)))
        configs = db.scalars(select(PricingConfig).order_by(desc(PricingConfig.id))).all()
        empresa = db.scalar(select(Company).where(Company.id == usuario["company_id"]))

    saldo_gemini = Decimal(str(wallet_ultimo.balance_after_pen)) if wallet_ultimo else Decimal("0.00")
    st.metric("Billetera Global Gemini (PEN)", f"S/ {saldo_gemini:.4f}")

    st.subheader("Tarifas y Modelos (PricingConfig)")
    if configs:
        st.dataframe(
            [
                {
                    "ID": c.id,
                    "Modelo": c.model_name,
                    "Activo": c.is_active,
                    "Gemini In USD/1M": str(c.gemini_in_usd_1m),
                    "Gemini Out USD/1M": str(c.gemini_out_usd_1m),
                    "Usuario In PEN/1k": str(c.user_in_pen_1k),
                    "Usuario Out PEN/1k": str(c.user_out_pen_1k),
                    "T.C.": str(c.exchange_rate),
                }
                for c in configs
            ],
            use_container_width=True,
        )

    if empresa and hasattr(empresa, "prompt_template"):
        st.subheader(f"Prompt Personalizado — {getattr(empresa, 'name', 'Empresa')}")
        nuevo_prompt = st.text_area(
            "Plantilla de instrucciones IA para esta empresa",
            value=empresa.prompt_template or "",
            height=220,
        )
        if st.button("💾 Guardar Prompt de Empresa", type="primary"):
            with SessionLocal() as db:
                with db.begin():
                    emp_db = db.scalar(select(Company).where(Company.id == empresa.id))
                    if emp_db:
                        emp_db.prompt_template = nuevo_prompt
            st.success("Prompt actualizado correctamente.")