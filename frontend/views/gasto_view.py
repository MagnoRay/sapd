from decimal import Decimal

import streamlit as st
from sqlalchemy import desc, select

from backend.db.db import SessionLocal
from backend.db.models import TareoJob, TokenLog, Transaction


def render_gasto(usuario: dict) -> None:
    user_id = usuario["user_id"]
    with SessionLocal() as db:
        logs = db.scalars(
            select(TokenLog)
            .join(TareoJob, TokenLog.tareo_job_id == TareoJob.id)
            .where(TareoJob.user_id == user_id)
            .order_by(desc(TokenLog.id))
            .limit(30)
        ).all()
        txs = db.scalars(
            select(Transaction).where(Transaction.user_id == user_id).order_by(desc(Transaction.id)).limit(30)
        ).all()

    c1, c2 = st.columns(2)
    c1.metric("Saldo Actual (PEN)", f"S/ {usuario['balance_pen']:.2f}")
    c2.metric("Procesamientos Facturados", len(logs))

    st.subheader("Detalle de Consumo por Parte Diario")
    if not logs:
        st.info("No tienes consumos registrados todavía.")
    else:
        st.dataframe(
            [
                {
                    "ID Log": lg.id,
                    "Job ID": lg.tareo_job_id,
                    "Modelo": lg.model_name,
                    "Tokens Entrada": lg.input_tokens,
                    "Tokens Salida": lg.output_tokens,
                    "Cobrado (PEN)": f"S/ {Decimal(str(lg.user_charged_pen)):.2f}",
                }
                for lg in logs
            ],
            use_container_width=True,
        )

    st.subheader("Historial de Movimientos / Recargas")
    if not txs:
        st.info("No hay movimientos registrados.")
    else:
        st.dataframe(
            [
                {
                    "ID": t.id,
                    "Tipo": getattr(t.type, "value", str(t.type)) if getattr(t, "type", None) else "",
                    "Monto (PEN)": f"S/ {Decimal(str(t.amount_pen)):.2f}",
                    "Descripción": getattr(t, "description", ""),
                }
                for t in txs
            ],
            use_container_width=True,
        )