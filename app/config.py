import json
import os
from pathlib import Path


def _load_app_version() -> str:
    pkg_path = Path(__file__).resolve().parent.parent / "package.json"
    try:
        data = json.loads(pkg_path.read_text(encoding="utf-8"))
        ver = str(data.get("version", "")).strip()
        if ver:
            return ver
    except Exception:
        pass
    return "1.0.4"


APP_VERSION = _load_app_version()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
APP_PASSWORD = os.getenv("APP_PASSWORD", "").strip()
SESSION_SECRET = os.getenv("SESSION_SECRET", "").strip()

DB_PATH = Path(os.getenv("DB_PATH", "/app/db/prompt_architect.db"))
UPLOADS_DIR = Path(os.getenv("UPLOADS_DIR", "/app/uploads"))

DEFAULT_GENERATOR_MODEL = os.getenv("DEFAULT_GENERATOR_MODEL", "gemini-3.5-flash-lite").strip()
DEFAULT_AUDITOR_MODEL = os.getenv("DEFAULT_AUDITOR_MODEL", "gemini-3.5-flash-lite").strip()
DEFAULT_GENERATOR_THINKING_BUDGET = int(os.getenv("DEFAULT_GENERATOR_THINKING_BUDGET", "2048"))
DEFAULT_AUDITOR_THINKING_BUDGET = int(os.getenv("DEFAULT_AUDITOR_THINKING_BUDGET", "4096"))

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGES_PER_TURN = 4
MAX_IMAGE_SIDE = 1600
OLDER_TURN_TRUNCATE_CHARS = 2500

GUARDRAILS = [
    {
        "id": "readonly",
        "icon": "🔍",
        "label": "Modo solo lectura / Auditoría",
        "short": "Solo lectura",
        "instruction": "MODO SOLO LECTURA / AUDITORÍA: PROHIBIDO crear, editar o borrar archivos, reiniciar servicios, modificar contenedores o ejecutar comandos de escritura/Git. Limítate a inspeccionar y reportar hallazgos.",
    },
    {
        "id": "local_only",
        "icon": "💻",
        "label": "Solo en local",
        "short": "Solo local",
        "instruction": "SOLO EN LOCAL: PROHIBIDO ejecutar despliegues (Firebase deploy, producción en OMEN, reinicios en producción o cambios remotos). Trabaja exclusivamente en el entorno local hasta revisión.",
    },
    {
        "id": "lock_git",
        "icon": "🔒",
        "label": "Bloquear Git",
        "short": "Sin Git",
        "instruction": "BLOQUEAR GIT: PROHIBIDO ejecutar `git commit`, `git push`, `git tag` o modificar historial/ramas hasta que yo revise los cambios.",
    },
    {
        "id": "no_secrets",
        "icon": "🛡️",
        "label": "Cero secretos en código",
        "short": "Cero secretos",
        "instruction": "CERO SECRETOS EN CÓDIGO: PROHIBIDO hardcodear tokens, API keys, contraseñas o credenciales en el código fuente o archivos versionados. Usa exclusivamente `.env` (ignorado en Git), `secrets.yaml` o `localStorage`.",
    },
    {
        "id": "require_validation",
        "icon": "🧪",
        "label": "Validación técnica obligatoria",
        "short": "Validación real",
        "instruction": "VALIDACIÓN TÉCNICA OBLIGATORIA: Antes de dar la tarea por terminada, ejecuta y muestra la salida real de las validaciones pertinentes (`check_config`, `npm run build`, `tsc`, `PyYAML`, `docker ps`, pruebas HTTP/curl, etc.). No afirmes que funciona sin evidencia.",
    },
    {
        "id": "update_memory",
        "icon": "📝",
        "label": "Actualizar memoria del repo",
        "short": "Memoria repo",
        "instruction": "ACTUALIZAR MEMORIA DEL REPO: Al cerrar el hito, actualiza `ESTADO_PROYECTO.md` (máx. 60-80 líneas) y registra 1 línea concisa del día en `BITACORA_DIARIA.md`.",
    },
]

GUARDRAILS_BY_ID = {g["id"]: g for g in GUARDRAILS}

SUGGESTED_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.5-pro",
]

RETIRED_MODELS = {
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
}

# Tarifas aproximadas en USD por 1M de tokens (<=200K input)
MODEL_PRICING_PER_1M = {
    "gemini-3.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gemini-3.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-3.5-pro": {"input": 1.25, "output": 10.00},
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int, thinking_tokens: int = 0) -> float:
    m = (model or "").lower()
    pricing = None
    for key, val in MODEL_PRICING_PER_1M.items():
        if key in m:
            pricing = val
            break
    if pricing is None:
        pricing = {"input": 1.25, "output": 10.00} if "pro" in m else {"input": 0.30, "output": 2.50}
    total_out = max(0, output_tokens) + max(0, thinking_tokens)
    return round((max(0, input_tokens) * pricing["input"] + total_out * pricing["output"]) / 1_000_000.0, 6)
