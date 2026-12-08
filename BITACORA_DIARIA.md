# Bitácora Diaria — Prompter

## 2026-12-08
- **v1.0.5**: Ordenación alfabética de proyectos con `+ Nuevo Proyecto` al final, regla de lectura previa de `ESTADO_PROYECTO.md` en los 15 perfiles y corrección de scroll vertical en `.turns-timeline` (`flex-shrink: 0` en `.turn-card`, `min-height: 0` + `overflow: hidden` en jerarquía Flexbox, `max-height: 180px` en `PETICIÓN ORIGINAL` y autoscroll `requestAnimationFrame`).
- **v1.0.4**: Migrados modelos por defecto y SQLite activo a `gemini-3.5-flash-lite` (eliminando `2.5`/`2.0`), añadido endpoint `GET /api/models` dinámico con `<datalist>` en frontend, unificada versión `1.0.4` en `/api/health` desde `package.json`, dados de alta 10 perfiles adicionales en SQLite OMEN (**15 proyectos activos** en total) y ejecutado backup manual `backup_prompter_db.py` verificado.
- **v1.0.3**: Blindaje de bloques de código en `buildGeminiExpediente()` (`wrapCodeBlock` con ≥4 backticks si contiene ```` ``` ````), configurado cron diario `04:15` en OMEN para backup consistente SQLite (`backup_prompter_db.py` → `/mnt/d/Docker/prompter/data/prompter_backup.db`) y verificación completa de despliegue, Tailscale y `Dashboard_Global`.
- **v1.0.2**: Añadido botón `📋 Expediente Gemini 4` en la barra superior del hilo (100% cliente, sin tocar backend) para exportar y copiar en Markdown el proyecto, invariantes, objetivo, guardarraíles, turnos y borrador Fase 2 con fallback HTTP LAN.

## 2026-12-07
- **v1.0.1**: Renombrado integral de `Prompt_Architect` a `Prompter` en GitHub (`ebolanca/Prompter`), MSI, OMEN (`/mnt/d/03_Trabajo/Prompter`, `/mnt/d/Docker/prompter`, `/home/roberto/data/prompter-db`) y `Dashboard_Global`.
- **v1.0.0**: Construido y desplegado en OMEN (puerto `8088` LAN + Tailscale HTTPS `:8443`) con FastAPI + SQLite WAL en NVMe `ext4`, SPA con Fase 1/Fase 2, `Ctrl + V` WebP 1600px, edición de prompts, entrada directa a Fase 2, 5 perfiles editables, 6 guardarraíles y modelos `gemini-2.5-flash` configurables en caliente.
