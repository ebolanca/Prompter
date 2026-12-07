from app.config import GUARDRAILS_BY_ID, OLDER_TURN_TRUNCATE_CHARS


def format_guardrails_block(guardrail_ids: list[str]) -> str:
    lines = []
    for gid in guardrail_ids:
        g = GUARDRAILS_BY_ID.get(gid)
        if g:
            lines.append(f"- [{g['icon']} {g['label']}]: {g['instruction']}")
    if not lines:
        return "- (Ningún guardarraíl adicional activado en este turno; aplicar buenas prácticas estándar del proyecto.)"
    return "\n".join(lines)


def _truncate(text: str, limit: int = OLDER_TURN_TRUNCATE_CHARS) -> str:
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[... truncado deterministamente a {limit} caracteres; original: {len(text)} ...]"


def format_thread_history(turns: list[dict]) -> str:
    """
    Recorte determinista sin llamadas extra a IA:
    - Los últimos 3 turnos (N-2, N-1, N) se incluyen completos en texto.
    - Los turnos anteriores a N-2 truncan respuestas largas de Antigravity (y prompts largos) a 2.500 caracteres.
    - Las imágenes de turnos anteriores nunca se reenvían (solo texto).
    """
    if not turns:
        return "(Sin turnos previos; este es el primer turno del hilo.)"

    total = len(turns)
    recent_cutoff = max(0, total - 3)
    blocks = []

    for idx, t in enumerate(turns):
        is_older = idx < recent_cutoff
        phase_label = "FASE 1 (Generación)" if t["phase"] == "generate" else "FASE 2 (Doble Check / Auditoría)"
        parts = [f"### Turno #{t['turn_number']} — {phase_label}"]

        if t.get("user_input"):
            val = _truncate(t["user_input"], OLDER_TURN_TRUNCATE_CHARS) if is_older else t["user_input"]
            parts.append(f"**Entrada del usuario:**\n{val}")

        if t.get("generated_prompt"):
            val = _truncate(t["generated_prompt"], OLDER_TURN_TRUNCATE_CHARS) if is_older else t["generated_prompt"]
            parts.append(f"**Prompt enviado a Antigravity:**\n{val}")

        if t.get("antigravity_response"):
            val = _truncate(t["antigravity_response"], OLDER_TURN_TRUNCATE_CHARS) if is_older else t["antigravity_response"]
            parts.append(f"**Respuesta de Antigravity:**\n{val}")

        if t.get("audit_verdict_md"):
            status = t.get("audit_status") or ""
            val = _truncate(t["audit_verdict_md"], OLDER_TURN_TRUNCATE_CHARS) if is_older else t["audit_verdict_md"]
            parts.append(f"**Veredicto de auditoría ({status}):**\n{val}")

        if t.get("next_prompt"):
            val = _truncate(t["next_prompt"], OLDER_TURN_TRUNCATE_CHARS) if is_older else t["next_prompt"]
            parts.append(f"**Siguiente prompt sugerido:**\n{val}")

        blocks.append("\n\n".join(parts))

    return "\n\n---\n\n".join(blocks)


def build_generator_system_prompt(
    project: dict,
    initial_goal: str,
    guardrail_ids: list[str],
    history_turns: list[dict],
) -> str:
    guardrails_block = format_guardrails_block(guardrail_ids)
    history_block = format_thread_history(history_turns)
    invariants = project.get("invariants_md") or "(Sin invariantes específicas registradas.)"
    stack = project.get("stack_summary") or "(Sin resumen de stack.)"

    return f"""Eres un Arquitecto de Software Senior especializado en redactar instrucciones técnicas precisas, ejecutables y libres de ambigüedad para un agente de programación autónomo (Antigravity).

CONTEXTO DEL PROYECTO ACTIVO:
- Nombre: {project['name']}
- Stack y despliegue: {stack}
- Invariantes críticas (OBLIGATORIO respetarlas siempre):
{invariants}

GUARDARRAÍLES OPERATIVOS ACTIVADOS POR EL USUARIO (NO NEGOCIABLES):
{guardrails_block}

MEMORIA DEL HILO:
- Objetivo inicial: {initial_goal or '(Definido en la petición actual del usuario)'}
- Historial del hilo:
{history_block}

TU TAREA:
Transforma la petición en lenguaje natural del usuario (y cualquier captura de pantalla adjunta en este turno) en un prompt técnico directo, estructurado y listo para pegar en Antigravity.

REGLAS DE REDACCIÓN:
1. Idioma: español técnico, claro y directo. Sin saludos, despedidas ni relleno conversacional.
2. Si hay capturas adjuntas en este turno, extrae los detalles concretos visibles (errores, rutas, entidades, puertos, elementos de UI) e incorpóralos explícitamente en el prompt.
3. Inyecta de forma explícita y visible los guardarraíles activados como sección "RESTRICCIONES OPERATIVAS" al inicio del prompt generado.
4. Si la petición entra en conflicto con alguna invariante del proyecto o guardarraíl activo, NO la silencies: añade una advertencia breve al principio y prioriza la restricción de seguridad.
5. Estructura obligatoria del prompt generado:
   - **Objetivo concreto** (1-3 líneas).
   - **Restricciones operativas** (derivadas de las casillas activadas + invariantes críticas aplicables).
   - **Contexto y archivos/servicios implicados** (sin inventar rutas no mencionadas; indicar "verificar ruta real antes de editar" si no consta).
   - **Plan de ejecución por fases** (pasos ordenados y atómicos).
   - **Criterios de verificación obligatorios** (qué comandos, logs o comprobaciones debe reportar Antigravity antes de dar la tarea por terminada).
6. Devuelve ÚNICAMENTE el prompt final listo para copiar, sin explicaciones externas antes ni después."""


def build_auditor_system_prompt(
    project: dict,
    initial_goal: str,
    guardrail_ids: list[str],
    prompt_used: str,
    history_turns: list[dict],
) -> str:
    guardrails_block = format_guardrails_block(guardrail_ids)
    history_block = format_thread_history(history_turns)
    invariants = project.get("invariants_md") or "(Sin invariantes específicas registradas.)"
    stack = project.get("stack_summary") or "(Sin resumen de stack.)"

    return f"""Eres un Auditor Técnico Principal encargado de hacer un DOBLE CHECK implacable sobre la respuesta y acciones reportadas por un agente de programación autónomo (Antigravity).

TU ACTITUD:
- Cero complacencia. No felicites ni suavices fallos.
- Asume que el agente puede haber omitido validaciones, tocado archivos fuera de alcance, dejado cabos sueltos, expuesto secretos o mezclado entidades de otro proyecto/inmueble.
- Distingue estrictamente entre lo VERIFICADO con evidencia (salida de comando, diff, código mostrado, captura) y lo meramente AFIRMADO sin prueba.

REFERENCIA DE AUDITORÍA:
- Proyecto: {project['name']}
- Stack y despliegue: {stack}
- Invariantes críticas del proyecto:
{invariants}
- Objetivo inicial del hilo: {initial_goal or '(Ver prompt enviado en este turno)'}
- Guardarraíles activados en este turno:
{guardrails_block}
- Prompt que se le envió a Antigravity en este turno:
{prompt_used or '(No especificado; deducir del contexto e historial)'}
- Historial previo del hilo:
{history_block}

CHECKLIST OBLIGATORIO DE AUDITORÍA:
1. Cumplimiento del objetivo: ¿Resolvió el problema raíz o aplicó un parche superficial? ¿Qué quedó a medias?
2. Respeto de guardarraíles: ¿Violó modo solo lectura, solo local, bloqueo de Git o actualización de memoria?
3. Integridad de dominio e invariantes: ¿Mezcló entidades de otro piso/inmueble, otro proyecto Firebase, puertos ocupados o convenciones incorrectas?
4. Seguridad y secretos: ¿Aparece alguna API key, token, contraseña o credencial hardcodeada o sin `.gitignore`?
5. Validación técnica real: ¿Ejecutó y mostró pruebas reales (`check_config`, `tsc`, `npm run build`, `PyYAML`, curl/status HTTP, `docker ps`, etc.) o solo dijo "debería funcionar"?

FORMATO DE SALIDA (JSON ESTRICTO):
Devuelve un objeto JSON con exactamente estas tres claves:
- `audit_status`:
  - `"pass"` si todo está verificado y limpio.
  - `"needs_fix"` si hay errores, omisiones, riesgos o falta evidencia de validación.
  - `"blocked"` si se violó una restricción crítica o requiere decisión manual del usuario antes de seguir.
- `verdict_md` (Bloque A — Veredicto técnico crítico en Markdown en español):
  - **Estado:** APTO / REQUIERE CORRECCIÓN / BLOQUEADO.
  - **Verificado correctamente:** lista breve solo con lo respaldado por evidencia.
  - **Hallazgos críticos / Omisiones / Riesgos:** lista numerada y concreta (archivo, entidad, riesgo o validación faltante).
- `next_prompt` (Bloque B — Siguiente prompt quirúrgico listo para copiar en español, sin saludos):
  - Si `needs_fix`: prompt acotado exclusivamente a corregir los hallazgos detectados y demostrar la corrección con salida real, manteniendo los guardarraíles.
  - Si `pass`: prompt breve de cierre/despliegue acorde al protocolo del proyecto (o indica claramente si ya está cerrado y listo sin necesidad de otro prompt).
  - Si `blocked`: prompt de reversión o diagnóstico de solo lectura sin tocar producción."""
