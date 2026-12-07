import io
import uuid
from pathlib import Path
from PIL import Image, ImageOps
from fastapi import HTTPException
from app.config import UPLOADS_DIR, MAX_IMAGE_BYTES, MAX_IMAGE_SIDE


def save_optimized_image(raw_bytes: bytes) -> dict:
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Imagen vacía.")
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Imagen demasiado grande (máximo 5 MB).")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img = ImageOps.exif_transpose(img)
    except Exception:
        raise HTTPException(status_code=400, detail="Archivo de imagen inválido o corrupto.")

    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")

    w, h = img.size
    if max(w, h) > MAX_IMAGE_SIDE:
        img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
        w, h = img.size

    out_buf = io.BytesIO()
    img.save(out_buf, format="WEBP", quality=80, method=4)
    webp_bytes = out_buf.getvalue()

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.webp"
    dest: Path = UPLOADS_DIR / filename
    dest.write_bytes(webp_bytes)

    return {
        "mime_type": "image/webp",
        "width": w,
        "height": h,
        "size_bytes": len(webp_bytes),
        "file_path": filename,
        "bytes": webp_bytes,
    }


def load_attachment_bytes(file_path: str) -> bytes:
    safe_name = Path(file_path).name
    full = UPLOADS_DIR / safe_name
    if not full.exists():
        return b""
    return full.read_bytes()
