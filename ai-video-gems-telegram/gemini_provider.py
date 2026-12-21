import asyncio
import base64
import os
import struct
import zlib
from typing import Callable, Optional, Tuple

import httpx

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
CLOUDFLARE_API_BASE = "https://api.cloudflare.com/client/v4/accounts"
DEFAULT_CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"

ASPECT_DIMENSIONS = {
    "1:1": (512, 512),
    "3:4": (432, 576),
    "9:16": (360, 640),
    "16:9": (640, 360),
}


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        return (40, 35, 32)
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def create_mock_png(aspect_ratio: str, palette: list[str]) -> bytes:
    """MOCK_MODE=true üçün əlavə kitabxanasız real PNG test şəkli yaradır."""
    width, height = ASPECT_DIMENSIONS.get(aspect_ratio, (512, 512))
    c1 = _hex_to_rgb(palette[0] if len(palette) > 0 else "#1B1A18")
    c2 = _hex_to_rgb(palette[1] if len(palette) > 1 else "#EA4C2B")
    c3 = _hex_to_rgb(palette[2] if len(palette) > 2 else "#F6C28B")

    cx, cy = width * 0.5, height * 0.48
    min_dim = min(width, height)

    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)
        ty = y / max(1, height - 1)
        for x in range(width):
            tx = x / max(1, width - 1)
            mix = 0.55 * ty + 0.45 * tx
            r = int(c1[0] * (1 - mix) + c2[0] * mix)
            g = int(c1[1] * (1 - mix) + c2[1] * mix)
            b = int(c1[2] * (1 - mix) + c2[2] * mix)

            dx = abs(x - cx)
            dy = abs(y - cy)
            dist = (dx / (min_dim * 0.24)) + (dy / (min_dim * 0.30))
            if dist < 1.0:
                glow = max(0.0, 1.0 - dist) ** 0.7
                r = int(r * (1 - glow * 0.8) + c3[0] * (glow * 0.8))
                g = int(g * (1 - glow * 0.8) + c3[1] * (glow * 0.8))
                b = int(b * (1 - glow * 0.8) + c3[2] * (glow * 0.8))
            elif 1.06 < dist < 1.11:
                r = min(255, int(r * 0.7 + c3[0] * 0.3))
                g = min(255, int(g * 0.7 + c3[1] * 0.3))
                b = min(255, int(b * 0.7 + c3[2] * 0.3))

            raw_rows.extend((r, g, b))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def build_final_prompt(
    template: dict,
    user_prompt: str,
    quality: str,
    aspect_ratio: str,
    has_photo: bool,
) -> str:
    parts = [template["prompt_prefix"]]
    if user_prompt.strip():
        parts.append(f"Additional user instructions: {user_prompt.strip()}.")
    if quality == "pro":
        parts.append("Extra fine detail, studio-grade color balance, crisp micro-textures.")
    if has_photo:
        parts.append("Use the attached reference photo as the primary subject/inspiration.")
    parts.append(f"Compose strictly for aspect ratio {aspect_ratio}. Do not add watermarks or text.")
    return " ".join(parts)


def _extract_gemini_image(data: dict) -> Optional[Tuple[bytes, str]]:
    candidates = data.get("candidates") or []
    for candidate in candidates:
        content = candidate.get("content") or {}
        parts = content.get("parts") or []
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                raw = base64.b64decode(inline["data"])
                return raw, mime
    return None


def _extract_gemini_text(data: dict) -> str:
    texts = []
    for candidate in data.get("candidates") or []:
        for part in (candidate.get("content") or {}).get("parts") or []:
            if part.get("text"):
                texts.append(part["text"])
    return " ".join(texts).strip()


def _format_api_error(status_code: int, body_text: str, model_name: str) -> str:
    short = (body_text or "")[:280].replace("\n", " ")
    if status_code in (401, 403):
        return f"GEMINI_API_KEY etibarsızdır və ya icazə yoxdur ({status_code})."
    if status_code == 404:
        return (
            f"'{model_name}' modeli tapılmadı (404). Render-də GEMINI_IMAGE_MODEL dəyişənini "
            "Google AI Studio-dakı aktual şəkil modeli adı ilə yeniləyin."
        )
    if status_code == 429:
        return "Gemini API limitinə çatıldı və ya balans/kvota bitib (429)."
    return f"Gemini API xətası ({status_code}): {short}"


async def _generate_with_cloudflare(
    account_id: str,
    api_token: str,
    template: dict,
    user_prompt: str,
    quality: str,
    aspect_ratio: str,
    on_processing: Optional[Callable[[], None]] = None,
) -> Tuple[bytes, str, str]:
    model_name = os.getenv("CLOUDFLARE_IMAGE_MODEL", DEFAULT_CF_MODEL).strip() or DEFAULT_CF_MODEL
    url = f"{CLOUDFLARE_API_BASE}/{account_id}/ai/run/{model_name}"

    final_prompt = build_final_prompt(
        template=template,
        user_prompt=user_prompt,
        quality=quality,
        aspect_ratio=aspect_ratio,
        has_photo=False,
    )[:1900]

    steps = 8 if quality == "pro" else 4
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "prompt": final_prompt,
        "steps": steps,
    }

    if on_processing:
        on_processing()

    async with httpx.AsyncClient(timeout=90.0) as client:
        resp = await client.post(url, headers=headers, json=payload)

    if resp.status_code in (401, 403):
        raise RuntimeError(
            f"Cloudflare icazə xətası ({resp.status_code}). Render-də CLOUDFLARE_ACCOUNT_ID və "
            "CLOUDFLARE_API_TOKEN dəyərlərini yoxlayın."
        )
    if resp.status_code == 429:
        raise RuntimeError("Cloudflare gündəlik pulsuz limitinə (10,000 Neuron) çatıldı.")
    if resp.status_code >= 400:
        short = (resp.text or "")[:240].replace("\n", " ")
        raise RuntimeError(f"Cloudflare xətası ({resp.status_code}): {short}")

    content_type = (resp.headers.get("content-type") or "").lower()
    if content_type.startswith("image/"):
        mime = content_type.split(";", 1)[0].strip() or "image/jpeg"
        return resp.content, mime, model_name

    data = resp.json()
    if not data.get("success", False):
        errs = data.get("errors") or []
        msg = errs[0].get("message", "Naməlum xəta") if errs else "Sorğu uğursuz oldu."
        raise RuntimeError(f"Cloudflare xətası: {msg}")

    image_b64 = (data.get("result") or {}).get("image")
    if not image_b64:
        raise RuntimeError("Cloudflare cavabında şəkil tapılmadı.")

    img_bytes = base64.b64decode(image_b64)
    return img_bytes, "image/jpeg", model_name


async def generate_image_with_gemini(
    template: dict,
    user_prompt: str,
    quality: str,
    aspect_ratio: str,
    input_image_b64: Optional[str] = None,
    input_mime_type: Optional[str] = None,
    on_processing: Optional[Callable[[], None]] = None,
) -> Tuple[bytes, str, str]:
    mock_mode = os.getenv("MOCK_MODE", "true").lower() == "true"
    if mock_mode:
        await asyncio.sleep(1.0)
        if on_processing:
            on_processing()
        await asyncio.sleep(2.2)

        lower = (user_prompt or "").lower()
        if any(w in lower for w in ("xəta", "xeta", "error", "fail")):
            raise RuntimeError("Simulyasiya edilmiş xəta (almaz geri qaytarıldı).")

        png_bytes = create_mock_png(aspect_ratio, template.get("palette", []))
        return png_bytes, "image/png", "mock-studio"

    cf_account = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if cf_account and cf_token:
        return await _generate_with_cloudflare(
            account_id=cf_account,
            api_token=cf_token,
            template=template,
            user_prompt=user_prompt,
            quality=quality,
            aspect_ratio=aspect_ratio,
            on_processing=on_processing,
        )

    model_name = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image").strip() or "gemini-2.5-flash-image"
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Şəkil AI açarı təyin edilməyib. Render-də CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN "
            "və ya GEMINI_API_KEY əlavə edin."
        )

    final_prompt = build_final_prompt(
        template=template,
        user_prompt=user_prompt,
        quality=quality,
        aspect_ratio=aspect_ratio,
        has_photo=bool(input_image_b64),
    )

    if on_processing:
        on_processing()

    async with httpx.AsyncClient(timeout=120.0) as client:
        if model_name.lower().startswith("imagen-"):
            url = f"{GEMINI_API_BASE}/{model_name}:predict?key={api_key}"
            payload = {
                "instances": [{"prompt": final_prompt}],
                "parameters": {
                    "sampleCount": 1,
                    "aspectRatio": aspect_ratio,
                },
            }
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(_format_api_error(resp.status_code, resp.text, model_name))
            data = resp.json()
            predictions = data.get("predictions") or []
            if not predictions or not predictions[0].get("bytesBase64Encoded"):
                raise RuntimeError("Imagen cavabında şəkil məlumatı tapılmadı.")
            raw = base64.b64decode(predictions[0]["bytesBase64Encoded"])
            mime = predictions[0].get("mimeType") or "image/png"
            return raw, mime, model_name

        url = f"{GEMINI_API_BASE}/{model_name}:generateContent?key={api_key}"
        parts = [{"text": final_prompt}]
        if input_image_b64:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": input_mime_type or "image/jpeg",
                        "data": input_image_b64,
                    }
                }
            )

        payload_with_aspect = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "responseModalities": ["TEXT", "IMAGE"],
                "imageConfig": {"aspectRatio": aspect_ratio},
            },
        }
        resp = await client.post(url, json=payload_with_aspect)

        if resp.status_code == 400 and "imageConfig" in resp.text:
            payload_fallback = {
                "contents": [{"parts": parts}],
                "generationConfig": {
                    "responseModalities": ["TEXT", "IMAGE"],
                },
            }
            resp = await client.post(url, json=payload_fallback)

        if resp.status_code >= 400:
            raise RuntimeError(_format_api_error(resp.status_code, resp.text, model_name))

        data = resp.json()
        block_reason = (data.get("promptFeedback") or {}).get("blockReason")
        if block_reason:
            raise RuntimeError(f"Sorğu təhlükəsizlik filtri tərəfindən bloklandı ({block_reason}).")

        extracted = _extract_gemini_image(data)
        if not extracted:
            note = _extract_gemini_text(data)
            if note:
                raise RuntimeError(f"Model şəkil əvəzinə mətn qaytardı: {note[:180]}")
            raise RuntimeError("Gemini cavabında şəkil tapılmadı. Fərqli prompt və ya model yoxlayın.")

        raw, mime = extracted
        return raw, mime, model_name
