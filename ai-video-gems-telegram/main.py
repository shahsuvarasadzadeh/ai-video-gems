import base64
import hashlib
import hmac
import html
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import parse_qsl, quote

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

load_dotenv()

import catalog
import database as db
import telegram_api as tg_api
from gemini_provider import generate_image_with_gemini

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("almaz-ai-studio")

STATIC_DIR = Path(__file__).parent / "static"
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "media"))
MEDIA_FILENAME_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
MAX_UPLOAD_BYTES = 6 * 1024 * 1024  # 6 MB

EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}


def get_public_base_url() -> str:
    return (
        os.getenv("PUBLIC_BASE_URL", "").strip()
        or os.getenv("RENDER_EXTERNAL_URL", "").strip()
    ).rstrip("/")


def get_webhook_secret() -> str:
    explicit = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if explicit:
        return explicit
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not bot_token:
        return ""
    return hashlib.sha256(f"{bot_token}:almaz-webhook-v2".encode("utf-8")).hexdigest()[:32]


def is_mock_mode() -> bool:
    return os.getenv("MOCK_MODE", "true").lower() == "true"


def is_test_topup_enabled() -> bool:
    return os.getenv("ALLOW_TEST_TOPUP", "false").lower() == "true"


def is_video_enabled() -> bool:
    return os.getenv("VIDEO_ENABLED", "false").lower() == "true"


def get_ton_wallet_address() -> str:
    return os.getenv("TON_WALLET_ADDRESS", "").strip()


def get_admin_telegram_id() -> Optional[int]:
    raw = os.getenv("ADMIN_TELEGRAM_ID", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def get_welcome_bonus() -> int:
    try:
        return max(0, int(os.getenv("WELCOME_BONUS_GEMS", "15")))
    except ValueError:
        return 15


def build_ton_transfer_link(wallet_address: str, ton_amount: float, memo: str) -> str:
    nanotons = int(round(ton_amount * 1_000_000_000))
    return f"ton://transfer/{wallet_address}?amount={nanotons}&text={quote(memo)}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    db.init_db()

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    base_url = get_public_base_url()
    if bot_token and base_url.startswith("https://"):
        try:
            res = await tg_api.set_webhook(f"{base_url}/api/telegram/webhook", get_webhook_secret())
            logger.info("Telegram webhook quraşdırılma nəticəsi: %s", res)
        except Exception as exc:
            logger.warning("Webhook avtomatik quraşdırıla bilmədi: %s", exc)
    yield


app = FastAPI(title="Almaz AI Studio — Telegram Mini App", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def parse_and_verify_telegram_init_data(init_data: str) -> dict:
    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

    if bot_token:
        if not received_hash:
            raise HTTPException(status_code=401, detail="Telegram imza məlumatı (hash) tapılmadı.")
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        calculated_hash = hmac.new(
            secret_key, data_check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(calculated_hash, received_hash):
            raise HTTPException(status_code=401, detail="Etibarsız Telegram sessiyası.")

    user_raw = parsed.get("user")
    if not user_raw:
        raise HTTPException(status_code=401, detail="Telegram istifadəçi məlumatı tapılmadı.")

    try:
        return json.loads(user_raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Telegram user JSON formatı yanlışdır.")


def get_current_user(x_telegram_init_data: Optional[str] = Header(default=None)) -> dict:
    if x_telegram_init_data and x_telegram_init_data.strip():
        tg_user = parse_and_verify_telegram_init_data(x_telegram_init_data.strip())
        tg_id = int(tg_user["id"])
        username = tg_user.get("username") or f"user_{tg_id}"
        first = tg_user.get("first_name", "")
        last = tg_user.get("last_name", "")
        full_name = f"{first} {last}".strip() or username
        return db.get_or_create_user(
            telegram_id=tg_id,
            username=username,
            full_name=full_name,
            welcome_bonus=get_welcome_bonus(),
        )

    bot_token_set = bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip())
    allow_preview = os.getenv("ALLOW_BROWSER_PREVIEW", "").lower() == "true"
    if bot_token_set and not is_mock_mode() and not allow_preview:
        raise HTTPException(
            status_code=401,
            detail="Zəhmət olmasa tətbiqi Telegram botunun içindən açın.",
        )

    return db.get_or_create_user(
        telegram_id=0,
        username="studio_preview",
        full_name="Brauzer Önizləmə",
        welcome_bonus=get_welcome_bonus(),
    )


def verify_admin_secret(x_admin_secret: Optional[str] = Header(default=None)) -> None:
    expected = os.getenv("ADMIN_SECRET", "").strip()
    if not expected or not x_admin_secret or not hmac.compare_digest(x_admin_secret, expected):
        raise HTTPException(status_code=403, detail="Admin icazəsi yoxdur.")


def decode_data_url_image(data_url: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    if not data_url:
        return None, None
    cleaned = data_url.strip()
    if not cleaned:
        return None, None

    if cleaned.startswith("data:"):
        match = re.match(r"^data:(image/(?:jpeg|jpg|png|webp));base64,(.+)$", cleaned, re.DOTALL)
        if not match:
            raise HTTPException(status_code=400, detail="Şəkil formatı JPEG, PNG və ya WEBP olmalıdır.")
        mime = "image/jpeg" if match.group(1) == "image/jpg" else match.group(1)
        b64 = re.sub(r"\s+", "", match.group(2))
    else:
        mime = "image/jpeg"
        b64 = re.sub(r"\s+", "", cleaned)

    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Yüklənən şəkil məlumatı korlanıb.")

    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Şəkil ölçüsü maksimum 6 MB ola bilər.")

    return base64.b64encode(raw).decode("ascii"), mime


class GenerateImageRequest(BaseModel):
    template_id: str = Field(default="custom_image", max_length=60)
    prompt: str = Field(default="", max_length=1000)
    quality: Literal["standard", "pro"] = "standard"
    aspect_ratio: Literal["1:1", "3:4", "9:16", "16:9"] = "1:1"
    image_data_url: Optional[str] = None


class CreateOrderRequest(BaseModel):
    pack_id: str = Field(..., max_length=40)


class TonConfirmSentRequest(BaseModel):
    sender_note: str = Field(default="", max_length=250)


class TestTopupRequest(BaseModel):
    pack_id: str = Field(default="start", max_length=40)


async def process_image_job(
    job_id: int,
    telegram_id: int,
    template: dict,
    user_prompt: str,
    quality: str,
    aspect_ratio: str,
    input_b64: Optional[str],
    input_mime: Optional[str],
) -> None:
    try:
        img_bytes, mime_type, model_used = await generate_image_with_gemini(
            template=template,
            user_prompt=user_prompt,
            quality=quality,
            aspect_ratio=aspect_ratio,
            input_image_b64=input_b64,
            input_mime_type=input_mime,
            on_processing=lambda: db.mark_job_processing(job_id),
        )

        ext = EXT_BY_MIME.get(mime_type, ".png")
        filename = f"job_{job_id}{ext}"
        file_path = MEDIA_DIR / filename
        file_path.write_bytes(img_bytes)

        result_url = f"/api/media/{filename}"
        db.complete_job(job_id, result_url, model_used=model_used)

        if telegram_id > 0 and os.getenv("TELEGRAM_BOT_TOKEN", "").strip():
            caption = f"✨ {template['title']} (#{job_id}) hazırdır!"
            if user_prompt.strip():
                caption += f"\n{user_prompt.strip()[:160]}"
            try:
                await tg_api.send_photo_bytes(
                    chat_id=telegram_id,
                    image_bytes=img_bytes,
                    filename=filename,
                    caption=caption,
                    mime_type=mime_type,
                )
            except Exception as exc:
                logger.warning("Şəkil Telegram çatına göndərilmədi: %s", exc)
    except Exception as exc:
        logger.exception("Şəkil generasiyası xətası (job #%s)", job_id)
        db.fail_job_and_refund(job_id, str(exc))


@app.get("/")
def serve_frontend():
    return FileResponse(STATIC_DIR / "index.html")


@app.head("/")
def head_root():
    return JSONResponse(content={"ok": True})


@app.get("/api/health")
def api_health():
    return {
        "status": "ok",
        "mock_mode": is_mock_mode(),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "gemini_image_model": os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image"),
        "stars_enabled": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
        "ton_enabled": bool(get_ton_wallet_address()),
        "test_topup_enabled": is_test_topup_enabled(),
        "video_enabled": is_video_enabled(),
        "public_url_configured": bool(get_public_base_url()),
    }


@app.get("/api/catalog")
def api_catalog():
    ton_addr = get_ton_wallet_address()
    return {
        "categories": catalog.CATEGORIES,
        "templates": catalog.TEMPLATES,
        "aspect_ratios": catalog.ASPECT_RATIOS,
        "quality_options": catalog.QUALITY_OPTIONS,
        "video_roadmap": catalog.VIDEO_ROADMAP,
        "gem_packs": catalog.GEM_PACKS,
        "features": {
            "mock_mode": is_mock_mode(),
            "gemini_ready": bool(os.getenv("GEMINI_API_KEY", "").strip()) or is_mock_mode(),
            "video_enabled": is_video_enabled(),
            "stars_enabled": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
            "ton_enabled": bool(ton_addr),
            "ton_wallet_address": ton_addr,
            "wallet_bot_url": "https://t.me/wallet",
            "test_topup_enabled": is_test_topup_enabled(),
        },
    }


@app.get("/api/media/{filename}")
def api_serve_media(filename: str):
    if not MEDIA_FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Yanlış fayl adı.")
    file_path = MEDIA_DIR / filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Şəkil tapılmadı.")
    return FileResponse(file_path)


@app.get("/api/user")
def api_get_user(user: dict = Depends(get_current_user)):
    return user


@app.post("/api/images/generate", status_code=202)
def api_generate_image(
    payload: GenerateImageRequest,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
):
    template = catalog.get_template(payload.template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Seçilmiş şablon tapılmadı.")

    input_b64, input_mime = decode_data_url_image(payload.image_data_url)
    clean_prompt = payload.prompt.strip()

    if template["id"] == "custom_image" and len(clean_prompt) < 3:
        raise HTTPException(status_code=400, detail="Sərbəst prompt üçün ən azı 3 hərf yazın.")
    if not clean_prompt and not input_b64 and template.get("photo_recommended"):
        raise HTTPException(
            status_code=400,
            detail="Bu şablon üçün öz şəklinizi yükləyin və ya qısa təsvir yazın.",
        )

    gems_cost = catalog.calculate_image_cost(template, payload.quality)
    model_label = "mock-studio" if is_mock_mode() else os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")

    try:
        job = db.deduct_gems_and_create_job(
            user_id=user["id"],
            job_type="image",
            template_id=template["id"],
            template_title=template["title"],
            prompt=clean_prompt or template["subtitle"],
            quality=payload.quality,
            aspect_ratio=payload.aspect_ratio,
            has_input_photo=bool(input_b64),
            model_used=model_label,
            gems_cost=gems_cost,
        )
    except ValueError as exc:
        if str(exc) == "INSUFFICIENT_GEMS":
            raise HTTPException(
                status_code=402,
                detail=f"Balans kifayət etmir. Bu şəkil üçün {gems_cost} almaz lazımdır.",
            )
        raise HTTPException(status_code=400, detail=str(exc))

    background_tasks.add_task(
        process_image_job,
        job["id"],
        int(user["telegram_id"]),
        template,
        clean_prompt,
        payload.quality,
        payload.aspect_ratio,
        input_b64,
        input_mime,
    )

    updated_user = db.get_user_by_id(user["id"])
    return {
        "job": job,
        "gems_balance": updated_user["gems_balance"],
    }


@app.post("/api/videos/generate")
def api_generate_video_disabled():
    raise HTTPException(
        status_code=503,
        detail="Video generasiyası tezliklə aktivləşdiriləcək. Hazırda şəkil bölməsindən istifadə edə bilərsiniz.",
    )


@app.get("/api/generations")
def api_list_generations(user: dict = Depends(get_current_user)):
    return {"items": db.list_jobs(user["id"])}


@app.get("/api/generations/{job_id}")
def api_get_generation(job_id: int, user: dict = Depends(get_current_user)):
    job = db.get_job(job_id, user["id"])
    if not job:
        raise HTTPException(status_code=404, detail="Tapşırıq tapılmadı.")
    return job


@app.get("/api/transactions")
def api_list_transactions(user: dict = Depends(get_current_user)):
    return {"transactions": db.list_transactions(user["id"])}


@app.get("/api/payments/orders")
def api_list_orders(user: dict = Depends(get_current_user)):
    return {"orders": db.list_orders_for_user(user["id"])}


@app.post("/api/payments/stars/create-invoice")
async def api_create_stars_invoice(
    payload: CreateOrderRequest,
    user: dict = Depends(get_current_user),
):
    pack = catalog.get_pack(payload.pack_id)
    if not pack:
        raise HTTPException(status_code=404, detail="Paket tapılmadı.")

    if not os.getenv("TELEGRAM_BOT_TOKEN", "").strip():
        raise HTTPException(
            status_code=503,
            detail="TELEGRAM_BOT_TOKEN əlavə edilməyib. Render ayarlarından bot tokenini daxil edin.",
        )

    total_gems = int(pack["gems"]) + int(pack["bonus"])
    order = db.create_payment_order(
        user_id=user["id"],
        pack_id=pack["id"],
        pack_title=pack["title"],
        gems_amount=total_gems,
        payment_method="telegram_stars",
        currency="XTR",
        price_amount=float(pack["stars_price"]),
    )

    try:
        bonus_txt = f" (+{pack['bonus']} bonus)" if pack["bonus"] else ""
        invoice_link = await tg_api.create_stars_invoice_link(
            title=f"{total_gems} Almaz",
            description=f"{pack['title']}: {total_gems} almaz{bonus_txt} — Almaz AI Studio",
            payload=order["order_code"],
            stars_amount=int(pack["stars_price"]),
        )
        db.set_order_invoice_url(order["order_code"], invoice_link)
        order["invoice_url"] = invoice_link
    except Exception as exc:
        db.mark_order_status(order["order_code"], "failed")
        raise HTTPException(status_code=502, detail=str(exc))

    return {"invoice_link": invoice_link, "order": order}


@app.post("/api/payments/ton/create-order")
def api_create_ton_order(
    payload: CreateOrderRequest,
    user: dict = Depends(get_current_user),
):
    wallet_address = get_ton_wallet_address()
    if not wallet_address:
        raise HTTPException(
            status_code=503,
            detail="TON_WALLET_ADDRESS hələ təyin edilməyib. Render ayarlarında Telegram Cüzdan ünvanınızı yazın.",
        )

    pack = catalog.get_pack(payload.pack_id)
    if not pack:
        raise HTTPException(status_code=404, detail="Paket tapılmadı.")

    total_gems = int(pack["gems"]) + int(pack["bonus"])
    order = db.create_payment_order(
        user_id=user["id"],
        pack_id=pack["id"],
        pack_title=pack["title"],
        gems_amount=total_gems,
        payment_method="ton_wallet",
        currency="TON",
        price_amount=float(pack["ton_price"]),
    )

    ton_link = build_ton_transfer_link(wallet_address, float(pack["ton_price"]), order["order_code"])
    return {
        "order": order,
        "wallet_address": wallet_address,
        "ton_amount": pack["ton_price"],
        "memo": order["order_code"],
        "ton_link": ton_link,
        "wallet_bot_url": "https://t.me/wallet",
    }


@app.post("/api/payments/ton/{order_code}/confirm-sent")
async def api_confirm_ton_sent(
    order_code: str,
    payload: TonConfirmSentRequest,
    user: dict = Depends(get_current_user),
):
    try:
        order = db.mark_ton_order_awaiting_review(
            order_code=order_code,
            user_id=user["id"],
            sender_note=payload.sender_note.strip(),
        )
    except ValueError as exc:
        if str(exc) == "ORDER_NOT_FOUND":
            raise HTTPException(status_code=404, detail="Sifariş tapılmadı.")
        raise HTTPException(status_code=400, detail=str(exc))

    admin_id = get_admin_telegram_id()
    if admin_id and os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and order["status"] == "awaiting_review":
        safe_user = html.escape(f"{user['full_name']} (@{user['username']})")
        safe_note = html.escape(payload.sender_note.strip() or "qeyd yoxdur")
        msg = (
            f"💳 <b>Yeni Telegram Wallet (TON) ödəniş bildirişi</b>\n\n"
            f"• Sifariş: <code>{order['order_code']}</code>\n"
            f"• İstifadəçi: {safe_user}\n"
            f"• Paket: {html.escape(order['pack_title'])} ({order['gems_amount']} 💎)\n"
            f"• Məbləğ: <b>{order['price_amount']} TON</b>\n"
            f"• Qeyd/Tx: {safe_note}"
        )
        reply_markup = {
            "inline_keyboard": [
                [
                    {"text": "✅ Təsdiqlə (+Almaz)", "callback_data": f"approve_ton:{order['order_code']}"},
                    {"text": "❌ Rədd et", "callback_data": f"reject_ton:{order['order_code']}"},
                ]
            ]
        }
        try:
            await tg_api.send_message(admin_id, msg, reply_markup=reply_markup)
        except Exception as exc:
            logger.warning("Adminə TON bildirişi göndərilmədi: %s", exc)

    return {"order": order}


@app.post("/api/payments/test-topup")
def api_test_topup(payload: TestTopupRequest, user: dict = Depends(get_current_user)):
    if not is_test_topup_enabled():
        raise HTTPException(
            status_code=403,
            detail="Test yükləməsi deaktivdir. ALLOW_TEST_TOPUP=true edərək aktivləşdirə bilərsiniz.",
        )

    pack = catalog.get_pack(payload.pack_id) or catalog.GEM_PACKS[0]
    total_gems = int(pack["gems"]) + int(pack["bonus"])
    updated_user = db.add_gems_direct(
        user_id=user["id"],
        amount=total_gems,
        tx_type="purchase",
        reason=f"Test yükləməsi: {pack['title']} (+{total_gems} almaz)",
    )
    return {"user": updated_user, "added": total_gems}


@app.post("/api/admin/orders/{order_code}/approve")
async def api_admin_approve_order(order_code: str, _: None = Depends(verify_admin_secret)):
    newly_credited, order, updated_user = db.mark_order_paid_and_credit_gems(
        order_code=order_code,
        external_charge_id=f"admin:{order_code}",
        reason_prefix="TON ödənişi təsdiqləndi",
    )
    if not order:
        raise HTTPException(status_code=404, detail="Sifariş tapılmadı.")

    if newly_credited and updated_user and int(updated_user["telegram_id"]) > 0:
        try:
            await tg_api.send_message(
                int(updated_user["telegram_id"]),
                f"✅ Ödənişiniz təsdiqləndi! <b>+{order['gems_amount']} 💎</b> balansınıza əlavə edildi.\n"
                f"Cari balans: <b>{updated_user['gems_balance']} 💎</b>",
            )
        except Exception:
            pass

    return {"newly_credited": newly_credited, "order": order, "user": updated_user}


@app.get("/api/admin/webhook-status")
async def api_admin_webhook_status(_: None = Depends(verify_admin_secret)):
    return await tg_api.get_webhook_info()


@app.post("/api/telegram/webhook")
async def api_telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
):
    expected_secret = get_webhook_secret()
    if expected_secret:
        if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
            x_telegram_bot_api_secret_token, expected_secret
        ):
            raise HTTPException(status_code=403, detail="Etibarsız webhook secret.")

    update = await request.json()

    if "pre_checkout_query" in update:
        pcq = update["pre_checkout_query"]
        query_id = pcq["id"]
        order_code = pcq.get("invoice_payload", "")
        order = db.get_order_by_code(order_code)
        if not order:
            await tg_api.answer_pre_checkout_query(query_id, ok=False, error_message="Sifariş tapılmadı.")
        elif order["status"] == "paid":
            await tg_api.answer_pre_checkout_query(query_id, ok=False, error_message="Bu sifariş artıq ödənilib.")
        else:
            await tg_api.answer_pre_checkout_query(query_id, ok=True)
        return {"ok": True}

    message = update.get("message") or {}
    if "successful_payment" in message:
        sp = message["successful_payment"]
        order_code = sp.get("invoice_payload", "")
        charge_id = sp.get("telegram_payment_charge_id", "")
        chat_id = (message.get("chat") or {}).get("id")
        newly_credited, order, updated_user = db.mark_order_paid_and_credit_gems(
            order_code=order_code,
            external_charge_id=charge_id or None,
            reason_prefix="Telegram Stars ödənişi",
        )
        if newly_credited and chat_id and updated_user:
            await tg_api.send_message(
                chat_id,
                f"✨ Ödəniş uğurla alındı!\n"
                f"<b>+{order['gems_amount']} 💎</b> balansınıza əlavə olundu.\n"
                f"Cari balans: <b>{updated_user['gems_balance']} 💎</b>",
            )
        return {"ok": True}

    text = (message.get("text") or "").strip()
    if text.startswith("/start"):
        chat_id = (message.get("chat") or {}).get("id")
        base_url = get_public_base_url()
        reply_markup = None
        if base_url.startswith("https://"):
            reply_markup = {
                "inline_keyboard": [
                    [{"text": "✨ Almaz AI Studio-nu aç", "web_app": {"url": base_url}}]
                ]
            }
        await tg_api.send_message(
            chat_id,
            "Salam! <b>Almaz AI Studio</b>-ya xoş gəlmisiniz.\n\n"
            "📸 Hazır şablonlar və öz şəklinizlə AI foto yaradın.\n"
            "🎬 AI video bölməsi tezliklə açılacaq.\n"
            "💎 Ödəniş: Telegram Stars və Telegram Wallet (TON).",
            reply_markup=reply_markup,
        )
        return {"ok": True}

    if "callback_query" in update:
        cq = update["callback_query"]
        cq_id = cq["id"]
        from_id = (cq.get("from") or {}).get("id")
        data = cq.get("data") or ""
        msg_obj = cq.get("message") or {}
        msg_chat_id = (msg_obj.get("chat") or {}).get("id")
        msg_id = msg_obj.get("message_id")

        admin_id = get_admin_telegram_id()
        if not admin_id or from_id != admin_id:
            await tg_api.answer_callback_query(cq_id, "Bu əməliyyat yalnız admin üçündür.", show_alert=True)
            return {"ok": True}

        if data.startswith("approve_ton:"):
            order_code = data.split(":", 1)[1]
            newly_credited, order, updated_user = db.mark_order_paid_and_credit_gems(
                order_code=order_code,
                external_charge_id=f"tg_admin:{order_code}",
                reason_prefix="TON ödənişi təsdiqləndi",
            )
            if not order:
                await tg_api.answer_callback_query(cq_id, "Sifariş tapılmadı.", show_alert=True)
            elif newly_credited:
                await tg_api.answer_callback_query(cq_id, "Təsdiqləndi! Almaz əlavə edildi.")
                if msg_chat_id and msg_id:
                    await tg_api.edit_message_text(
                        msg_chat_id,
                        msg_id,
                        f"✅ <b>Təsdiqləndi:</b> <code>{order_code}</code> — +{order['gems_amount']} 💎",
                    )
                if updated_user and int(updated_user["telegram_id"]) > 0:
                    await tg_api.send_message(
                        int(updated_user["telegram_id"]),
                        f"✅ Telegram Wallet (TON) ödənişiniz təsdiqləndi!\n"
                        f"<b>+{order['gems_amount']} 💎</b> balansınıza əlavə edildi.",
                    )
            else:
                await tg_api.answer_callback_query(cq_id, "Artıq təsdiqlənib.", show_alert=True)

        elif data.startswith("reject_ton:"):
            order_code = data.split(":", 1)[1]
            order = db.mark_order_status(order_code, "cancelled")
            await tg_api.answer_callback_query(cq_id, "Sifariş rədd edildi.")
            if msg_chat_id and msg_id and order:
                await tg_api.edit_message_text(
                    msg_chat_id,
                    msg_id,
                    f"❌ <b>Rədd edildi:</b> <code>{order_code}</code>",
                )
        return {"ok": True}

    return {"ok": True}
