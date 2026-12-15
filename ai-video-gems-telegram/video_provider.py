import asyncio
import os
from typing import Callable, Optional
import httpx

SAMPLE_VIDEOS = [
    "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4",
    "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerEscapes.mp4",
]


async def generate_video(
    prompt: str,
    image_url: Optional[str],
    model: str,
    duration: int,
    on_processing: Optional[Callable[[], None]] = None,
) -> str:
    mock_mode = os.getenv("MOCK_MODE", "true").lower() == "true"

    if mock_mode:
        await asyncio.sleep(1.5)
        if on_processing:
            on_processing()

        await asyncio.sleep(3.5)

        lower_prompt = prompt.lower()
        if any(word in lower_prompt for word in ("xəta", "xeta", "error", "fail")):
            raise RuntimeError("Simulyasiya edilmiş AI API xətası: Video generasiyası uğursuz oldu.")

        return SAMPLE_VIDEOS[0] if model == "standard" else SAMPLE_VIDEOS[1]

    api_url = os.getenv("VIDEO_API_URL", "").strip()
    api_key = os.getenv("VIDEO_API_KEY", "").strip()

    if not api_url or not api_key:
        raise RuntimeError("VIDEO_API_URL və ya VIDEO_API_KEY təyin edilməyib.")

    if on_processing:
        on_processing()

    payload = {
        "prompt": prompt,
        "model": model,
        "duration": duration,
    }
    if image_url:
        payload["image_url"] = image_url

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(api_url, json=payload, headers=headers)
        if response.status_code >= 400:
            raise RuntimeError(f"AI API xətası ({response.status_code}): {response.text[:250]}")

        data = response.json()
        video_url = (
            data.get("video_url")
            or data.get("url")
            or (data.get("video") or {}).get("url")
            or (data.get("output") or {}).get("video_url")
        )
        if not video_url:
            raise RuntimeError("AI API cavabında video URL tapılmadı.")

        return video_url
