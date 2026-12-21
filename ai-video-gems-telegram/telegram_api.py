import os
from typing import Optional

import httpx


def get_bot_token() -> str:
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def _api_url(method: str) -> str:
    token = get_bot_token()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN təyin edilməyib.")
    return f"https://api.telegram.org/bot{token}/{method}"


async def create_stars_invoice_link(
    title: str,
    description: str,
    payload: str,
    stars_amount: int,
) -> str:
    """
    Telegram Stars (XTR) üçün rəsmi ödəniş linki yaradır.
    XTR üçün provider_token boş sətir ("") olmalıdır.
    """
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            _api_url("createInvoiceLink"),
            json={
                "title": title[:32],
                "description": description[:255],
                "payload": payload,
                "provider_token": "",
                "currency": "XTR",
                "prices": [{"label": title[:32], "amount": int(stars_amount)}],
            },
        )
        data = resp.json()
        if not resp.is_success or not data.get("ok"):
            raise RuntimeError(
                f"Telegram Stars invoice yaradıla bilmədi: {data.get('description', resp.text[:160])}"
            )
        return data["result"]


async def answer_pre_checkout_query(
    pre_checkout_query_id: str,
    ok: bool,
    error_message: Optional[str] = None,
) -> None:
    payload = {"pre_checkout_query_id": pre_checkout_query_id, "ok": ok}
    if not ok and error_message:
        payload["error_message"] = error_message[:180]
    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(_api_url("answerPreCheckoutQuery"), json=payload)


async def send_message(
    chat_id: int,
    text: str,
    reply_markup: Optional[dict] = None,
    parse_mode: Optional[str] = "HTML",
) -> None:
    if not get_bot_token() or not chat_id:
        return
    body = {"chat_id": chat_id, "text": text}
    if parse_mode:
        body["parse_mode"] = parse_mode
    if reply_markup:
        body["reply_markup"] = reply_markup
    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(_api_url("sendMessage"), json=body)


async def answer_callback_query(callback_query_id: str, text: str, show_alert: bool = False) -> None:
    if not get_bot_token():
        return
    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(
            _api_url("answerCallbackQuery"),
            json={
                "callback_query_id": callback_query_id,
                "text": text[:190],
                "show_alert": show_alert,
            },
        )


async def edit_message_text(chat_id: int, message_id: int, text: str) -> None:
    if not get_bot_token():
        return
    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(
            _api_url("editMessageText"),
            json={
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "parse_mode": "HTML",
            },
        )


async def send_photo_bytes(
    chat_id: int,
    image_bytes: bytes,
    filename: str,
    caption: str,
    mime_type: str = "image/png",
) -> None:
    if not get_bot_token() or not chat_id:
        return
    async with httpx.AsyncClient(timeout=45.0) as client:
        await client.post(
            _api_url("sendPhoto"),
            data={"chat_id": str(chat_id), "caption": caption[:1000]},
            files={"photo": (filename, image_bytes, mime_type)},
        )


async def set_webhook(webhook_url: str, secret_token: str) -> dict:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            _api_url("setWebhook"),
            json={
                "url": webhook_url,
                "secret_token": secret_token,
                "allowed_updates": ["message", "pre_checkout_query", "callback_query"],
            },
        )
        return resp.json()


async def get_webhook_info() -> dict:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(_api_url("getWebhookInfo"))
        return resp.json()
