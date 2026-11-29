from decimal import Decimal
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.config.settings import MODEL_NAME
from backend.db.db import SessionLocal
from backend.db.models import TareoJob
from backend.services.convertidor_pdf import cargar_imagen_directa, convertir_pdf_a_imagenes
from backend.services.gestor_excel import generar_excel_asistencia
from backend.services.ia_vision_engine import procesar_pagina_parte_diario
from backend.services.pricing_billing import (
    get_company_prompt_and_pricing,
    settle_tareo_usage_atomic,
    validate_pre_processing_balance,
)

logger = logging.getLogger(__name__)

EXTENSIONES_IMAGEN = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def _estado_job(nombre_preferido: str, fallback_idx: int) -> str:
    col = TareoJob.__table__.c.status
    enums = list(getattr(col.type, "enums", None) or [])
    if nombre_preferido in enums:
        return nombre_preferido
    for candidato in enums:
        if candidato.upper() == nombre_preferido.upper():
            return candidato
    if enums and fallback_idx < len(enums):
        return enums[fallback_idx]
    return nombre_preferido


def _actualizar_estado_job(
    job_id: int,
    estado_objetivo: str,
    fallback_idx: int,
    error_msg: str | None = None,
    total_paginas: int | None = None,
    total_filas: int | None = None,
    excel_bytes: bytes | None = None,
) -> None:
    estado_val = _estado_job(estado_objetivo, fallback_idx)
    with SessionLocal() as db:
        with db.begin():
            job = db.scalar(select(TareoJob).where(TareoJob.id == job_id).with_for_update())
            if not job:
                return
            job.status = estado_val
            if total_paginas is not None and hasattr(job, "total_pages"):
                job.total_pages = total_paginas
            if total_filas is not None and hasattr(job, "total_records"):
                job.total_records = total_filas
            if excel_bytes is not None:
                if hasattr(job, "excel_bytes"):
                    job.excel_bytes = excel_bytes
                elif hasattr(job, "output_bytes"):
                    job.output_bytes = excel_bytes
            if error_msg is not None:
                if hasattr(job, "error_message"):
                    job.error_message = error_msg[:1000]
                elif hasattr(job, "error_detail"):
                    job.error_detail = error_msg[:1000]


def _guardar_costos_job(job_id: int, liquidacion: dict[str, Any]) -> None:
    with SessionLocal() as db:
        with db.begin():
            job = db.scalar(select(TareoJob).where(TareoJob.id == job_id).with_for_update())
            if not job:
                return
            if hasattr(job, "total_gemini_cost_pen"):
                job.total_gemini_cost_pen = Decimal(str(liquidacion.get("gemini_cost_pen", "0")))
            if hasattr(job, "total_user_charged_pen"):
                job.total_user_charged_pen = Decimal(str(liquidacion.get("user_charged_pen", "0")))
            if hasattr(job, "input_tokens"):
                job.input_tokens = int(liquidacion.get("input_tokens", 0))
            if hasattr(job, "output_tokens"):
                job.output_tokens = int(liquidacion.get("output_tokens", 0))


def ejecutar_job_tareo(
    job_id: int,
    user_id: int,
    company_id: int,
    file_name: str,
    file_bytes: bytes,
    model_name: str | None = None,
    pdf_scale: float = 3.0,
) -> dict[str, Any]:
    """
    Orquesta el procesamiento completo de un TareoJob:
    validación de saldo -> configuración -> PDF/imagen a PIL -> IA visión -> Excel en memoria ->
    liquidación atómica en PEN -> cierre de estado del job.
    """
    modelo_solicitado = (model_name or MODEL_NAME).strip()
    _actualizar_estado_job(job_id=job_id, estado_objetivo="PROCESSING", fallback_idx=1)

    imagenes: list[Any] = []
    try:
        # 1. Saldo previo y configuración activa de la empresa
        validate_pre_processing_balance(user_id=user_id)
        cfg = get_company_prompt_and_pricing(
            company_id=company_id,
            model_name=modelo_solicitado,
        )

        # 2. Convertir PDF o cargar imagen directa en memoria
        ext = Path(file_name).suffix.lower()
        if ext == ".pdf":
            imagenes = convertir_pdf_a_imagenes(file_bytes, scale=pdf_scale)
        elif ext in EXTENSIONES_IMAGEN:
            imagenes = [cargar_imagen_directa(file_bytes)]
        else:
            raise ValueError(f"Formato de archivo no soportado para tareo: '{ext or file_name}'")

        if not imagenes:
            raise ValueError("El archivo no contiene páginas o imágenes procesables.")

        # 3. Procesar cada página con IA y acumular tokens
        todos_los_registros: list[Any] = []
        total_in_tokens = 0
        total_out_tokens = 0
        modelo_usado = cfg.get("model_name") or modelo_solicitado

        for idx, img in enumerate(imagenes, start=1):
            try:
                usage_pagina: dict[str, Any] = {}
                pagina_esquema = procesar_pagina_parte_diario(
                    imagen_pil=img,
                    nombre_archivo=f"{file_name} [Pág. {idx}]",
                    prompt_template=cfg.get("prompt_template"),
                    model_override=modelo_usado,
                    _usage_out=usage_pagina,
                )

                total_in_tokens += int(usage_pagina.get("input_tokens", 0) or 0)
                total_out_tokens += int(usage_pagina.get("output_tokens", 0) or 0)
                if usage_pagina.get("model_name"):
                    modelo_usado = usage_pagina["model_name"]

                for reg in pagina_esquema.registros:
                    reg.pagina = idx
                    todos_los_registros.append(reg)
            finally:
                try:
                    img.close()
                except Exception:
                    pass

        # 4. Generar Excel en memoria
        excel_bytes = generar_excel_asistencia(todos_los_registros)

        # 5. Liquidación atómica de tokens en PEN
        liquidacion = settle_tareo_usage_atomic(
            tareo_job_id=job_id,
            user_id=user_id,
            input_tokens=total_in_tokens,
            output_tokens=total_out_tokens,
            model_name=modelo_usado,
        )
        _guardar_costos_job(job_id=job_id, liquidacion=liquidacion)

        # 6. Marcar job como completado
        _actualizar_estado_job(
            job_id=job_id,
            estado_objetivo="COMPLETED",
            fallback_idx=2,
            total_paginas=len(imagenes),
            total_filas=len(todos_los_registros),
            excel_bytes=excel_bytes,
        )

        return {
            "job_id": job_id,
            "status": _estado_job("COMPLETED", 2),
            "pages": len(imagenes),
            "records_count": len(todos_los_registros),
            "excel_bytes": excel_bytes,
            "billing": liquidacion,
        }

    except Exception as exc:
        logger.exception("Error ejecutando TareoJob %s: %s", job_id, exc)
        _actualizar_estado_job(
            job_id=job_id,
            estado_objetivo="FAILED",
            fallback_idx=3,
            error_msg=str(exc),
        )
        raise