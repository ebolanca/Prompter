import asyncio
import json
from typing import Literal
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from fastapi import HTTPException
from app.config import GEMINI_API_KEY, estimate_cost_usd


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
    if thinking_budget >= 0 and "2.5" in model:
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
    if thinking_budget >= 0 and "2.5" in model:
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
