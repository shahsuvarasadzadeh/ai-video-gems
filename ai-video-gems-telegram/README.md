# Almaz AI Studio — Telegram Mini App (v2)

Yeni editorial dizayna malik, **Google Gemini AI** şəkil generasiyası və **Telegram ödənişləri (Telegram Stars + Telegram Wallet / TON)** ilə işləyən Telegram Mini App.

## Əsas Yeniliklər (v2)
- **Yeni vizual dizayn:** İsti alabaster/krem fon, espresso kartlar, korall CTA və zümrüd almaz nişanları ilə tam yenilənmiş mobil interfeys.
- **Şablon kataloqu (HelgaNeuro məntiqində):** Kateqoriyalı hazır foto şablonları, foto yükləmə (image-to-image / redaktə), ölçü (`1:1`, `3:4`, `9:16`, `16:9`) və keyfiyyət (`Standard` / `Pro HD`) seçimi.
- **Google Gemini AI inteqrasiyası:** Həm `gemini-*` (`generateContent`), həm də `imagen-*` (`predict`) modellərini dəstəkləyir. `MOCK_MODE=true` olduqda API açarı olmadan real PNG test şəkilləri yaradır.
- **Video bölməsi:** Hazır struktur və **"Tezliklə"** yol xəritəsi kimi göstərilir (`VIDEO_ENABLED=false`).
- **Telegram Ödənişləri:**
  - **Telegram Stars (`XTR`):** `createInvoiceLink` + webhook (`pre_checkout_query` və `successful_payment`) ilə tam avtomatik almaz yükləməsi.
  - **Telegram Wallet / TON (`@wallet`):** Unikal memo kodlu (`VG-...`) sifariş, `ton://transfer` və `t.me/wallet` linkləri, adminə Telegram-da `Təsdiqlə / Rədd et` düyməli bildiriş.
- **Avtomatik nəticə göndərmə:** Hazır şəkil həm Mini App qalereyasına düşür, həm də birbaşa istifadəçinin Telegram çatına göndərilir.

## Render.com Environment Variables
| Dəyişən | İzah |
| :--- | :--- |
| `MOCK_MODE` | Test üçün `true`, real Gemini üçün `false` |
| `GEMINI_API_KEY` | Google AI Studio-dan alınan API açarı |
| `GEMINI_IMAGE_MODEL` | Aktual şəkil modeli (məs: `gemini-2.5-flash-image`) |
| `TELEGRAM_BOT_TOKEN` | `@BotFather`-dən alınan bot tokeni |
| `TON_WALLET_ADDRESS` | Telegram Wallet / TON ünvanınız |
| `ADMIN_TELEGRAM_ID` | TON ödənişlərini təsdiqləyən öz Telegram ID-niz |
| `ADMIN_SECRET` | Admin API açarı (istəyə bağlı) |
| `ALLOW_TEST_TOPUP` | Test üçün `true`, canlı istifadədə `false` |

> Qeyd: Şəxsi istifadə üçün alınan Google/Gemini abunəliyi API açarı kimi qoşula bilmir. Real şəkil generasiyası üçün **Google AI Studio** hesabından API açarı (`GEMINI_API_KEY`) yaratmaq lazımdır.
