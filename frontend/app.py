import os
import sys
from pathlib import Path

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from frontend.session_state import (
    cerrar_sesion_usuario,
    obtener_iniciales,
    refrescar_usuario_sesion,
)
from frontend.views import (
    render_configuracion_admin,
    render_dashboard,
    render_gasto,
    render_horas_hombre,
    render_login_registro,
)

st.set_page_config(
    page_title="Control de Asistencia - Régimen C. Civil",
    page_icon="👷‍♂️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def cargar_assets_interfaz() -> None:
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    css_path = os.path.join(base_dir, "frontend", "assets", "css", "custom.css")
    js_path = os.path.join(base_dir, "frontend", "assets", "js", "custom.js")

    if os.path.exists(css_path):
        with open(css_path, "r", encoding="utf-8") as f:
            st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

    if os.path.exists(js_path):
        with open(js_path, "r", encoding="utf-8") as f:
            st.components.v1.html(f"<script>{f.read()}</script>", height=0)


def render_fixed_shell(usuario: dict | None = None) -> None:
    nombre_mostrar = (usuario or {}).get("full_name") or "Invitado"
    iniciales = obtener_iniciales(nombre_mostrar)
    saldo = (usuario or {}).get("balance_pen")
    saldo_txt = f"S/ {saldo:.2f}" if saldo is not None else ""

    st.markdown(
        f"""
        <div class="adminlte-navbar">
            <div style="display: flex; align-items: center; gap: 16px;">
                <span style="font-size: 1.2rem; cursor: pointer; color: #495057;" onclick="window.parent.toggleAdminLTESidebar()">☰</span>
                <span style="color: #495057; font-size: 1rem; cursor: pointer;">📱 Live preview</span>
                <div style="position: relative; display: flex; align-items: center;">
                    <span style="position: absolute; left: 12px; top: 50%; transform: translateY(-50%); color: #6c757d; font-size: 1.4rem;">⌕</span>
                    <input type="text" style="background: #f4f6f9; border: 1px solid #ced4da; padding: 6px 12px 6px 32px; border-radius: 20px; font-size: 0.85rem; width: 220px; outline: none;" placeholder="Documentation">
                </div>
            </div>
            <div style="display: flex; align-items: center; gap: 14px;">
                <span style="font-weight: 600; font-size: 0.82rem; color: #1b5e20;">{saldo_txt}</span>
                <span style="cursor: pointer; color: #6c757d; font-size: 1.3rem;">🗩</span>
                <span style="cursor: pointer; color: #6c757d; font-size: 1.3rem;">✉</span>
                <span style="cursor: pointer; color: #6c757d; font-size: 1.3rem;">☀</span>
                <span style="cursor: pointer; color: #6c757d; font-size: 1.3rem;">⛶</span>
                <div style="display: flex; align-items: center; gap: 8px; background: #f8f9fa; padding: 4px 12px; border-radius: 20px; border: 1px solid #e9ecef;">
                    <div style="background: #4b545c; color: #fff; border-radius: 50%; width: 26px; height: 26px; display: flex; align-items: center; justify-content: center; font-size: 0.8rem; font-weight: bold;">{iniciales}</div>
                    <span style="font-weight: 500; font-size: 0.85rem; color: #343a40;">{nombre_mostrar}</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="adminlte-footer">
            <div>
                <strong>Copyright &copy; 2026-2026 <a href="" target="_blank">Sapd</a>.</strong> Todos los derechos reservados.
            </div>
            <div>
                Todo lo que quieras
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar(usuario: dict | None, opciones_base: list[tuple[str, str, str]]) -> None:
    with st.sidebar:
        st.markdown(
            """
            <div style="display: flex; align-items: center; justify-content: center; gap: 10px; padding: 5px 0 15px 0; border-bottom: 1px solid #4b545c; margin-bottom: 15px;">
                <div style="background: #ffffff; color: #212529; border-radius: 50%; width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; font-weight: bold; font-size: 1.5rem;">S</div>
                <strong style="font-size: 1.3rem; color: #ffffff; letter-spacing: 1px;">APD</strong>
            </div>
            """,
            unsafe_allow_html=True,
        )

        filtro = st.text_input(
            "Filter menu...",
            key="filter_menu_input",
            label_visibility="collapsed",
            placeholder="Filtro menu...",
        ).strip().lower()

        opciones_visibles = [op for op in opciones_base if not filtro or filtro in op[1].lower()]

        for icono, label, val in opciones_visibles:
            es_activo = st.session_state.get("nav_opcion") == val
            if st.button(
                f"{icono}  {label}",
                key=f"nav_{val}",
                use_container_width=True,
                type="primary" if es_activo else "secondary",
            ):
                st.session_state["nav_opcion"] = val
                st.rerun()

        if usuario:
            st.markdown("---")
            if st.button("🚪 Cerrar sesión", key="btn_logout", use_container_width=True):
                cerrar_sesion_usuario()
                st.rerun()


def _obtener_opciones_por_rol(usuario: dict | None) -> list[tuple[str, str, str]]:
    if not usuario:
        return [("🔐", "Iniciar sesión", "Iniciar sesión")]
    if usuario.get("role") == "ADMIN":
        return [
            ("📊", "Dashboard", "Dashboard"),
            ("👷‍♂️", "Horas Hombre", "Horas Hombre"),
            ("🚜", "Horas Maquina", "Horas Maquina"),
            ("💰", "Gasto", "Gasto"),
            ("⚙️", "Configuración", "Configuración"),
            ("📖", "Documentacion", "Documentacion"),
        ]
    return [
        ("📊", "Dashboard", "Dashboard"),
        ("👷‍♂️", "Horas Hombre", "Horas Hombre"),
        ("💰", "Gasto", "Gasto"),
    ]


def main() -> None:
    cargar_assets_interfaz()

    usuario = refrescar_usuario_sesion()
    opciones_base = _obtener_opciones_por_rol(usuario)
    valores_permitidos = [val for _, _, val in opciones_base]

    if not usuario:
        st.session_state["nav_opcion"] = "Iniciar sesión"
    elif st.session_state.get("nav_opcion") not in valores_permitidos:
        st.session_state["nav_opcion"] = "Dashboard"

    opcion = st.session_state["nav_opcion"]
    ruta_migas = "Iniciar sesión" if not usuario else opcion

    render_fixed_shell(usuario)
    render_sidebar(usuario, opciones_base)

    st.markdown('<div class="main-content-area"><div class="main-content-wrapper">', unsafe_allow_html=True)

    st.markdown(
        f"""
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
            <h2 style="margin: 0; font-weight: 400; color: #343a40; font-size: 1.5rem;">{opcion}</h2>
            <span style="color: #6c757d; font-size: 0.85rem;">Home / {ruta_migas}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not usuario:
        render_login_registro()
    elif opcion == "Dashboard":
        render_dashboard(usuario)
    elif opcion == "Horas Hombre":
        render_horas_hombre(usuario)
    elif opcion == "Gasto":
        render_gasto(usuario)
    elif opcion == "Configuración" and usuario.get("role") == "ADMIN":
        render_configuracion_admin(usuario)
    else:
        st.info(f"Módulo **{opcion}** en desarrollo.")

    st.markdown("</div></div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()