import importlib.util
import secrets
from urllib.parse import urlencode

import requests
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


def _obtener_config_auth0() -> dict | None:
    """Extrae los parámetros de [auth] en .streamlit/secrets.toml para el flujo directo OAuth2."""
    try:
        auth = st.secrets.get("auth", {})
        if not auth:
            return None
        client_id = str(auth.get("client_id", "")).strip()
        client_secret = str(auth.get("client_secret", "")).strip()
        redirect_uri = str(auth.get("redirect_uri", "")).strip()
        metadata_url = str(auth.get("server_metadata_url", "")).strip()
        if not (client_id and client_secret and redirect_uri and metadata_url):
            return None

        if redirect_uri.endswith("/oauth2callback"):
            redirect_uri = redirect_uri[: -len("/oauth2callback")] + "/"

        base_url = metadata_url.replace("/.well-known/openid-configuration", "").rstrip("/")
        return {
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "authorize_url": f"{base_url}/authorize",
            "token_url": f"{base_url}/oauth/token",
            "userinfo_url": f"{base_url}/userinfo",
        }
    except Exception:
        return None


def _procesar_retorno_oauth(cfg: dict) -> None:
    """Intercambia ?code=... con Auth0 y guarda la sesión en st.session_state sin depender de cookies."""
    code = st.query_params.get("code")
    error = st.query_params.get("error")

    if error:
        desc = st.query_params.get("error_description", error)
        st.query_params.clear()
        st.error(f"Error de autenticación con Google/Auth0: {desc}")
        return

    if not code:
        return

    try:
        token_resp = requests.post(
            cfg["token_url"],
            json={
                "grant_type": "authorization_code",
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "code": code,
                "redirect_uri": cfg["redirect_uri"],
            },
            timeout=15,
        )
        token_data = token_resp.json()
        access_token = token_data.get("access_token")

        if not access_token:
            st.query_params.clear()
            st.error(
                f"No se pudo obtener el token de Auth0: "
                f"{token_data.get('error_description', token_data)}"
            )
            return

        user_resp = requests.get(
            cfg["userinfo_url"],
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        perfil = user_resp.json()
        google_email = (perfil.get("email") or "").strip()
        google_name = (perfil.get("name") or google_email).strip()
        google_sub = (perfil.get("sub") or google_email).strip()

        st.query_params.clear()

        if google_email:
            iniciar_sesion_usuario(
                gmail_email=google_email,
                google_sub=google_sub,
                full_name=google_name or google_email,
            )
            st.rerun()
        else:
            st.error("Auth0 no devolvió el correo electrónico del usuario.")
    except Exception as exc:
        st.query_params.clear()
        st.error(f"Error completando el inicio de sesión: {exc}")


def render_login_registro() -> None:
    cfg = _obtener_config_auth0()

    if cfg:
        _procesar_retorno_oauth(cfg)

    col_izq, col_centro, col_der = st.columns([1, 2, 1])
    with col_centro:
        st.markdown("## 👷‍♂️ Bienvenido a SAPD")
        st.caption("Inicia sesión o regístrate con tu cuenta de Google (Gmail) para acceder a tu cuenta.")

        if hasattr(st, "user"):
            st.caption(
                f"Debug OIDC -> is_logged_in: {getattr(st.user, 'is_logged_in', None)} | "
                f"email: {getattr(st.user, 'email', None)} | "
                f"session user_id: {st.session_state.get('user_id')}"
            )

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

        if cfg:
            params = {
                "response_type": "code",
                "client_id": cfg["client_id"],
                "redirect_uri": cfg["redirect_uri"],
                "scope": "openid profile email",
                "connection": "google-oauth2",
                "state": secrets.token_urlsafe(16),
            }
            login_url = f"{cfg['authorize_url']}?{urlencode(params)}"

            st.markdown(
                f"""
                <a href="{login_url}" target="_self" style="
                    display: block;
                    width: 100%;
                    text-align: center;
                    background-color: #ff4b4b;
                    color: #ffffff;
                    padding: 0.55rem 1rem;
                    border-radius: 0.5rem;
                    text-decoration: none;
                    font-weight: 600;
                    box-sizing: border-box;
                ">🔐 Iniciar sesión con Google</a>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.error(
                "Falta configurar Auth0 / OIDC en `.streamlit/secrets.toml` (sección `[auth]`) "
                "para redirigir al login real de Google."
            )