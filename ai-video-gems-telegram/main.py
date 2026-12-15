import hashlib
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import parse_qsl

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

import database as db
from video_provider import generate_video

PRICE_TABLE = {
    ("standard", 5): 10,
    ("standard", 10): 18,
    ("pro", 5): 20,
    ("pro", 10): 35,
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="AI Video Gems Telegram Mini App", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"


def parse_and_verify_telegram_init_data(init_data: str) -> dict:
    """
    Telegram WebApp initData sətrini oxuyur.
    TELEGRAM_BOT_TOKEN təyin edilibsə, kriptoqrafik HMAC-SHA256 imzasını yoxlayır.
    """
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


def get_current_user(
    x_telegram_init_data: Optional[str] = Header(default=None),
) -> dict:
    """
    Telegram içindən açıldıqda həmin istifadəçinin öz hesabını gətirir/yaradır.
    Adi brauzerdən açıldıqda isə test üçün demo hesabı qaytarır.
    """
    if x_telegram_init_data and x_telegram_init_data.strip():
        tg_user = parse_and_verify_telegram_init_data(x_telegram_init_data.strip())
        tg_id = int(tg_user["id"])
        username = tg_user.get("username") or f"user_{tg_id}"
        first = tg_user.get("first_name", "")
        last = tg_user.get("last_name", "")
        full_name = f"{first} {last}".strip() or username
        return db.get_or_create_user(telegram_id=tg_id, username=username, full_name=full_name)

    return db.get_or_create_user(
        telegram_id=0,
        username="browser_preview",
        full_name="Brauzer Test İstifadəçisi",
    )


class PurchaseRequest(BaseModel):
    amount: int = Field(..., ge=1, le=10000, description="Alınacaq almaz sayı")
    reason: Optional[str] = Field(default="Test paket alışı", max_length=120)


class CreateVideoRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=1000)
    image_url: Optional[str] = Field(default=None, max_length=1000)
    model: Literal["standard", "pro"] = "standard"
    duration: Literal[5, 10] = 5


async def process_video_job(
    job_id: int,
    prompt: str,
    image_url: Optional[str],
    model: str,
    duration: int,
) -> None:
    try:
        video_url = await generate_video(
            prompt=prompt,
            image_url=image_url,
            model=model,
            duration=duration,
            on_processing=lambda: db.mark_job_processing(job_id),
        )
        db.complete_job(job_id, video_url)
    except Exception as exc:
        db.fail_job_and_refund(job_id, str(exc))


@app.get("/")
def serve_frontend():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def api_health():
    return {
        "status": "ok",
        "mock_mode": os.getenv("MOCK_MODE", "true").lower() == "true",
        "telegram_verified": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
    }


@app.get("/api/user")
def api_get_user(user: dict = Depends(get_current_user)):
    return user


@app.post("/api/gems/purchase")
def api_purchase_gems(payload: PurchaseRequest, user: dict = Depends(get_current_user)):
    try:
        updated_user = db.add_gems(
            user_id=user["id"],
            amount=payload.amount,
            reason=payload.reason or "Almaz alışı (simulyasiya)",
        )
        return {
            "message": f"{payload.amount} almaz balansınıza əlavə edildi.",
            "user": updated_user,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/videos", status_code=202)
def api_create_video(
    payload: CreateVideoRequest,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
):
    gems_cost = PRICE_TABLE[(payload.model, payload.duration)]
    clean_image_url = payload.image_url.strip() if payload.image_url else None

    try:
        job = db.deduct_gems_and_create_job(
            user_id=user["id"],
            prompt=payload.prompt.strip(),
            image_url=clean_image_url or None,
            model=payload.model,
            duration=payload.duration,
            gems_cost=gems_cost,
        )
    except ValueError as exc:
        code = str(exc)
        if code == "INSUFFICIENT_GEMS":
            raise HTTPException(
                status_code=402,
                detail=f"Balans kifayət etmir. Bu video üçün {gems_cost} almaz lazımdır.",
            )
        if code == "USER_NOT_FOUND":
            raise HTTPException(status_code=404, detail="İstifadəçi tapılmadı.")
        raise HTTPException(status_code=400, detail=code)

    background_tasks.add_task(
        process_video_job,
        job["id"],
        job["prompt"],
        job["image_url"],
        job["model"],
        job["duration"],
    )

    updated_user = db.get_user_by_id(user["id"])
    return {
        "job": job,
        "gems_balance": updated_user["gems_balance"],
    }


@app.get("/api/videos")
def api_list_videos(user: dict = Depends(get_current_user)):
    return {"videos": db.list_jobs(user["id"])}


@app.get("/api/videos/{job_id}")
def api_get_video(job_id: int, user: dict = Depends(get_current_user)):
    job = db.get_job(job_id, user["id"])
    if not job:
        raise HTTPException(status_code=404, detail="Video tapşırığı tapılmadı.")
    return job


@app.get("/api/transactions")
def api_list_transactions(user: dict = Depends(get_current_user)):
    return {"transactions": db.list_transactions(user["id"])}
