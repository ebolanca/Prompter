# Bitácora Diaria — Prompter

## 2026-12-08
- **v1.0.2**: Añadido botón `📋 Expediente Gemini 4` en la barra superior del hilo (100% cliente, sin tocar backend) para exportar y copiar en Markdown el proyecto, invariantes, objetivo, guardarraíles, turnos y borrador Fase 2 con fallback HTTP LAN.

## 2026-12-07
- **v1.0.1**: Renombrado integral de `Prompt_Architect` a `Prompter` en GitHub (`ebolanca/Prompter`), MSI, OMEN (`/mnt/d/03_Trabajo/Prompter`, `/mnt/d/Docker/prompter`, `/home/roberto/data/prompter-db`) y `Dashboard_Global`.
- **v1.0.0**: Construido y desplegado en OMEN (puerto `8088` LAN + Tailscale HTTPS `:8443`) con FastAPI + SQLite WAL en NVMe `ext4`, SPA con Fase 1/Fase 2, `Ctrl + V` WebP 1600px, edición de prompts, entrada directa a Fase 2, 5 perfiles editables, 6 guardarraíles y modelos `gemini-2.5-flash` configurables en caliente.
