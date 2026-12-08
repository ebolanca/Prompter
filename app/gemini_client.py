import asyncio
import json
import time
from typing import Literal
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from fastapi import HTTPException
from app.config import GEMINI_API_KEY, RETIRED_MODELS, SUGGESTED_MODELS, estimate_cost_usd

_MODELS_CACHE_TTL = 300.0
_MODELS_CACHE: dict = {"ts": 0.0, "models": [], "source": "fallback"}
_NON_TEXT_TOKENS = ("embedding", "tts", "audio", "image", "robotics", "computer-use", "live")


class AuditOutput(BaseModel):
    audit_status: Literal["pass", "needs_fix", "blocked"] = Field(
        description="Estado final de la auditoría: pass, needs_fix o blocked"
    )
    verdict_md: str = Field(
        description="Bloque A: Veredicto técnico crítico en Markdown"
    )
    next_prompt: str = Field(
        description="Bloque B: Siguiente prompt quirúrgico listo para copiar"
    )


def _get_client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY no está configurada en el contenedor.",
        )
    return genai.Client(api_key=GEMINI_API_KEY)


def _extract_usage(response, model: str) -> dict:
    um = getattr(response, "usage_metadata", None)
    input_tokens = int(getattr(um, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(um, "candidates_token_count", 0) or 0)
    thinking_tokens = int(getattr(um, "thoughts_token_count", 0) or 0)
    cost = estimate_cost_usd(model, input_tokens, output_tokens, thinking_tokens)
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "thinking_tokens": thinking_tokens,
        "estimated_cost_usd": cost,
    }


def _build_parts(text: str, images: list[dict]) -> list:
    parts = [types.Part.from_text(text=text)]
    for img in images:
        parts.append(
            types.Part.from_bytes(
                data=img["bytes"],
                mime_type=img["mime_type"],
            )
        )
    return parts


def _call_generate_sync(
    model: str,
    system_prompt: str,
    user_text: str,
    images: list[dict],
    thinking_budget: int,
) -> dict:
    client = _get_client()
    contents = _build_parts(user_text, images)

    cfg_kwargs = {
        "system_instruction": system_prompt,
        "temperature": 0.3,
    }
    if thinking_budget > 0:
        cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)

    try:
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
    except Exception as exc:
        # Si el modelo no soporta thinking_config, reintentar sin él
        if "thinking" in str(exc).lower() and "thinking_config" in cfg_kwargs:
            cfg_kwargs.pop("thinking_config", None)
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
        else:
            raise HTTPException(status_code=502, detail=f"Error llamando a Gemini ({model}): {exc}")

    text_out = (response.text or "").strip()
    if not text_out:
        raise HTTPException(status_code=502, detail="Gemini devolvió una respuesta vacía.")

    return {
        "generated_prompt": text_out,
        "model_used": model,
        **_extract_usage(response, model),
    }


def _call_audit_sync(
    model: str,
    system_prompt: str,
    audit_payload_text: str,
    images: list[dict],
    thinking_budget: int,
) -> dict:
    client = _get_client()
    contents = _build_parts(audit_payload_text, images)

    cfg_kwargs = {
        "system_instruction": system_prompt,
        "temperature": 0.2,
        "response_mime_type": "application/json",
        "response_schema": AuditOutput,
    }
    if thinking_budget > 0:
        cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)

    try:
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
    except Exception as exc:
        if "thinking" in str(exc).lower() and "thinking_config" in cfg_kwargs:
            cfg_kwargs.pop("thinking_config", None)
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
        else:
            raise HTTPException(status_code=502, detail=f"Error llamando a Gemini ({model}): {exc}")

    raw_text = (response.text or "").strip()
    if not raw_text:
        raise HTTPException(status_code=502, detail="Gemini devolvió una auditoría vacía.")

    try:
        parsed = json.loads(raw_text)
        validated = AuditOutput(**parsed)
    except Exception:
        validated = AuditOutput(
            audit_status="needs_fix",
            verdict_md=raw_text,
            next_prompt="Revisa el veredicto anterior y corrige los puntos señalados mostrando evidencia real.",
        )

    return {
        "audit_status": validated.audit_status,
        "audit_verdict_md": validated.verdict_md.strip(),
        "next_prompt": validated.next_prompt.strip(),
        "model_used": model,
        **_extract_usage(response, model),
    }


async def generate_prompt_async(
    model: str,
    system_prompt: str,
    user_text: str,
    images: list[dict],
    thinking_budget: int,
) -> dict:
    return await asyncio.to_thread(
        _call_generate_sync, model, system_prompt, user_text, images, thinking_budget
    )


async def audit_response_async(
    model: str,
    system_prompt: str,
    audit_payload_text: str,
    images: list[dict],
    thinking_budget: int,
) -> dict:
    return await asyncio.to_thread(
        _call_audit_sync, model, system_prompt, audit_payload_text, images, thinking_budget
    )


def _list_models_sync() -> dict:
    now = time.time()
    if _MODELS_CACHE["models"] and (now - _MODELS_CACHE["ts"]) < _MODELS_CACHE_TTL:
        return {"models": list(_MODELS_CACHE["models"]), "source": _MODELS_CACHE["source"]}

    if not GEMINI_API_KEY:
        return {"models": list(SUGGESTED_MODELS), "source": "fallback"}

    try:
        client = _get_client()
        found: list[str] = []
        seen: set[str] = set()
        for m in client.models.list():
            raw_name = str(getattr(m, "name", "") or "").strip()
            name = raw_name[7:] if raw_name.startswith("models/") else raw_name
            if not name or name in seen or not name.startswith("gemini-"):
                continue
            if name in RETIRED_MODELS:
                continue
            lower = name.lower()
            if any(tok in lower for tok in _NON_TEXT_TOKENS):
                continue

            actions = (
                getattr(m, "supported_actions", None)
                or getattr(m, "supported_generation_methods", None)
                or []
            )
            if actions and not any(str(a).lower() == "generatecontent" for a in actions):
                continue

            seen.add(name)
            found.append(name)

        if not found:
            return {"models": list(SUGGESTED_MODELS), "source": "fallback"}

        prioritized = [m for m in SUGGESTED_MODELS if m in seen]
        rest = sorted([m for m in found if m not in prioritized])
        ordered = prioritized + rest

        _MODELS_CACHE["ts"] = now
        _MODELS_CACHE["models"] = ordered
        _MODELS_CACHE["source"] = "api"
        return {"models": list(ordered), "source": "api"}
    except Exception:
        return {"models": list(SUGGESTED_MODELS), "source": "fallback"}


async def list_available_models_async() -> dict:
    return await asyncio.to_thread(_list_models_sync)
