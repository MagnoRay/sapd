import io
import time
from PIL import Image
from google import genai
from google.genai import types
from pathlib import Path
import sys
from sqlalchemy import select

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Importar la configuración que ya lee st.secrets en Streamlit Cloud y .env en local
from backend.config.settings import GEMINI_API_KEY, MODEL_NAME
from backend.config.esquemas_pydantic import ParteDiarioPaginaEsquema


def obtener_cliente_genai():
    """Inicializa el cliente de Gemini utilizando la API Key provista por settings.py."""
    if not GEMINI_API_KEY:
        raise ValueError(
            "No se encontró la clave de API (GEMINI_API_KEY). "
            "Asegúrate de haberla configurado en los Secrets de Streamlit Cloud o en el archivo .env local."
        )
    return genai.Client(api_key=GEMINI_API_KEY)


def _resolver_prompt_empresa(
    *,
    company_id: int | None = None,
    prompt_template: str | None = None,
    default_prompt: str,
) -> str:
    """Resuelve el prompt priorizando override, luego BD por company_id y finalmente el prompt original."""
    if prompt_template and prompt_template.strip():
        return prompt_template

    if company_id is not None:
        try:
            from backend.db.db import SessionLocal
            from backend.db.models import Company

            with SessionLocal() as db:
                company = db.scalar(select(Company).where(Company.id == company_id))
                if company is not None:
                    db_prompt = getattr(company, "prompt_template", None)
                    if db_prompt and db_prompt.strip():
                        return db_prompt
        except Exception:
            pass

    return default_prompt


def _registrar_uso_respuesta(response, usage_out: dict | None) -> None:
    """Rellena usage_out con los tokens reportados por Gemini si el caller lo solicitó."""
    if usage_out is None:
        return

    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return

    prompt_tokens = getattr(meta, "prompt_token_count", 0) or 0
    candidates_tokens = getattr(meta, "candidates_token_count", 0) or 0
    total_tokens = getattr(meta, "total_token_count", 0) or (prompt_tokens + candidates_tokens)

    usage_out.clear()
    usage_out.update(
        {
            "input_tokens": prompt_tokens,
            "output_tokens": candidates_tokens,
            "total_tokens": total_tokens,
            "prompt_token_count": prompt_tokens,
            "candidates_token_count": candidates_tokens,
            "total_token_count": total_tokens,
        }
    )


def procesar_pagina_parte_diario(
    imagen_pil: Image.Image,
    nombre_archivo: str = "Página",
    intentos_max: int = 3,
    *,
    company_id: int | None = None,
    prompt_template: str | None = None,
    model_override: str | None = None,
    _usage_out: dict | None = None,
):
    """
    Procesa una sola página (imagen) con Gemini y la estructura según ParteDiarioPaginaEsquema.
    Aplica reintentos si ocurren errores de cuota (429), servidores ocupados (503) o truncamiento de respuesta.
    """
    client = obtener_cliente_genai()

    # PROMPT ACTUALIZADO: Instrucción estricta para desglosar múltiples fases y horas por trabajador
    prompt_base = """
    Analiza la imagen adjunta correspondiente a un Parte Diario de Asistencia de personal de construcción.
    
    INSTRUCCIÓN CRÍTICA DE EXTRACCIÓN CONDICIONAL (SOLO FASES CON HORAS > 0):
1. **TABLA SUPERIOR (ACTIVIDADES Y FASES):** Identifica la lista de trabajos arriba a la izquierda. Cada Actividad tiene un número ordenado (1, 2, 3, 4), un Código de Fase exacto (ej. 'NU CA 100', 'CONS 280', 'ADIC 416') y una Descripción textual.
2. **MATRIZ INFERIOR (CONTROL DE HORAS POR FASE):** En la tabla de trabajadores, las columnas de horas están numeradas de izquierda a derecha:
  - Fase 01 = Corresponde exclusivamente a la Actividad 1.
  - Fase 02 = Corresponde exclusivamente a la Actividad 2.
  - Fase 03 = Corresponde exclusivamente a la Actividad 3.
  - Fase 04 = Corresponde exclusivamente a la Actividad 4.
3. **REGLA DE FILTRADO ESTRICTO (¡MUY IMPORTANTE!):** 
  - **SOLO** debes generar un registro (una fila en la lista) si el trabajador tiene **horas mayores a cero (> 0)** en esa columna de fase específica.
  - Si una fase está vacía o tiene 0 horas para ese trabajador, **NO LA GENERES**.
  - Por ejemplo, si un trabajador solo laboró en la *Fase 04*, debes generar **únicamente 1 registro** que contenga el código de fase y la descripción exacta que le pertenece a la **Actividad 4**. No agregues filas de las otras fases si no tienen horas.
4. **LECTURA ESTRICTA DE DNI Y ESTADOS:**
  - Extrae los números del DNI tal como figuran impresos en el documento físico. 
  - Si el DNI tiene menos de 8 dígitos (por error humano de llenado en obra), extráelo exactamente tal cual, **bajo ninguna circunstancia inventes ni agregues ceros a la izquierda**.
  - Si detectas que un DNI está incompleto o ilegible, coloca obligatoriamente en el campo **estado**: 'REVISAR' y en **observaciones**: 'DNI incompleto en origen'. Si tiene sus 8 dígitos correctos, asigna 'OK'.
5. Extrae con absoluta precisión la fecha, turno, proyecto, sector, frente, jefe de grupo, DNI del trabajador, nombres, cargo, horas de ingreso, salida, H.N., 60%, 100% y total de horas.
    """

    prompt = _resolver_prompt_empresa(
        company_id=company_id,
        prompt_template=prompt_template,
        default_prompt=prompt_base,
    )
    modelo_activo = (model_override or MODEL_NAME).strip() or MODEL_NAME

    for intento in range(1, intentos_max + 1):
        try:
            # Convertir imagen PIL a Bytes
            buffer = io.BytesIO()
            imagen_pil.save(buffer, format="JPEG", quality=85)
            bytes_imagen = buffer.getvalue()

            # Configuración de respuesta estructurada en formato JSON
            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ParteDiarioPaginaEsquema,
                temperature=0.1
            )

            response = client.models.generate_content(
                model=modelo_activo,
                contents=[
                    types.Part.from_bytes(data=bytes_imagen, mime_type="image/jpeg"),
                    prompt
                ],
                config=config
            )

            _registrar_uso_respuesta(response, _usage_out)

            # Validar y deserializar usando Pydantic
            if response.text:
                return ParteDiarioPaginaEsquema.model_validate_json(response.text)
            else:
                raise ValueError("La respuesta de la IA llegó vacía.")

        except Exception as e:
            mensaje_error = str(e)
            # Manejo de cuota (429) o servidores ocupados (503 / UNAVAILABLE) con reintento automático
            if "429" in mensaje_error or "RESOURCE_EXHAUSTED" in mensaje_error or "503" in mensaje_error or "UNAVAILABLE" in mensaje_error:
                if intento < intentos_max:
                    time.sleep(6 * intento)
                    continue
            if intento == intentos_max:
                raise RuntimeError(f"Error procesando {nombre_archivo}: {mensaje_error}")