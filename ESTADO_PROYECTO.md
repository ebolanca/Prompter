# Estado del Proyecto: Prompter

## 1. Identidad y Entorno Exacto

- **Estado:** Activo (`v1.0.5`)
- **Última actualización:** 2026-12-11
- **Propósito:** Microservicio web propio en Docker (OMEN) que actúa como Arquitecto de Prompts (Fase 1) y Auditor de Doble Check (Fase 2) con memoria por hilo, compresión WebP de capturas y 15 perfiles de proyecto editables.
- **Stack:** Python 3.12 + FastAPI + `uvicorn` + `google-genai` + SQLite (`WAL`) + Pillow + SPA estática sin dependencias externas (`static/`).
- **Remoto GitHub:** `https://github.com/ebolanca/Prompter.git` (rama `main`)
- **Ruta local MSI:** `C:\Users\MSI Roberto\Documents\GitHub\Prompter`
- **Ruta exacta OMEN (`ssh omen`):** `/mnt/d/03_Trabajo/Prompter` (repo Git) y `/mnt/d/Docker/prompter/` (despliegue Docker Compose)
- **URLs operativas:** LAN `http://192.168.1.39:8088` (enlazado como `http://portatil-omen:8088`) y Tailscale HTTPS `https://portatil-omen.taila21332.ts.net:8443`
- **Contenedor Docker OMEN:** `prompter` (`127.0.0.1:8088->8088/tcp`, healthy)
- **Volúmenes y Cron OMEN:** SQLite en NVMe ext4 (`/home/roberto/data/prompter-db:/app/db`); capturas (`/mnt/d/Docker/prompter/data:/app/uploads`); cron diario `04:15` (`/usr/bin/python3 /home/roberto/scripts/backup_prompter_db.py`).
- **Credenciales locales (NO versionar):** `.env` en `/mnt/d/Docker/prompter/` (clave Gemini API y secreto de sesión), `*.db` y capturas subidas.

## 2. Mapa de Arquitectura (Ficheros Clave)

| Ruta | Responsabilidad |
| :--- | :--- |
| `app/main.py` | API FastAPI: endpoints `/api/health`, `/api/models`, gestión de perfiles, hilos, turnos y autenticación. |
| `app/db.py` | Capa SQLite (`WAL`), esquema de los 15 perfiles de proyecto, hilos y turnos Fase 1 / Fase 2. |
| `app/prompts.py` | Plantillas de sistema Fase 1 (Arquitecto) y Fase 2 (Auditor) y recorte determinista de historial. |
| `app/gemini_client.py` | Cliente `google-genai`, listado en vivo de modelos (`caché 5 min`, fallback `3.5`) e inferencia. |
| `app/image_utils.py` | Procesamiento y validación de capturas adjuntas con Pillow. |
| `app/config.py` | Lectura de entorno, sesión segura adaptativa y versión `APP_VERSION` desde `package.json`. |
| `static/index.html` | Interfaz SPA de dos fases, selector alfabético de perfiles y visor de timeline. |
| `static/css/app.css` | Estilos y layout con scroll vertical estable en `.turns-timeline`. |
| `static/js/app.js` | Compresión `<canvas>` WebP (`1600px`/`0.80`) en `Ctrl + V`, `Ctrl + Enter` y copia en 1 clic. |
| `Dockerfile` | Empaquetado Python 3.12 + dependencias del microservicio `prompter`. |
| `docker-compose.yml` | Definición de servicio, puertos `127.0.0.1:8088` y volúmenes NVMe ext4 / capturas. |
| `package.json`, `requirements.txt` | Fuente única de `APP_VERSION` (`1.0.5`) y dependencias Python. |

## 3. Contratos de Datos y Dependencias Cruzadas

| Colección / Tabla / Endpoint | Dueño de escritura | Quién lo lee | Regla de contrato |
| :--- | :--- | :--- | :--- |
| SQLite `/app/db` (NVMe ext4, modo `WAL`) | `app/db.py` | `app/main.py`, `backup_prompter_db.py` | 15 perfiles ordenados alfabéticamente con `+ Nuevo Proyecto` al final y lectura previa de `ESTADO_PROYECTO.md`. |
| Respaldo `prompter_backup.db` | Cron `04:15` (`backup_prompter_db.py`) | Operaciones / recuperación | Backup consistente mediante API `.backup()` de SQLite; log en `/home/roberto/scripts/prompter_backup.log`. |
| `GET /api/health` | `app/main.py` | Docker healthcheck, diagnóstico | Devuelve estado y `APP_VERSION` leída exclusivamente desde `package.json` (`1.0.5`). |
| `GET /api/models` | `app/gemini_client.py` | `static/js/app.js` (`<datalist>`) | Consulta en vivo `client.models.list()` (caché `5 min`); solo modelos vigentes `3.5`/`4`. |
| Gemini API (externo) | `app/gemini_client.py` | `app/main.py` | Modelo por defecto `gemini-3.5-flash-lite`; recorte determinista sin llamadas IA extra. |
| `Dashboard_Global` | `Dashboard_Global` | Usuario final | Acceso directo a `http://portatil-omen:8088` con icono `fa-wand-magic-sparkles`. |

## 4. Comandos Operativos Validados

### Validación sintáctica local (solo lectura)

```bash
python -m py_compile app/main.py app/db.py app/prompts.py app/gemini_client.py app/image_utils.py app/config.py
node --check static/js/app.js
```

### Verificación de salud y cron backup en OMEN (solo lectura)

```bash
ssh omen "docker ps --format '{{.Names}} {{.Status}}' | grep prompter"
ssh omen "curl -s http://127.0.0.1:8088/api/health"
ssh omen "tail -n 10 /home/roberto/scripts/prompter_backup.log"
```

### Sincronización Git en OMEN (sin reconstruir contenedor salvo orden explícita)

```bash
ssh omen "git -C /mnt/d/03_Trabajo/Prompter pull --ff-only"
ssh omen "git -C /mnt/d/03_Trabajo/Prompter status -sb"
# Solo bajo orden explícita de despliegue:
# sincronizar /mnt/d/Docker/prompter/ y ejecutar docker compose up -d --build
```

### Verificación de versión local

```bash
node -p "require('./package.json').version"
```

## 5. Invariantes Críticas (Líneas Rojas)

- **Recorte determinista de historial:** Mantener últimos `3` turnos completos, truncado a `2.500` chars en turnos anteriores a `N-2` e imágenes solo del turno actual, sin llamadas extra a IA.
- **Modelos vigentes:** Mantener `gemini-3.5-flash-lite` por defecto y catálogo `3.5`/`4`; no reintroducir modelos `2.5`/`2.0` retirados.
- **Fuente única de versión y UX:** `APP_VERSION` leída siempre de `package.json`; mantener orden alfabético de perfiles con `+ Nuevo Proyecto` al final y scroll vertical de `.turns-timeline`.
- **SQLite en NVMe ext4:** Mantener `/home/roberto/data/prompter-db` en ext4 (nunca mover SQLite a NTFS `/mnt/d`).
- **Seguridad y secretos:** Cookie `HttpOnly; SameSite=Lax` con `secure` adaptativo (`https`/`X-Forwarded-Proto`); nunca subir `.env`, claves Gemini, `*.db` ni capturas a Git.

## 6. Estado Actual y Deuda Técnica Abierta

- [x] `v1.0.5` sincronizada en `main` entre MSI y OMEN, contenedor Docker `prompter` `healthy` en puerto `8088` y cron backup `04:15` activo.
- [ ] Validar en uso real un ciclo completo Fase 1 → Fase 2 con captura pegada por `Ctrl + V` y compresión WebP.
- [ ] Revisar periódicamente los logs del backup diario (`/home/roberto/scripts/prompter_backup.log`).
- [ ] Eliminar o archivar el fichero `BITACORA_DIARIA.md` local del repo si quedó obsoleto frente a la bitácora global `C:\Users\MSI Roberto\Documents\GitHub\BITACORA_DIARIA.md`.
