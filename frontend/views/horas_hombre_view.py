from decimal import Decimal

import streamlit as st

from backend.config.settings import MODEL_NAME
from backend.db.db import SessionLocal
from backend.db.models import TareoJob
from backend.services.tareo_service import ejecutar_job_tareo
from frontend.session_state import (
    combinar_excels_bytes,
    leer_filas_desde_excel_bytes,
    refrescar_usuario_sesion,
)


def render_horas_hombre(usuario: dict) -> None:
    st.title("👷‍♂️ Sistema Automatizado de Partes Diarios - Régimen C. Civil")
    st.markdown(
        """
        Sube los archivos PDF o imágenes de los Partes Diarios. El sistema extraerá de forma continua y segura los datos de cada página, consolidando **todos los trabajadores en un único Excel plano de 20 columnas**.
        """
    )

    if usuario["balance_pen"] <= Decimal("0.00"):
        st.warning("⚠️ Tu saldo es S/ 0.00. Recarga saldo antes de procesar nuevos documentos.")

    archivos_subidos = st.file_uploader(
        "Selecciona los archivos PDF o Imágenes",
        type=["pdf", "png", "jpg", "jpeg"],
        accept_multiple_files=True,
    )

    if archivos_subidos:
        st.success(f"Se han cargado {len(archivos_subidos)} archivo(s).")

        if st.button("🚀 Procesar Documentos con IA", type="primary"):
            barra = st.progress(0)
            excels_generados: list[bytes] = []
            filas_preview: list[dict] = []
            total_archivos = len(archivos_subidos)

            for idx, archivo in enumerate(archivos_subidos):
                st.write(f"Procesando con IA y liquidando: **{archivo.name}**...")
                created_job_id = None
                try:
                    archivo_bytes = archivo.read()
                    with SessionLocal() as db:
                        with db.begin():
                            col = TareoJob.__table__.c.status
                            st_ini = col.type.enums[0] if getattr(col.type, "enums", None) else "QUEUED"
                            job = TareoJob(
                                user_id=usuario["user_id"],
                                company_id=usuario["company_id"],
                                file_name=archivo.name,
                                status=st_ini,
                            )
                            db.add(job)
                            db.flush()
                            created_job_id = job.id

                    res = ejecutar_job_tareo(
                        job_id=created_job_id,
                        user_id=usuario["user_id"],
                        company_id=usuario["company_id"],
                        file_name=archivo.name,
                        file_bytes=archivo_bytes,
                        model_name=MODEL_NAME,
                    )

                    excels_generados.append(res["excel_bytes"])
                    filas_preview.extend(leer_filas_desde_excel_bytes(res["excel_bytes"]))
                    cobro = res["billing"].get("user_charged_pen", Decimal("0.00"))
                    st.success(
                        f"✅ **{archivo.name}** completado: {res['pages']} pág(s), "
                        f"{res['records_count']} registro(s) | Cobro: S/ {cobro:.2f}"
                    )
                except Exception as e:
                    st.error(f"❌ Error en **{archivo.name}**: {str(e)}")

                barra.progress((idx + 1) / total_archivos)

            if excels_generados:
                st.session_state["excel_consolidado_bytes"] = combinar_excels_bytes(excels_generados)
                st.session_state["filas_consolidado_preview"] = filas_preview
                refrescar_usuario_sesion()
                st.success(f"¡Procesamiento completo! Se consolidaron {len(filas_preview)} filas de asistencia.")

    if st.session_state.get("excel_consolidado_bytes"):
        filas_prev = st.session_state.get("filas_consolidado_preview", [])
        st.markdown("---")
        st.header(f"📊 Vista Previa de Asistencia ({len(filas_prev)} Registros)")

        if filas_prev:
            st.dataframe(filas_prev, use_container_width=True)

        st.download_button(
            label=f"📥 Descargar Excel Consolidado ({len(filas_prev)} filas)",
            data=st.session_state["excel_consolidado_bytes"],
            file_name=f"Control_Asistencia_U{usuario['user_id']}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )