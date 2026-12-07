# Estado del Proyecto: Prompt_Architect
> Última actualización: 2026-12-07 23:30 | Versión: v1.0.0 | Rama: main

## 1. Resumen y Arquitectura (Estable)
- **Propósito:** Microservicio web propio en Docker (OMEN) que actúa como Arquitecto de Prompts (Fase 1) y Auditor de Doble Check (Fase 2) con memoria por hilo y perfiles de proyecto editables.
- **Stack / Despliegue:** Python 3.12 + FastAPI + `uvicorn` + `google-genai` + SQLite (`WAL`) + Pillow + Frontend SPA ligero (`static/`). Desplegado en **OMEN** en `/mnt/d/Docker/prompt-architect/` (puerto **`8088`** LAN `http://192.168.1.39:8088` y Tailscale HTTPS `https://portatil-omen.taila21332.ts.net:8443`).
- **Puntos clave:**
  - `app/main.py`, `app/db.py`, `app/prompts.py`, `app/gemini_client.py`, `app/image_utils.py`, `app/config.py`.
  - `static/index.html`, `static/css/app.css`, `static/js/app.js` (SPA sin dependencias externas, compresión `<canvas>` WebP 1600px/0.80 en `Ctrl + V`, atajo `Ctrl + Enter`, copia 1 clic con fallback HTTP LAN).
  - Volúmenes: SQLite en NVMe `ext4` (`/home/roberto/data/prompt-architect-db:/app/db`) y capturas en `/mnt/d/Docker/prompt-architect/data:/app/uploads`.

## 2. Decisiones Técnicas Vigentes
- 2026-12-07 (`v1.0.0`): Ambos modelos (`generator_model`, `auditor_model`) inicializados a `gemini-2.5-flash` para operar a coste 0 € en AI Studio Free Tier, modificables en caliente vía `app_settings` + modal **Ajustes**.
- 2026-12-07 (`v1.0.0`): Recorte determinista de historial sin llamadas extra a IA (últimos 3 turnos completos, truncado a 2.500 chars en turnos anteriores a `N-2`, imágenes solo del turno actual).
- 2026-12-07 (`v1.0.0`): Cookie de sesión `HttpOnly; SameSite=Lax` con `secure` adaptativo (`https` / `X-Forwarded-Proto`), compatible con LAN HTTP y Tailscale HTTPS.
- 2026-12-07 (`v1.0.0`): SQLite ubicado en `/home/roberto/data/prompt-architect-db` (NVMe `ext4`) al detectarse `/mnt/d` como `fuseblk` (NTFS/FUSE).

## 3. Estado Actual (Prod / Local)
- **Funcionando:** `v1.0.0` desplegada y saludable (`healthy`) en OMEN (`prompt-architect`, puerto `8088`) y accesible por LAN (`http://192.168.1.39:8088`) y Tailscale HTTPS (`https://portatil-omen.taila21332.ts.net:8443`). Verificados login, cookie HTTP, 5 perfiles precargados (`Domotica`, `Dashboard_Global`, `Vacaciones`, `Hostelería / Gestión`, `Nuevo Proyecto`) y ajustes Flash por defecto.
- **Errores conocidos / Deuda:** Repositorio Git pendiente de inicializar/subir a GitHub si se desea versionado remoto.

## 4. Próximos Pasos (Pendiente)
- [ ] Probar un ciclo completo Fase 1 → Fase 2 con captura `Ctrl + V` en uso real.
- [ ] *(Opcional)* Inicializar repo Git y añadir acceso directo en `Dashboard_Global`.

## 5. Última Sesión (Contexto de Reanudación)
- **Hecho:**
  - `v1.0.0`: Estudio de viabilidad, implementación completa del backend FastAPI/SQLite y frontend SPA, despliegue Docker en `/mnt/d/Docker/prompt-architect/` con `.env` (`GEMINI_API_KEY` reutilizada), configuración de `tailscale serve` en `:8443` y pruebas HTTP/HTTPS/auth/seed OK.
- **Punto exacto donde se dejó:** Contenedor `prompt-architect` corriendo y verificado en OMEN; código espejo en `C:\Users\MSI Roberto\Documents\GitHub\Prompt_Architect`.
