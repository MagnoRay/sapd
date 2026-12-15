import io
from decimal import Decimal

import openpyxl
import streamlit as st
from sqlalchemy import select

from backend.db.db import SessionLocal
from backend.db.models import User


def obtener_iniciales(nombre: str) -> str:
    partes = [p[0].upper() for p in (nombre or "").strip().split() if p]
    if len(partes) >= 2:
        return f"{partes[0]}{partes[1]}"
    return partes[0] if partes else "US"


def iniciar_sesion_usuario(gmail_email: str, google_sub: str, full_name: str) -> dict:
    from backend.services.auth_service import login_or_register_user

    auth = login_or_register_user(
        gmail_email=gmail_email,
        google_sub=google_sub,
        full_name=full_name,
    )
    st.session_state.update(auth)
    return refrescar_usuario_sesion() or auth


def _sincronizar_desde_st_user() -> str | None:
    """Si Streamlit ya autenticó con OIDC (st.user.is_logged_in), registra/carga el usuario en sesión."""
    if not hasattr(st, "user") or not getattr(st.user, "is_logged_in", False):
        return st.session_state.get("user_id")

    google_email = (getattr(st.user, "email", "") or "").strip()
    google_name = (getattr(st.user, "name", "") or "").strip()
    google_sub = (getattr(st.user, "sub", "") or "").strip()

    # Respaldo si el ID token de Auth0 no expuso 'email' en la raíz de st.user
    if not google_email:
        raw_user = getattr(st.user, "to_dict", lambda: {})() if hasattr(st.user, "to_dict") else {}
        if isinstance(raw_user, dict):
            google_email = (
                raw_user.get("email")
                or raw_user.get("preferred_username")
                or raw_user.get("name")
                or ""
            ).strip()
            google_name = (raw_user.get("name") or google_name).strip()
            google_sub = (raw_user.get("sub") or google_sub).strip()

    if not google_sub and google_email:
        google_sub = google_email

    if not google_email and google_sub:
        google_email = f"{google_sub}@auth0.local"

    if not google_email:
        return st.session_state.get("user_id")

    actual_email = (st.session_state.get("gmail_email") or "").strip()
    actual_user_id = st.session_state.get("user_id")

    if not actual_user_id or actual_email.lower() != google_email.lower():
        from backend.services.auth_service import login_or_register_user

        auth = login_or_register_user(
            gmail_email=google_email,
            google_sub=google_sub or google_email,
            full_name=google_name or google_email,
        )
        st.session_state.update(auth)

    return st.session_state.get("user_id")


def refrescar_usuario_sesion() -> dict | None:
    user_id = _sincronizar_desde_st_user()
    if not user_id:
        return None

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.id == user_id))
        if not user:
            return None
        role_val = getattr(user.role, "value", str(user.role)) if getattr(user, "role", None) else "USER"
        datos = {
            "user_id": user.id,
            "company_id": user.company_id,
            "company_name": st.session_state.get("company_name", ""),
            "gmail_email": user.gmail_email,
            "full_name": user.full_name or user.gmail_email,
            "role": str(role_val).upper(),
            "balance_pen": Decimal(str(getattr(user, "balance_pen", Decimal("0.00")) or "0.00")),
        }
        st.session_state.update(datos)
        return datos


def cerrar_sesion_usuario() -> None:
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    if hasattr(st, "logout"):
        try:
            st.logout()
        except Exception:
            pass


def leer_filas_desde_excel_bytes(excel_bytes: bytes) -> list[dict]:
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes), data_only=True)
    ws = wb.active
    filas_iter = list(ws.iter_rows(values_only=True))
    wb.close()
    if len(filas_iter) <= 1:
        return []
    headers = [str(h or "").strip() for h in filas_iter[0]]
    return [
        {headers[i]: row[i] for i in range(min(len(headers), len(row)))}
        for row in filas_iter[1:]
    ]


def combinar_excels_bytes(lista_excel_bytes: list[bytes]) -> bytes:
    if len(lista_excel_bytes) == 1:
        return lista_excel_bytes[0]

    wb_out = openpyxl.Workbook()
    ws_out = wb_out.active
    ws_out.title = "Control_Asistencia"
    cabecera_agregada = False

    for b in lista_excel_bytes:
        wb_in = openpyxl.load_workbook(io.BytesIO(b), data_only=True)
        ws_in = wb_in.active
        for idx, row in enumerate(ws_in.iter_rows(values_only=True)):
            if idx == 0:
                if not cabecera_agregada:
                    ws_out.append(list(row))
                    cabecera_agregada = True
            else:
                ws_out.append(list(row))
        wb_in.close()

    ws_out.auto_filter.ref = ws_out.dimensions
    buf = io.BytesIO()
    wb_out.save(buf)
    wb_out.close()
    buf.seek(0)
    return buf.getvalue()