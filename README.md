# Raasta

**Voice-first city guide for migrants and students in Bengaluru who don't speak Kannada.**

Built solo for the Scaler x Wispr "India Runs on Voice" hackathon, Round 2.

Raasta has two voice-first modes across **11 Indian languages** (Hindi, Kannada, Marathi, Bengali, Tamil, Telugu, Malayalam, Gujarati, Punjabi, Odia, English):

1. **Get There** — speak your destination in any supported language. AI auto-detects the language you spoke and replies by voice and card in that **same language**: which bus or metro to take, where to board, where to get off, how long it takes, and the fare across **48 Bengaluru stops** (Indiranagar, Whitefield, Electronic City, HSR Layout, Bellandur, Airport, etc.). "Start Trip" speaks each upcoming stop in your language as you travel.
2. **Talk to Someone** — a split-screen live voice translator between your language and Kannada (or 8 Indian languages), for talking to auto drivers, shopkeepers, and conductors. Keeps a running transcript with 🔊 audio replay, plus **13 instant Kannada survival phrases** ("Will you go by meter?", "Stop here, please", "Do you take UPI?", etc.).

## Quick start

```bash
docker compose up --build
```

- App (nginx + API proxy): http://127.0.0.1:8080 (or http://localhost:8080)
- Backend API (direct): http://127.0.0.1:8000

No `.env` file is required. **Mode 1 and all 13 quick phrases work with zero API keys**, matching your spoken destination against bundled BMTC bus + Namma Metro route data for 48 Bengaluru stops. Copy `.env.example` to `.env` to add optional keys for AI language detection, Sarvam STT/TTS, and Mode 2 translation — any feature missing a key shows `"key not set"` in the UI instead of failing.

## Demo script (~2–3 min)

1. Open http://127.0.0.1:8080 — pick a language on first launch.
2. **Get There**: tap the mic and speak in Hindi (e.g., *"Indira Nagar jaana hai"*) or tap a destination chip. AI detects your language and replies in Hindi with mode, line, board stop, alight stop, ETA, and fare.
3. Tap **Start Trip** — the app voice-announces each stop along the route in your language, ending with arrival.
4. Switch to **Talk to Someone**: tap any of the 13 quick phrases (e.g., *"Will you go by meter?"*) to hear it spoken in Kannada, or use either mic for two-way voice translation.

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the data flow and fallback chain.

```
Browser (mobile-first static UI)
  ├─ MediaRecorder / Web Speech API (fallback when no key)
  └─ fetch() ──► nginx (:8080 /api/*) ──► FastAPI backend (:8000)
                                            ├─ /api/voice-plan-trip (Sarvam STT auto-detect + route + localized summary)
                                            ├─ /api/plan-trip       (48 stops, space/alias/Indic-script fuzzy match)
                                            ├─ /api/voice-translate (Sarvam STT → Translate → TTS)
                                            ├─ /api/translate       (Sarvam → Gemini → "key not set")
                                            ├─ /api/tts             (Sarvam Indic TTS)
                                            ├─ /api/stops           (48 Bengaluru stops)
                                            └─ /api/health          (key status)
```

## Tech stack

- **Backend**: FastAPI (Python 3.11), `sarvamai` SDK, `difflib` for fuzzy/alias destination matching, `httpx` for fallback calls.
- **Frontend**: Static HTML/CSS/JS served by `nginx:alpine`, mobile-first, no build step.
- **Optional third-party**: [Sarvam AI](https://sarvam.ai) (STT with auto language detection, translation, TTS) and Google Gemini (translation fallback).
- **Infra**: Two containers via `docker compose` — FastAPI (`:8000`) and nginx (`:8080`, proxying `/api/`).

## Project structure

```
backend/
  main.py              FastAPI app: AI language detection, route matching, STT/TTS/translation
  data/stops.json      48 Bengaluru stops + mock BMTC/Metro routes + English/Hindi aliases
  requirements.txt
  Dockerfile
frontend/
  index.html           11-language picker, mic UI, trip card, split-screen translator, 13 quick phrases
  app.js               MediaRecorder + Web Speech API wiring, API calls, localized trip simulation
  style.css
  nginx.conf           Single-port reverse proxy for /api/
Raasta-Pitch-Deck.pdf  Hackathon pitch deck
docker-compose.yml
.env.example
```

## API endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | GET | Reports `sarvam_configured` / `gemini_configured` |
| `/api/stops` | GET | Lists all 48 known stops + default origin (`Majestic`) |
| `/api/plan-trip` | POST | `{text, lang}` → matched route + localized summary |
| `/api/voice-plan-trip` | POST | Audio upload → Sarvam AI language auto-detect + matched route |
| `/api/translate` | POST | `{text, source_lang, target_lang}` → Sarvam, else Gemini, else `"key not set"` |
| `/api/voice-translate` | POST | Audio upload → STT (auto-detect) → Translate → TTS |
| `/api/tts` | POST | `{text, lang}` → Sarvam audio base64 |

## Environment variables (`.env`, optional)

| Variable | Effect when set |
|---|---|
| `SARVAM_API_KEY` | Enables Sarvam AI language detection, STT, translation, and Indic TTS |
| `GEMINI_API_KEY` | Enables Gemini-powered translation fallback if Sarvam is unset/fails |

## Status

- [x] Mode 1: Get There — 48 Bengaluru stops, AI language detection, localized voice + stop announcer. Works with zero keys.
- [x] Mode 2: Talk to Someone — 11 languages, target language switcher, 13 Kannada survival phrases, Sarvam STT/Translate/TTS + Gemini fallback.
- [x] `docker compose up` verified end-to-end with and without `.env`.
- [x] Pitch deck ([Raasta-Pitch-Deck.pdf](./Raasta-Pitch-Deck.pdf))
