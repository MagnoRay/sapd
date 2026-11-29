from decimal import Decimal

import streamlit as st
from sqlalchemy import desc, select

from backend.db.db import SessionLocal
from backend.db.models import Company, TareoJob
from frontend.session_state import refrescar_usuario_sesion


def _render_datos_empresa_ruc(usuario: dict) -> None:
    company_id = usuario.get("company_id")
    if not company_id:
        return

    with SessionLocal() as db:
        empresa = db.scalar(select(Company).where(Company.id == company_id))

    if not empresa:
        return

    ruc_actual = getattr(empresa, "ruc", "") or ""
    nombre_emp_actual = getattr(empresa, "name", "") or ""

    with st.expander("🏢 Datos de Empresa y RUC", expanded=not bool(ruc_actual.strip())):
        if not ruc_actual.strip():
            st.info("Completa el **RUC** de tu empresa para tener tu cuenta lista.")

        with st.form("form_actualizar_ruc_usuario"):
            ruc_in = st.text_input("RUC (11 dígitos)", value=ruc_actual, max_chars=11, placeholder="20123456789")
            nombre_emp_in = st.text_input("Nombre / Razón Social", value=nombre_emp_actual)
            guardar = st.form_submit_button("Guardar datos de empresa", type="primary")

        if guardar:
            ruc_limpio = "".join(ch for ch in (ruc_in or "").strip() if ch.isdigit())
            if len(ruc_limpio) != 11:
                st.error("El RUC debe tener exactamente 11 dígitos numéricos.")
                return

            with SessionLocal() as db:
                with db.begin():
                    emp_db = db.scalar(select(Company).where(Company.id == company_id))
                    if emp_db:
                        if hasattr(emp_db, "ruc"):
                            emp_db.ruc = ruc_limpio
                        if hasattr(emp_db, "name") and nombre_emp_in.strip():
                            emp_db.name = nombre_emp_in.strip()

            refrescar_usuario_sesion()
            st.success("Datos de empresa y RUC actualizados correctamente.")
            st.rerun()


def render_dashboard(usuario: dict) -> None:
    with SessionLocal() as db:
        jobs_usuario = db.scalars(
            select(TareoJob).where(TareoJob.user_id == usuario["user_id"]).order_by(desc(TareoJob.id)).limit(10)
        ).all()

    c1, c2, c3 = st.columns(3)
    c1.metric("Saldo Disponible (PEN)", f"S/ {usuario['balance_pen']:.2f}")
    c2.metric("Partes Procesados", len(jobs_usuario))
    c3.metric("Rol Activo", usuario["role"])

    _render_datos_empresa_ruc(usuario)

    st.markdown("### Últimos Partes Diarios Procesados")
    if not jobs_usuario:
        st.info("Aún no has procesado partes diarios. Ve a **Horas Hombre** para subir tu primer PDF o imagen.")
        return

    st.dataframe(
        [
            {
                "ID Job": j.id,
                "Archivo": j.file_name,
                "Estado": getattr(j.status, "value", str(j.status)),
                "Costo Usuario (PEN)": f"S/ {Decimal(str(getattr(j, 'total_user_charged_pen', 0) or 0)):.2f}",
            }
            for j in jobs_usuario
        ],
        use_container_width=True,
    )