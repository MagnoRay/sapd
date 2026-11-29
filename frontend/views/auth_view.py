import importlib.util
import streamlit as st

from frontend.session_state import iniciar_sesion_usuario


def _auth_oidc_listo() -> bool:
    """Verifica si Authlib y la configuración [auth] (Auth0 / Google OIDC) están presentes."""
    if importlib.util.find_spec("authlib") is None:
        return False
    try:
        return "auth" in st.secrets and hasattr(st, "login")
    except Exception:
        return False


def render_login_registro() -> None:
    col_izq, col_centro, col_der = st.columns([1, 2, 1])
    with col_centro:
        st.markdown("## 👷‍♂️ Bienvenido a SAPD")
        st.caption("Inicia sesión o regístrate con tu cuenta de Google (Gmail) para acceder a tu cuenta.")

        # 1. Si el usuario ya regresó autenticado desde Auth0 / Google OIDC
        if _auth_oidc_listo() and hasattr(st, "user") and getattr(st.user, "is_logged_in", False):
            google_email = getattr(st.user, "email", "") or ""
            google_name = getattr(st.user, "name", "") or ""
            google_sub = getattr(st.user, "sub", "") or google_email
            if google_email:
                iniciar_sesion_usuario(
                    gmail_email=google_email,
                    google_sub=google_sub,
                    full_name=google_name or google_email,
                )
                st.rerun()

        # 2. Botón directo a Google / Auth0 (sin abrir formularios simulados)
        if st.button("🔐 Iniciar sesión con Google", type="primary", use_container_width=True):
            if _auth_oidc_listo():
                st.login()
            else:
                st.error(
                    "Falta configurar Auth0 / OIDC en `.streamlit/secrets.toml` (sección `[auth]`) "
                    "o instalar `authlib` para redirigir al login real de Google."
                )