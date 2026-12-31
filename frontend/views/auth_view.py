
import streamlit as st

from frontend.session_state import iniciar_sesion_usuario


def render_login_registro() -> None:

    col_izq, col_centro, col_der = st.columns([1, 2, 1])

    with col_centro:

        st.markdown("## 👷‍♂️ Bienvenido a SAPD")

        st.caption(
            "Inicia sesión o regístrate con tu cuenta de Google "
            "(Gmail) para acceder a tu cuenta."
        )

        # Verificar autenticación nativa de Streamlit
        if not st.user.is_logged_in:

            st.button(
                "🔐 Iniciar sesión con Google",
                type="primary",
                use_container_width=True,
                on_click=st.login,
            )

            return

        # Recuperar información del usuario autenticado
        google_email = getattr(st.user, "email", "") or ""
        google_name = getattr(st.user, "name", "") or ""
        google_sub = getattr(st.user, "sub", "") or google_email

        if not google_email:
            st.error(
                "Auth0 no devolvió el correo electrónico. "
                "Verifica los permisos de email en la conexión Google."
            )
            return

        # Registrar usuario en SAPD
        iniciar_sesion_usuario(
            gmail_email=google_email,
            google_sub=google_sub,
            full_name=google_name or google_email,
        )

        st.rerun()

