import json
import aiosqlite
from pathlib import Path
from app.config import (
    DB_PATH,
    UPLOADS_DIR,
    DEFAULT_GENERATOR_MODEL,
    DEFAULT_AUDITOR_MODEL,
    DEFAULT_GENERATOR_THINKING_BUDGET,
    DEFAULT_AUDITOR_THINKING_BUDGET,
    RETIRED_MODELS,
)

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    stack_summary TEXT NOT NULL DEFAULT '',
    invariants_md TEXT NOT NULL DEFAULT '',
    default_guardrails_json TEXT NOT NULL DEFAULT '[]',
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    title TEXT NOT NULL,
    initial_goal TEXT NOT NULL DEFAULT '',
    active_guardrails_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id INTEGER NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
    turn_number INTEGER NOT NULL,
    phase TEXT NOT NULL CHECK (phase IN ('generate', 'audit')),
    user_input TEXT NOT NULL DEFAULT '',
    guardrails_snapshot_json TEXT NOT NULL DEFAULT '[]',
    generated_prompt TEXT NOT NULL DEFAULT '',
    antigravity_response TEXT NOT NULL DEFAULT '',
    audit_verdict_md TEXT NOT NULL DEFAULT '',
    audit_status TEXT DEFAULT NULL,
    next_prompt TEXT NOT NULL DEFAULT '',
    model_used TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    thinking_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('prompt_context', 'antigravity_result')),
    mime_type TEXT NOT NULL,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    file_path TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_threads_project ON threads(project_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_turns_thread ON turns(thread_id, turn_number ASC);
CREATE INDEX IF NOT EXISTS idx_attachments_turn ON attachments(turn_id);
"""

SEED_PROJECTS = [
    {
        "slug": "domotica",
        "name": "Domotica",
        "description": "Home Assistant en OMEN, kiosko tablet entrada, barra de sonido y nodos ESPHome de pisos.",
        "stack_summary": "Home Assistant (OMEN 192.168.1.39:8123 / assistant.staygandia.es), ESPHome ESP-IDF, HTML/JS único archivo, Python/Node locales en MSI.",
        "invariants_md": (
            "- Separación estricta de inmuebles: Planetas, L'estudi PA/PB, San Antón, Río Tajo, Río Miño y Vivienda principal. JAMÁS mezclar entidades, automatizaciones o webhooks de un piso en otro.\n"
            "- Aire del salón 100% Wi-Fi (`climate.aire_salon`), sin IR Broadlink (`remote.rm_salon`).\n"
            "- Escena 'Salir (Apagar todo)' apaga solo aires y luces explícitas; nunca multimedia ni PCs.\n"
            "- Kiosko tablet versionado como archivo único (`tablet_salmonXX.html`) en `/config/www/` de HA.\n"
            "- Nodos ESP32-C3 remotos sobre ESP-IDF (`common/remote_base.yaml`), `verify_ssl: true`, header `X-Webhook-Token`.\n"
            "- Cero tokens/credenciales hardcodeados en código o extensiones; usar `secrets.yaml` o `config.local.json`.\n"
            "- Validación obligatoria antes de reiniciar HA: `check_config` válido."
        ),
        "default_guardrails": ["no_secrets", "require_validation"],
    },
    {
        "slug": "dashboard-global",
        "name": "Dashboard_Global",
        "description": "Panel web centralizado de proyectos, PM2, Docker, sincronización Git y backups entre MSI y OMEN.",
        "stack_summary": "Node.js + Express 5 + PM2 + simple-git + Frontend estático (`public/`). Puerto 4000 en MSI y OMEN.",
        "invariants_md": (
            "- Corre en puerto 4000 en PC-MSI (`dashboard-msi`) y OMEN (`dashboard-global`).\n"
            "- `POST /api/display/mode` protegido con `X-Api-Key` (`DISPLAY_API_KEY` en `.env` ignorado en Git), `timingSafeEqual`, lista blanca de modos y CORS restringido.\n"
            "- Despliegue: versionado con `scripts/sync_version.js`, push a `main` y `git pull` + restart PM2 en `/mnt/d/03_Trabajo/Dashboard_Global`.\n"
            "- Nunca exponer secretos de `.env` en `public/` ni en respuestas de `/api/config`."
        ),
        "default_guardrails": ["no_secrets", "require_validation", "update_memory"],
    },
    {
        "slug": "vacaciones",
        "name": "Vacaciones",
        "description": "PWA de planificación de viajes con itinerario, mapas, presupuesto, álbum Immich y Guía IA.",
        "stack_summary": "React 19 + TypeScript + Vite 7 + Tailwind CSS v4 + Firebase (`viajes-en-caravana`, `viajes.staygandia.es`).",
        "invariants_md": (
            "- Despliegue oficial: `npm run deploy:prod` (`tsc -b && vite build` + Firebase Hosting `viajes-en-caravana`).\n"
            "- `index.html` y `sw.js` con `no-cache`.\n"
            "- No mezclar proyecto Firebase (`viajes-en-caravana`) con otros proyectos.\n"
            "- Guía IA (`geminiService.ts`, `TravelAssistantDrawer.tsx`) mantiene grounding Places, blindaje de reservas y detector de desvíos GPS/zigzags.\n"
            "- Validar siempre compilación TypeScript (`tsc -b`) y build Vite antes de desplegar."
        ),
        "default_guardrails": ["no_secrets", "require_validation", "update_memory"],
    },
    {
        "slug": "hosteleria-gestion",
        "name": "Hostelería / Gestión",
        "description": "Ecosistema El Raíl y alquileres: GestionRail (BI Ágora), Horarios, Pedidos y Alquileres.",
        "stack_summary": "GestionRail (`--project gestion-rail` + ETL Python OMEN 03:30), Horarios (`--project horarios-rail`), Pedidos y Alquileres (`--project alquiler-pisos-23550`).",
        "invariants_md": (
            "- Verificar SIEMPRE el proyecto Firebase exacto antes de tocar reglas o desplegar:\n"
            "  * `GestionRail` -> `--project gestion-rail`\n"
            "  * `Horarios` -> `--project horarios-rail`\n"
            "  * `Pedidos` y `Alquileres` -> `--project alquiler-pisos-23550`\n"
            "- En `GestionRail`, el ETL diario en OMEN (`etl/sync_agora.py`, cron 03:30) no debe romper integridad contable ni exponer credenciales SSH/Ágora.\n"
            "- No mezclar datos de Garlopan, L'estudi y Cafetería El Raíl.\n"
            "- Validar builds y reglas de Firestore antes de cualquier deploy."
        ),
        "default_guardrails": ["local_only", "no_secrets", "require_validation"],
    },
    {
        "slug": "nuevo-proyecto",
        "name": "Nuevo Proyecto",
        "description": "Plantilla limpia para nuevos repositorios, scripts o microservicios.",
        "stack_summary": "Definir stack y destino de despliegue (MSI / OMEN Docker / Firebase).",
        "invariants_md": (
            "- Secretos exclusivamente en `.env` (ignorado en Git) con `.env.example` documentado.\n"
            "- Verificar puertos libres antes de asignar nuevos servicios en OMEN.\n"
            "- Crear `ESTADO_PROYECTO.md` al iniciar el repositorio."
        ),
        "default_guardrails": ["no_secrets", "require_validation"],
    },
]

DEFAULT_SETTINGS = {
    "generator_model": DEFAULT_GENERATOR_MODEL,
    "auditor_model": DEFAULT_AUDITOR_MODEL,
    "generator_thinking_budget": str(DEFAULT_GENERATOR_THINKING_BUDGET),
    "auditor_thinking_budget": str(DEFAULT_AUDITOR_THINKING_BUDGET),
}


async def get_db() -> aiosqlite.Connection:
    conn = await aiosqlite.connect(str(DB_PATH))
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON;")
    await conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


async def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    conn = await get_db()
    try:
        await conn.executescript(SCHEMA_SQL)

        for key, value in DEFAULT_SETTINGS.items():
            await conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
                (key, value),
            )

        # Migrar modelos retirados en instalaciones existentes
        retired_placeholders = ",".join("?" for _ in RETIRED_MODELS)
        retired_vals = tuple(RETIRED_MODELS)
        await conn.execute(
            f"UPDATE app_settings SET value = ? WHERE key = 'generator_model' AND value IN ({retired_placeholders})",
            (DEFAULT_GENERATOR_MODEL, *retired_vals),
        )
        await conn.execute(
            f"UPDATE app_settings SET value = ? WHERE key = 'auditor_model' AND value IN ({retired_placeholders})",
            (DEFAULT_AUDITOR_MODEL, *retired_vals),
        )

        cursor = await conn.execute("SELECT COUNT(*) AS cnt FROM projects")
        row = await cursor.fetchone()
        if row["cnt"] == 0:
            for p in SEED_PROJECTS:
                await conn.execute(
                    """
                    INSERT INTO projects (slug, name, description, stack_summary, invariants_md, default_guardrails_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["slug"],
                        p["name"],
                        p["description"],
                        p["stack_summary"],
                        p["invariants_md"],
                        json.dumps(p["default_guardrails"]),
                    ),
                )
        await conn.commit()
    finally:
        await conn.close()


async def get_settings(conn: aiosqlite.Connection) -> dict:
    cursor = await conn.execute("SELECT key, value FROM app_settings")
    rows = await cursor.fetchall()
    settings = dict(DEFAULT_SETTINGS)
    for r in rows:
        settings[r["key"]] = r["value"]
    return settings
