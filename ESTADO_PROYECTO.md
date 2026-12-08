# Estado del Proyecto: Prompter
> Última actualización: 2026-12-08 08:02 | Versión: v1.0.2 | Rama: main

## 1. Resumen y Arquitectura (Estable)
- **Propósito:** Microservicio web propio en Docker (OMEN) que actúa como Arquitecto de Prompts (Fase 1) y Auditor de Doble Check (Fase 2) con memoria por hilo y perfiles de proyecto editables.
- **Stack / Despliegue:** Python 3.12 + FastAPI + `uvicorn` + `google-genai` + SQLite (`WAL`) + Pillow + Frontend SPA ligero (`static/`). Desplegado en **OMEN** en `/mnt/d/Docker/prompter/` (contenedor `prompter`, puerto **`8088`** LAN `http://192.168.1.39:8088` y Tailscale HTTPS `https://portatil-omen.taila21332.ts.net:8443`).
- **Puntos clave:**
  - `app/main.py`, `app/db.py`, `app/prompts.py`, `app/gemini_client.py`, `app/image_utils.py`, `app/config.py`.
  - `static/index.html`, `static/css/app.css`, `static/js/app.js` (SPA sin dependencias externas, compresión `<canvas>` WebP 1600px/0.80 en `Ctrl + V`, atajo `Ctrl + Enter`, copia 1 clic con fallback HTTP LAN).
  - Volúmenes: SQLite en NVMe `ext4` (`/home/roberto/data/prompter-db:/app/db`) y capturas en `/mnt/d/Docker/prompter/data:/app/uploads`.

## 2. Decisiones Técnicas Vigentes
- 2026-12-07 (`v1.0.0`): Ambos modelos (`generator_model`, `auditor_model`) inicializados a `gemini-2.5-flash` para operar a coste 0 € en AI Studio Free Tier, modificables en caliente vía `app_settings` + modal **Ajustes**.
- 2026-12-07 (`v1.0.0`): Recorte determinista de historial sin llamadas extra a IA (últimos 3 turnos completos, truncado a 2.500 chars en turnos anteriores a `N-2`, imágenes solo del turno actual).
- 2026-12-07 (`v1.0.0`): Cookie de sesión `HttpOnly; SameSite=Lax` con `secure` adaptativo (`https` / `X-Forwarded-Proto`), compatible con LAN HTTP y Tailscale HTTPS.
- 2026-12-07 (`v1.0.1`): Proyecto renombrado oficialmente a `Prompter` en GitHub (`ebolanca/Prompter`), MSI, OMEN (`/mnt/d/03_Trabajo/Prompter`, `/mnt/d/Docker/prompter`, `/home/roberto/data/prompter-db`) y `Dashboard_Global`.

## 3. Estado Actual (Prod / Local)
- **Funcionando:** `v1.0.2` sincronizada en `main...origin/main`, desplegada y saludable (`healthy`) en OMEN (`prompter`, puerto `8088`), accesible por LAN (`http://192.168.1.39:8088`), Tailscale HTTPS (`https://portatil-omen.taila21332.ts.net:8443`) y desde `Dashboard_Global` (`http://portatil-omen:8088`). Incluye botón cliente `📋 Expediente Gemini 4` en la barra del hilo.
- **Errores conocidos / Deuda:** Ninguno registrado actualmente.

## 4. Próximos Pasos (Pendiente)
- [ ] Probar un ciclo completo Fase 1 → Fase 2 con captura `Ctrl + V` en uso real.

## 5. Última Sesión (Contexto de Reanudación)
- **Hecho:**
  - `v1.0.2`: Añadido botón `📋 Expediente Gemini 4` en frontend (`static/index.html`, `static/css/app.css`, `static/js/app.js`, sin tocar backend) para copiar al portapapeles el expediente Markdown completo del hilo (proyecto, invariantes, objetivo, guardarraíles, turnos y borrador de Fase 2) con fallback HTTP LAN y toast de confirmación.
- **Punto exacto donde se dejó:** Working tree limpio en `main` (`v1.0.2`) en MSI y OMEN; contenedor `prompter` operativo y verificado.
