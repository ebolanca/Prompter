import hashlib
import hmac
import json
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import (
    APP_PASSWORD,
    APP_VERSION,
    GUARDRAILS,
    MAX_IMAGES_PER_TURN,
    SESSION_SECRET,
    SUGGESTED_MODELS,
    UPLOADS_DIR,
)
from app.db import get_db, get_settings, init_db
from app.gemini_client import (
    audit_response_async,
    generate_prompt_async,
    list_available_models_async,
)
from app.image_utils import save_optimized_image
from app.prompts import build_auditor_system_prompt, build_generator_system_prompt

COOKIE_NAME = "pa_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30  # 30 días
LOGIN_ATTEMPTS: dict[str, list[float]] = {}

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Prompter", version=APP_VERSION, lifespan=lifespan)


# --- Autenticación por cookie firmada (adaptativa HTTP/HTTPS) ---

def _sign_token(issued_at: int) -> str:
    secret = (SESSION_SECRET or APP_PASSWORD or "fallback-secret").encode("utf-8")
    payload = f"ok:{issued_at}".encode("utf-8")
    sig = hmac.new(secret, payload, hashlib.sha256).hexdigest()
    return f"{issued_at}.{sig}"


def _verify_token(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    parts = token.split(".", 1)
    try:
        issued_at = int(parts[0])
    except ValueError:
        return False
    if time.time() - issued_at > SESSION_TTL_SECONDS:
        return False
    expected = _sign_token(issued_at)
    return hmac.compare_digest(token, expected)


def _is_https_request(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    fwd = request.headers.get("x-forwarded-proto", "")
    return fwd.split(",")[0].strip().lower() == "https"


def require_auth(request: Request) -> None:
    if not APP_PASSWORD:
        return
    token = request.cookies.get(COOKIE_NAME)
    if not _verify_token(token):
        raise HTTPException(status_code=401, detail="Sesión no autenticada.")


# --- Modelos Pydantic ---

class LoginBody(BaseModel):
    password: str


class SettingsUpdateBody(BaseModel):
    generator_model: str
    auditor_model: str
    generator_thinking_budget: int = 2048
    auditor_thinking_budget: int = 6144


class ProjectBody(BaseModel):
    name: str
    description: str = ""
    stack_summary: str = ""
    invariants_md: str = ""
    default_guardrails: list[str] = []


class ThreadCreateBody(BaseModel):
    project_id: int
    title: str
    initial_goal: str = ""
    active_guardrails: list[str] = []


class ThreadPatchBody(BaseModel):
    title: Optional[str] = None
    initial_goal: Optional[str] = None
    active_guardrails: Optional[list[str]] = None
    status: Optional[str] = None


class TurnPatchBody(BaseModel):
    generated_prompt: Optional[str] = None
    next_prompt: Optional[str] = None


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower().strip()).strip("-")
    return s or f"proyecto-{int(time.time())}"


# --- Health & Auth ---

@app.get("/api/health")
async def health():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/api/models")
async def get_models():
    return await list_available_models_async()


@app.get("/api/auth/me")
async def auth_me(request: Request):
    if not APP_PASSWORD:
        return {"authenticated": True, "auth_enabled": False}
    token = request.cookies.get(COOKIE_NAME)
    return {"authenticated": _verify_token(token), "auth_enabled": True}


@app.post("/api/auth/login")
async def auth_login(body: LoginBody, request: Request, response: Response):
    if not APP_PASSWORD:
        return {"ok": True}

    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    recent = [t for t in LOGIN_ATTEMPTS.get(client_ip, []) if now - t < 60]
    if len(recent) >= 10:
        raise HTTPException(status_code=429, detail="Demasiados intentos. Espera 1 minuto.")
    recent.append(now)
    LOGIN_ATTEMPTS[client_ip] = recent

    if not hmac.compare_digest(body.password.encode("utf-8"), APP_PASSWORD.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Contraseña incorrecta.")

    LOGIN_ATTEMPTS.pop(client_ip, None)
    token = _sign_token(int(now))
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return {"ok": True}


@app.post("/api/auth/logout")
async def auth_logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"ok": True}


# --- Meta & Settings (modelos configurables en caliente) ---

@app.get("/api/meta", dependencies=[Depends(require_auth)])
async def get_meta():
    conn = await get_db()
    try:
        settings = await get_settings(conn)
        cur_month = await conn.execute(
            """
            SELECT
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(thinking_tokens), 0) AS thinking_tokens,
                COALESCE(SUM(estimated_cost_usd), 0.0) AS cost_usd,
                COUNT(*) AS turns_count
            FROM turns
            WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
            """
        )
        month_row = dict(await cur_month.fetchone())

        cur_total = await conn.execute(
            """
            SELECT
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(thinking_tokens), 0) AS thinking_tokens,
                COALESCE(SUM(estimated_cost_usd), 0.0) AS cost_usd,
                COUNT(*) AS turns_count
            FROM turns
            """
        )
        total_row = dict(await cur_total.fetchone())

        return {
            "version": APP_VERSION,
            "guardrails": GUARDRAILS,
            "suggested_models": SUGGESTED_MODELS,
            "settings": {
                "generator_model": settings["generator_model"],
                "auditor_model": settings["auditor_model"],
                "generator_thinking_budget": int(settings["generator_thinking_budget"]),
                "auditor_thinking_budget": int(settings["auditor_thinking_budget"]),
            },
            "usage": {
                "month": month_row,
                "total": total_row,
            },
        }
    finally:
        await conn.close()


@app.get("/api/settings", dependencies=[Depends(require_auth)])
async def read_settings():
    conn = await get_db()
    try:
        s = await get_settings(conn)
        return {
            "generator_model": s["generator_model"],
            "auditor_model": s["auditor_model"],
            "generator_thinking_budget": int(s["generator_thinking_budget"]),
            "auditor_thinking_budget": int(s["auditor_thinking_budget"]),
        }
    finally:
        await conn.close()


@app.put("/api/settings", dependencies=[Depends(require_auth)])
async def update_settings(body: SettingsUpdateBody):
    gen_model = body.generator_model.strip()
    aud_model = body.auditor_model.strip()
    if not gen_model or not aud_model:
        raise HTTPException(status_code=400, detail="Los nombres de modelo no pueden estar vacíos.")

    updates = {
        "generator_model": gen_model,
        "auditor_model": aud_model,
        "generator_thinking_budget": str(max(0, min(24576, body.generator_thinking_budget))),
        "auditor_thinking_budget": str(max(0, min(24576, body.auditor_thinking_budget))),
    }
    conn = await get_db()
    try:
        for k, v in updates.items():
            await conn.execute(
                "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (k, v),
            )
        await conn.commit()
        return {
            "generator_model": updates["generator_model"],
            "auditor_model": updates["auditor_model"],
            "generator_thinking_budget": int(updates["generator_thinking_budget"]),
            "auditor_thinking_budget": int(updates["auditor_thinking_budget"]),
        }
    finally:
        await conn.close()


# --- Proyectos (perfiles editables desde la web) ---

def _serialize_project(row) -> dict:
    d = dict(row)
    d["default_guardrails"] = json.loads(d.pop("default_guardrails_json", "[]") or "[]")
    return d


@app.get("/api/projects", dependencies=[Depends(require_auth)])
async def list_projects():
    conn = await get_db()
    try:
        cur = await conn.execute(
            """
            SELECT * FROM projects
            WHERE is_archived = 0
            ORDER BY CASE WHEN slug = 'nuevo-proyecto' THEN 1 ELSE 0 END ASC,
                     LOWER(name) ASC,
                     id ASC
            """
        )
        rows = await cur.fetchall()
        return [_serialize_project(r) for r in rows]
    finally:
        await conn.close()


@app.post("/api/projects", dependencies=[Depends(require_auth)])
async def create_project(body: ProjectBody):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="El nombre del proyecto es obligatorio.")
    slug = _slugify(name)
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT id FROM projects WHERE slug = ?", (slug,))
        if await cur.fetchone():
            slug = f"{slug}-{int(time.time())}"
        cur = await conn.execute(
            """
            INSERT INTO projects (slug, name, description, stack_summary, invariants_md, default_guardrails_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                slug,
                name,
                body.description.strip(),
                body.stack_summary.strip(),
                body.invariants_md.strip(),
                json.dumps(body.default_guardrails),
            ),
        )
        await conn.commit()
        cur = await conn.execute("SELECT * FROM projects WHERE id = ?", (cur.lastrowid,))
        return _serialize_project(await cur.fetchone())
    finally:
        await conn.close()


@app.put("/api/projects/{project_id}", dependencies=[Depends(require_auth)])
async def update_project(project_id: int, body: ProjectBody):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="El nombre del proyecto es obligatorio.")
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
        await conn.execute(
            """
            UPDATE projects
            SET name = ?, description = ?, stack_summary = ?, invariants_md = ?,
                default_guardrails_json = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                name,
                body.description.strip(),
                body.stack_summary.strip(),
                body.invariants_md.strip(),
                json.dumps(body.default_guardrails),
                project_id,
            ),
        )
        await conn.commit()
        cur = await conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,))
        return _serialize_project(await cur.fetchone())
    finally:
        await conn.close()


@app.delete("/api/projects/{project_id}", dependencies=[Depends(require_auth)])
async def archive_project(project_id: int):
    conn = await get_db()
    try:
        await conn.execute(
            "UPDATE projects SET is_archived = 1, updated_at = datetime('now') WHERE id = ?",
            (project_id,),
        )
        await conn.commit()
        return {"ok": True}
    finally:
        await conn.close()


# --- Hilos y Turnos ---

def _serialize_thread(row) -> dict:
    d = dict(row)
    d["active_guardrails"] = json.loads(d.pop("active_guardrails_json", "[]") or "[]")
    return d


def _serialize_turn(row, attachments: list[dict]) -> dict:
    d = dict(row)
    d["guardrails"] = json.loads(d.pop("guardrails_snapshot_json", "[]") or "[]")
    d["attachments"] = attachments
    return d


@app.get("/api/threads", dependencies=[Depends(require_auth)])
async def list_threads(project_id: Optional[int] = None):
    conn = await get_db()
    try:
        if project_id is not None:
            cur = await conn.execute(
                """
                SELECT t.*, p.name AS project_name,
                       (SELECT COUNT(*) FROM turns WHERE thread_id = t.id) AS turns_count,
                       (SELECT COALESCE(SUM(estimated_cost_usd), 0) FROM turns WHERE thread_id = t.id) AS thread_cost_usd
                FROM threads t
                JOIN projects p ON p.id = t.project_id
                WHERE t.project_id = ?
                ORDER BY t.updated_at DESC
                """,
                (project_id,),
            )
        else:
            cur = await conn.execute(
                """
                SELECT t.*, p.name AS project_name,
                       (SELECT COUNT(*) FROM turns WHERE thread_id = t.id) AS turns_count,
                       (SELECT COALESCE(SUM(estimated_cost_usd), 0) FROM turns WHERE thread_id = t.id) AS thread_cost_usd
                FROM threads t
                JOIN projects p ON p.id = t.project_id
                ORDER BY t.updated_at DESC
                LIMIT 100
                """
            )
        rows = await cur.fetchall()
        return [_serialize_thread(r) for r in rows]
    finally:
        await conn.close()


@app.post("/api/threads", dependencies=[Depends(require_auth)])
async def create_thread(body: ThreadCreateBody):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM projects WHERE id = ?", (body.project_id,))
        proj = await cur.fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Proyecto no encontrado.")

        guardrails = body.active_guardrails
        if not guardrails:
            guardrails = json.loads(proj["default_guardrails_json"] or "[]")

        title = body.title.strip() or "Nuevo hilo de trabajo"
        cur = await conn.execute(
            """
            INSERT INTO threads (project_id, title, initial_goal, active_guardrails_json)
            VALUES (?, ?, ?, ?)
            """,
            (body.project_id, title, body.initial_goal.strip(), json.dumps(guardrails)),
        )
        await conn.commit()
        cur = await conn.execute(
            """
            SELECT t.*, p.name AS project_name, 0 AS turns_count, 0.0 AS thread_cost_usd
            FROM threads t JOIN projects p ON p.id = t.project_id
            WHERE t.id = ?
            """,
            (cur.lastrowid,),
        )
        return _serialize_thread(await cur.fetchone())
    finally:
        await conn.close()


@app.get("/api/threads/{thread_id}", dependencies=[Depends(require_auth)])
async def get_thread(thread_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute(
            """
            SELECT t.*, p.name AS project_name
            FROM threads t JOIN projects p ON p.id = t.project_id
            WHERE t.id = ?
            """,
            (thread_id,),
        )
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Hilo no encontrado.")
        thread = _serialize_thread(row)

        cur_t = await conn.execute(
            "SELECT * FROM turns WHERE thread_id = ? ORDER BY turn_number ASC, id ASC",
            (thread_id,),
        )
        turn_rows = await cur_t.fetchall()

        turn_ids = [r["id"] for r in turn_rows]
        att_by_turn: dict[int, list[dict]] = {tid: [] for tid in turn_ids}
        if turn_ids:
            placeholders = ",".join("?" for _ in turn_ids)
            cur_a = await conn.execute(
                f"SELECT id, turn_id, role, mime_type, width, height, size_bytes, created_at FROM attachments WHERE turn_id IN ({placeholders}) ORDER BY id ASC",
                turn_ids,
            )
            for a in await cur_a.fetchall():
                att_by_turn[a["turn_id"]].append(dict(a))

        thread["turns"] = [_serialize_turn(r, att_by_turn.get(r["id"], [])) for r in turn_rows]
        return thread
    finally:
        await conn.close()


@app.patch("/api/threads/{thread_id}", dependencies=[Depends(require_auth)])
async def patch_thread(thread_id: int, body: ThreadPatchBody):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM threads WHERE id = ?", (thread_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Hilo no encontrado.")

        title = body.title.strip() if body.title is not None else row["title"]
        goal = body.initial_goal.strip() if body.initial_goal is not None else row["initial_goal"]
        guardrails_json = (
            json.dumps(body.active_guardrails)
            if body.active_guardrails is not None
            else row["active_guardrails_json"]
        )
        status = body.status if body.status in ("open", "closed") else row["status"]

        await conn.execute(
            """
            UPDATE threads
            SET title = ?, initial_goal = ?, active_guardrails_json = ?, status = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (title, goal, guardrails_json, status, thread_id),
        )
        await conn.commit()
        return {"ok": True}
    finally:
        await conn.close()


@app.delete("/api/threads/{thread_id}", dependencies=[Depends(require_auth)])
async def delete_thread(thread_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute(
            """
            SELECT a.file_path FROM attachments a
            JOIN turns t ON t.id = a.turn_id
            WHERE t.thread_id = ?
            """,
            (thread_id,),
        )
        files = [r["file_path"] for r in await cur.fetchall()]
        await conn.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
        await conn.commit()

        for fp in files:
            try:
                (UPLOADS_DIR / Path(fp).name).unlink(missing_ok=True)
            except OSError:
                pass
        return {"ok": True}
    finally:
        await conn.close()


@app.patch("/api/turns/{turn_id}", dependencies=[Depends(require_auth)])
async def patch_turn(turn_id: int, body: TurnPatchBody):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM turns WHERE id = ?", (turn_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Turno no encontrado.")

        gen_prompt = body.generated_prompt if body.generated_prompt is not None else row["generated_prompt"]
        next_prompt = body.next_prompt if body.next_prompt is not None else row["next_prompt"]

        await conn.execute(
            "UPDATE turns SET generated_prompt = ?, next_prompt = ? WHERE id = ?",
            (gen_prompt, next_prompt, turn_id),
        )
        await conn.execute(
            "UPDATE threads SET updated_at = datetime('now') WHERE id = ?",
            (row["thread_id"],),
        )
        await conn.commit()
        return {"ok": True, "generated_prompt": gen_prompt, "next_prompt": next_prompt}
    finally:
        await conn.close()


# --- Fase 1: Generador de Prompts ---

@app.post("/api/threads/{thread_id}/generate", dependencies=[Depends(require_auth)])
async def run_generate(
    thread_id: int,
    user_input: str = Form(...),
    guardrails_json: str = Form("[]"),
    model_override: str = Form(""),
    images: list[UploadFile] = File(default=[]),
):
    user_input = user_input.strip()
    if not user_input:
        raise HTTPException(status_code=400, detail="Describe qué quieres hacer antes de generar el prompt.")

    try:
        guardrails = json.loads(guardrails_json)
        if not isinstance(guardrails, list):
            guardrails = []
    except Exception:
        guardrails = []

    if len(images) > MAX_IMAGES_PER_TURN:
        raise HTTPException(status_code=400, detail=f"Máximo {MAX_IMAGES_PER_TURN} imágenes por turno.")

    saved_images = []
    for up in images:
        raw = await up.read()
        if raw:
            saved_images.append(save_optimized_image(raw))

    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM threads WHERE id = ?", (thread_id,))
        thread = await cur.fetchone()
        if not thread:
            raise HTTPException(status_code=404, detail="Hilo no encontrado.")

        cur_p = await conn.execute("SELECT * FROM projects WHERE id = ?", (thread["project_id"],))
        project = dict(await cur_p.fetchone())

        cur_turns = await conn.execute(
            "SELECT * FROM turns WHERE thread_id = ? ORDER BY turn_number ASC, id ASC",
            (thread_id,),
        )
        history_turns = [dict(r) for r in await cur_turns.fetchall()]
        next_turn_num = (history_turns[-1]["turn_number"] + 1) if history_turns else 1

        settings = await get_settings(conn)
        model = model_override.strip() or settings["generator_model"]
        thinking_budget = int(settings["generator_thinking_budget"])

        initial_goal = thread["initial_goal"] or user_input
        system_prompt = build_generator_system_prompt(
            project=project,
            initial_goal=initial_goal,
            guardrail_ids=guardrails,
            history_turns=history_turns,
        )

        result = await generate_prompt_async(
            model=model,
            system_prompt=system_prompt,
            user_text=f"PETICIÓN DEL USUARIO PARA ESTE TURNO:\n{user_input}",
            images=saved_images,
            thinking_budget=thinking_budget,
        )

        cur_ins = await conn.execute(
            """
            INSERT INTO turns (
                thread_id, turn_number, phase, user_input, guardrails_snapshot_json,
                generated_prompt, model_used, input_tokens, output_tokens,
                thinking_tokens, estimated_cost_usd
            ) VALUES (?, ?, 'generate', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                thread_id,
                next_turn_num,
                user_input,
                json.dumps(guardrails),
                result["generated_prompt"],
                result["model_used"],
                result["input_tokens"],
                result["output_tokens"],
                result["thinking_tokens"],
                result["estimated_cost_usd"],
            ),
        )
        turn_id = cur_ins.lastrowid

        att_list = []
        for img in saved_images:
            cur_a = await conn.execute(
                """
                INSERT INTO attachments (turn_id, role, mime_type, width, height, size_bytes, file_path)
                VALUES (?, 'prompt_context', ?, ?, ?, ?, ?)
                """,
                (turn_id, img["mime_type"], img["width"], img["height"], img["size_bytes"], img["file_path"]),
            )
            att_list.append({
                "id": cur_a.lastrowid,
                "turn_id": turn_id,
                "role": "prompt_context",
                "mime_type": img["mime_type"],
                "width": img["width"],
                "height": img["height"],
                "size_bytes": img["size_bytes"],
            })

        await conn.execute(
            """
            UPDATE threads
            SET initial_goal = ?, active_guardrails_json = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (initial_goal, json.dumps(guardrails), thread_id),
        )
        await conn.commit()

        cur_new = await conn.execute("SELECT * FROM turns WHERE id = ?", (turn_id,))
        return _serialize_turn(await cur_new.fetchone(), att_list)
    finally:
        await conn.close()


# --- Fase 2: Doble Check / Auditoría ---

@app.post("/api/threads/{thread_id}/audit", dependencies=[Depends(require_auth)])
async def run_audit(
    thread_id: int,
    antigravity_response: str = Form(""),
    prompt_used: str = Form(""),
    user_notes: str = Form(""),
    guardrails_json: str = Form("[]"),
    model_override: str = Form(""),
    images: list[UploadFile] = File(default=[]),
):
    antigravity_response = antigravity_response.strip()
    prompt_used = prompt_used.strip()
    user_notes = user_notes.strip()

    if len(images) > MAX_IMAGES_PER_TURN:
        raise HTTPException(status_code=400, detail=f"Máximo {MAX_IMAGES_PER_TURN} imágenes por turno.")

    saved_images = []
    for up in images:
        raw = await up.read()
        if raw:
            saved_images.append(save_optimized_image(raw))

    if not antigravity_response and not saved_images:
        raise HTTPException(
            status_code=400,
            detail="Pega la respuesta de Antigravity o adjunta al menos una captura para auditar.",
        )

    try:
        guardrails = json.loads(guardrails_json)
        if not isinstance(guardrails, list):
            guardrails = []
    except Exception:
        guardrails = []

    conn = await get_db()
    try:
        cur = await conn.execute("SELECT * FROM threads WHERE id = ?", (thread_id,))
        thread = await cur.fetchone()
        if not thread:
            raise HTTPException(status_code=404, detail="Hilo no encontrado.")

        cur_p = await conn.execute("SELECT * FROM projects WHERE id = ?", (thread["project_id"],))
        project = dict(await cur_p.fetchone())

        cur_turns = await conn.execute(
            "SELECT * FROM turns WHERE thread_id = ? ORDER BY turn_number ASC, id ASC",
            (thread_id,),
        )
        history_turns = [dict(r) for r in await cur_turns.fetchall()]
        next_turn_num = (history_turns[-1]["turn_number"] + 1) if history_turns else 1

        # Si el usuario no pasó prompt_used explícitamente, tomar el último generated_prompt o next_prompt
        if not prompt_used and history_turns:
            for prev in reversed(history_turns):
                if prev.get("generated_prompt"):
                    prompt_used = prev["generated_prompt"]
                    break
                if prev.get("next_prompt"):
                    prompt_used = prev["next_prompt"]
                    break

        settings = await get_settings(conn)
        model = model_override.strip() or settings["auditor_model"]
        thinking_budget = int(settings["auditor_thinking_budget"])

        initial_goal = thread["initial_goal"] or (prompt_used[:400] if prompt_used else user_notes or "Auditoría directa")
        system_prompt = build_auditor_system_prompt(
            project=project,
            initial_goal=initial_goal,
            guardrail_ids=guardrails,
            prompt_used=prompt_used,
            history_turns=history_turns,
        )

        payload_parts = []
        if user_notes:
            payload_parts.append(f"NOTAS ADICIONALES DEL USUARIO PARA ESTA AUDITORÍA:\n{user_notes}")
        payload_parts.append(
            f"RESPUESTA DE ANTIGRAVITY A AUDITAR:\n{antigravity_response or '(Ver capturas de pantalla adjuntas)'}"
        )
        audit_payload_text = "\n\n".join(payload_parts)

        result = await audit_response_async(
            model=model,
            system_prompt=system_prompt,
            audit_payload_text=audit_payload_text,
            images=saved_images,
            thinking_budget=thinking_budget,
        )

        cur_ins = await conn.execute(
            """
            INSERT INTO turns (
                thread_id, turn_number, phase, user_input, guardrails_snapshot_json,
                generated_prompt, antigravity_response, audit_verdict_md, audit_status,
                next_prompt, model_used, input_tokens, output_tokens,
                thinking_tokens, estimated_cost_usd
            ) VALUES (?, ?, 'audit', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                thread_id,
                next_turn_num,
                user_notes,
                json.dumps(guardrails),
                prompt_used,
                antigravity_response,
                result["audit_verdict_md"],
                result["audit_status"],
                result["next_prompt"],
                result["model_used"],
                result["input_tokens"],
                result["output_tokens"],
                result["thinking_tokens"],
                result["estimated_cost_usd"],
            ),
        )
        turn_id = cur_ins.lastrowid

        att_list = []
        for img in saved_images:
            cur_a = await conn.execute(
                """
                INSERT INTO attachments (turn_id, role, mime_type, width, height, size_bytes, file_path)
                VALUES (?, 'antigravity_result', ?, ?, ?, ?, ?)
                """,
                (turn_id, img["mime_type"], img["width"], img["height"], img["size_bytes"], img["file_path"]),
            )
            att_list.append({
                "id": cur_a.lastrowid,
                "turn_id": turn_id,
                "role": "antigravity_result",
                "mime_type": img["mime_type"],
                "width": img["width"],
                "height": img["height"],
                "size_bytes": img["size_bytes"],
            })

        await conn.execute(
            """
            UPDATE threads
            SET initial_goal = ?, active_guardrails_json = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (initial_goal, json.dumps(guardrails), thread_id),
        )
        await conn.commit()

        cur_new = await conn.execute("SELECT * FROM turns WHERE id = ?", (turn_id,))
        return _serialize_turn(await cur_new.fetchone(), att_list)
    finally:
        await conn.close()


# --- Adjuntos ---

@app.get("/api/attachments/{attachment_id}", dependencies=[Depends(require_auth)])
async def get_attachment(attachment_id: int):
    conn = await get_db()
    try:
        cur = await conn.execute("SELECT file_path, mime_type FROM attachments WHERE id = ?", (attachment_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Adjunto no encontrado.")
        full = UPLOADS_DIR / Path(row["file_path"]).name
        if not full.exists():
            raise HTTPException(status_code=404, detail="Archivo no encontrado en disco.")
        return FileResponse(str(full), media_type=row["mime_type"])
    finally:
        await conn.close()


# --- Frontend estático ---

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": "Endpoint no encontrado."})
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return JSONResponse(status_code=503, content={"detail": "Frontend no disponible."})
    return FileResponse(str(index_file))
