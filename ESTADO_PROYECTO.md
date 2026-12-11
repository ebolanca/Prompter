# Estado del Proyecto: Prompter

## 1. Cabecera
- **Última actualización:** 2026-12-11
- **Versión activa:** `v1.0.5`
- **Rama:** `main`
- **Proyecto Firebase / Plataforma:** Docker en OMEN (`prompter`, puerto `8088` LAN / Tailscale HTTPS `:8443`)

## 2. Resumen y Entorno Operativo
- **Propósito:** Microservicio web propio en Docker (OMEN) que actúa como Arquitecto de Prompts (Fase 1) y Auditor de Doble Check (Fase 2) con memoria por hilo y perfiles de proyecto editables.
- **Stack:** Python 3.12 + FastAPI + `uvicorn` + `google-genai` + SQLite (`WAL`) + Pillow + SPA sin dependencias externas (`static/`).
- **Archivos clave:**
  - `app/main.py`, `app/db.py`, `app/prompts.py`, `app/gemini_client.py`, `app/image_utils.py`, `app/config.py`.
  - `static/index.html`, `static/css/app.css`, `static/js/app.js` (compresión `<canvas>` WebP `1600px`/`0.80` en `Ctrl + V`, `Ctrl + Enter`, copia 1 clic).
  - `package.json` (fuente única de `APP_VERSION`).
- **Ruta local MSI:** `C:\Users\MSI Roberto\Documents\GitHub\Prompter` (`ebolanca/Prompter`)
- **Ruta exacta OMEN (`ssh omen`):** `/mnt/d/03_Trabajo/Prompter` (repo Git) y `/mnt/d/Docker/prompter/` (despliegue Docker Compose)
- **Procesos / Volúmenes / Cron en OMEN:**
  - Docker `prompter` (`http://192.168.1.39:8088`, Tailscale `https://portatil-omen.taila21332.ts.net:8443`).
  - Volúmenes: SQLite en NVMe `ext4` (`/home/roberto/data/prompter-db:/app/db`) y capturas (`/mnt/d/Docker/prompter/data:/app/uploads`).
  - Cron diario (`04:15`): `/usr/bin/python3 /home/roberto/scripts/backup_prompter_db.py` (`.backup()` SQLite).
- **Credenciales locales (NO versionar):** `.env` en `/mnt/d/Docker/prompter/` (clave Gemini API y secreto de sesión).

## 3. Mapa de Datos y Contratos entre Sistemas
- **Base de datos SQLite (`/app/db`, modo `WAL`):**
  - `15` perfiles de proyecto (ordenados alfabéticamente con `+ Nuevo Proyecto` al final y regla de lectura previa de `ESTADO_PROYECTO.md` en todos los perfiles).
  - Hilos de conversación y turnos Fase 1 / Fase 2; respaldo verificado en `prompter_backup.db`.
- **APIs internas (`app/main.py`, `app/gemini_client.py`):**
  - `GET /api/health`: devuelve estado y versión leída desde `package.json` (`1.0.5`).
  - `GET /api/models`: consulta en vivo `client.models.list()` (caché `5 min`, fallback `3.5`) para `<datalist>`.
- **Dependencias entre sistemas:**
  - Consume **Gemini API** (`gemini-3.5-flash-lite` por defecto).
  - Enlazado desde `Dashboard_Global` (`http://portatil-omen:8088`, icono `fa-wand-magic-sparkles`).

## 4. Invariantes Críticas (Líneas Rojas)
- **Despliegue acotado (Docker OMEN):**
```bash
git push origin main
ssh omen "git -C /mnt/d/03_Trabajo/Prompter pull --ff-only origin main"
```
  - Sincronización a `/mnt/d/Docker/prompter/` y reconstrucción del contenedor `prompter` únicamente bajo orden explícita de despliegue.
- **Contratos funcionales:**
  - Recorte determinista de historial sin llamadas extra a IA: últimos `3` turnos completos, truncado a `2.500` chars en turnos anteriores a `N-2`, imágenes solo del turno actual.
  - Modelos vigentes `3.5`/`4` (`gemini-3.5-flash-lite` por defecto; no reintroducir `2.5`/`2.0` retirados).
  - `APP_VERSION` unificada leyendo siempre `package.json`.
  - Mantener ordenación alfabética de los 15 perfiles con `+ Nuevo Proyecto` al final y scroll vertical en `.turns-timeline`.
- **Seguridad y almacenamiento:**
  - Cookie de sesión `HttpOnly; SameSite=Lax` con `secure` adaptativo (`https` / `X-Forwarded-Proto`), compatible con LAN HTTP y Tailscale HTTPS.
  - Mantener SQLite en NVMe `ext4` (`/home/roberto/data/prompter-db`), nunca en NTFS `/mnt/d`.
  - Nunca subir `.env`, claves Gemini, `*.db` ni capturas de usuario a Git.

## 5. Estado Actual y Deuda Conocida
- **En producción:**
  - `v1.0.5` sincronizada en `main...origin/main` y saludable (`healthy`) en OMEN (`prompter`, puerto `8088`).
  - `/api/health` responde `1.0.5`, `/api/models` lista modelos `3.5`/`4` vigentes, `15` perfiles ordenados alfabéticamente con scroll vertical corregido en `.turns-timeline` y cron backup `04:15` activo.
- **Deuda conocida / limpiezas abiertas:**
  - Sin deuda técnica crítica registrada; pendiente prueba en uso real de un ciclo completo Fase 1 → Fase 2 con captura `Ctrl + V`.

## 6. Próximos Pasos y Última Sesión
- **Pendientes inmediatos:**
  - [ ] Probar un ciclo completo Fase 1 → Fase 2 con captura `Ctrl + V` en uso real.
  - [ ] Revisar logs del backup diario `04:15` (`/home/roberto/scripts/prompter_backup.log`).
- **Última sesión (`2026-12-08`):**
  - `v1.0.5`: Ordenación alfabética de los 15 perfiles con `+ Nuevo Proyecto` al final, regla de lectura previa de `ESTADO_PROYECTO.md` en todos los perfiles y corrección de scroll vertical en `.turns-timeline` (`min-height: 0`, `flex-shrink: 0`, `.turn-user-input` `max-height: 180px`, autoscroll `requestAnimationFrame`).
- **Punto exacto de reanudación:** Working tree limpio en `main` (`v1.0.5`) en MSI y OMEN; contenedor `prompter` `healthy`.
