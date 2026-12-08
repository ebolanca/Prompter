# Estado del Proyecto: Prompter
> Última actualización: 2026-12-08 09:11 | Versión: v1.0.5 | Rama: main

## 1. Resumen y Arquitectura (Estable)
- **Propósito:** Microservicio web propio en Docker (OMEN) que actúa como Arquitecto de Prompts (Fase 1) y Auditor de Doble Check (Fase 2) con memoria por hilo y perfiles de proyecto editables.
- **Stack / Despliegue:** Python 3.12 + FastAPI + `uvicorn` + `google-genai` + SQLite (`WAL`) + Pillow + Frontend SPA ligero (`static/`). Desplegado en **OMEN** en `/mnt/d/Docker/prompter/` (contenedor `prompter`, puerto **`8088`** LAN `http://192.168.1.39:8088` y Tailscale HTTPS `https://portatil-omen.taila21332.ts.net:8443`).
- **Puntos clave:**
  - `app/main.py`, `app/db.py`, `app/prompts.py`, `app/gemini_client.py`, `app/image_utils.py`, `app/config.py`.
  - `static/index.html`, `static/css/app.css`, `static/js/app.js` (SPA sin dependencias externas, compresión `<canvas>` WebP 1600px/0.80 en `Ctrl + V`, atajo `Ctrl + Enter`, copia 1 clic con fallback HTTP LAN).
  - Volúmenes: SQLite en NVMe `ext4` (`/home/roberto/data/prompter-db:/app/db`) y capturas en `/mnt/d/Docker/prompter/data:/app/uploads`.

## 2. Decisiones Técnicas Vigentes
- 2026-12-08 (`v1.0.4`): Modelos por defecto migrados a `gemini-3.5-flash-lite` (`config.py`, `db.py`, `.env` y SQLite activo) eliminando `2.5`/`2.0` retirados; `GET /api/models` consulta en vivo `client.models.list()` (con caché 5 min y fallback `3.5`) para rellenar el `<datalist>`, y `APP_VERSION` se unifica leyendo `package.json`.
- 2026-12-07 (`v1.0.0`): Recorte determinista de historial sin llamadas extra a IA (últimos 3 turnos completos, truncado a 2.500 chars en turnos anteriores a `N-2`, imágenes solo del turno actual).
- 2026-12-07 (`v1.0.0`): Cookie de sesión `HttpOnly; SameSite=Lax` con `secure` adaptativo (`https` / `X-Forwarded-Proto`), compatible con LAN HTTP y Tailscale HTTPS.
- 2026-12-07 (`v1.0.1`): Proyecto renombrado oficialmente a `Prompter` en GitHub (`ebolanca/Prompter`), MSI, OMEN (`/mnt/d/03_Trabajo/Prompter`, `/mnt/d/Docker/prompter`, `/home/roberto/data/prompter-db`) y `Dashboard_Global`.

## 3. Estado Actual (Prod / Local)
- **Funcionando:** `v1.0.5` sincronizada en `main...origin/main`, desplegada y saludable (`healthy`) en OMEN (`prompter`, puerto `8088`), accesible por LAN (`http://192.168.1.39:8088`), Tailscale HTTPS (`https://portatil-omen.taila21332.ts.net:8443`) y desde `Dashboard_Global` (`http://portatil-omen:8088`). `/api/health` devuelve `1.0.5`, `/api/models` lista en vivo los modelos `3.5`/`4` vigentes y SQLite cuenta con **15 perfiles de proyecto** ordenados alfabéticamente con `+ Nuevo Proyecto` al final (respaldados en `prompter_backup.db`). Backup diario SQLite `.backup()` en cron `04:15`.
- **Errores conocidos / Deuda:** Ninguno registrado actualmente.

## 4. Próximos Pasos (Pendiente)
- [ ] Probar un ciclo completo Fase 1 → Fase 2 con captura `Ctrl + V` en uso real.

## 5. Última Sesión (Contexto de Reanudación)
- **Hecho:**
  - `v1.0.5`: Ordenación alfabética de proyectos con `+ Nuevo Proyecto` al final; regla de lectura previa de `ESTADO_PROYECTO.md` en los 15 perfiles; corregido scroll vertical en `.turns-timeline` (`min-height: 0`, `overflow: hidden` en padres Flexbox, `flex-shrink: 0` en `.turn-card`, `padding-bottom: 28px`, `.turn-user-input` con `max-height: 180px` y autoscroll con `requestAnimationFrame`).
- **Punto exacto donde se dejó:** Working tree limpio en `main` (`v1.0.5`) en MSI y OMEN; contenedor `prompter` operativo, con scroll vertical corregido, 15 perfiles ordenados alfabéticamente y respaldo verificado.
