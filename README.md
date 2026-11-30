# Raasta

**Voice-first city guide for migrants and students in Bengaluru who don't speak Kannada.**

Built solo for the Scaler x Wispr "India Runs on Voice" hackathon, Round 2.

Raasta has two voice-first modes:

1. **Get There** — speak your destination in Hindi, Tamil, Telugu, Bengali or English. Get back, by voice and text, which bus or metro to take, where to board, where to get off, how long it takes, and the fare. "Start Trip" then speaks each upcoming stop as you travel.
2. **Talk to Someone** — a split-screen live voice translator between your language and Kannada, for talking to auto drivers, shopkeepers and conductors. Keeps a running transcript in both languages, plus quick phrases like "Will you go by meter?" and "How much is this?".

## Quick start

```bash
docker compose up
```

- Frontend: http://localhost:8080
- Backend API: http://localhost:8000

No `.env` file is required. **Mode 1 works fully offline**, matching your spoken
destination against bundled mock BMTC bus + Namma Metro route data for 15
Bengaluru stops. Copy `.env.example` to `.env` to add optional keys for sharper
speech recognition and Mode 2 translation — any feature missing a key shows
"key not set" in the UI instead of failing.

## Demo script (~90 seconds)

1. Open http://localhost:8080 — pick a language (native script) on first launch.
2. **Get There**: tap the mic, say "Whitefield jaana hai" (or any Bengaluru area). The
   app replies by voice + card: mode (bus/metro), line, board stop, alight stop,
   ETA, fare.
3. Tap **Start Trip** — the app voice-announces each stop along the route on a
   timer, ending with "You have arrived."
4. Switch to **Talk to Someone**: tap a quick phrase (e.g. "How much is this?")
   to hear it spoken in Kannada. With a Sarvam or Gemini key set, tap either
   side's mic to see/hear a live translation in the other pane.

## Architecture

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full data flow and the
no-key / Sarvam / Gemini fallback chain.

```
Browser (mobile-first static UI)
  ├─ Web Speech API: speech-to-text + text-to-speech (always available, no key)
  └─ fetch() ──────────────► FastAPI backend
                                ├─ /api/plan-trip   (mock stop/route JSON, fuzzy match)
                                ├─ /api/translate   (Sarvam → Gemini → "key not set")
                                ├─ /api/stops
                                └─ /api/health      (reports which keys are configured)
```

## Tech stack

- **Backend**: FastAPI (Python), stdlib `difflib` for fuzzy destination matching, `httpx` for optional external calls.
- **Frontend**: Static HTML/CSS/JS, mobile-first, no build step. Browser `SpeechRecognition` + `speechSynthesis` for voice I/O.
- **Optional third-party**: [Sarvam AI](https://sarvam.ai) (Indian-language translation, primary) and Google Gemini (translation fallback).
- **Infra**: Two containers via `docker compose` — FastAPI (`:8000`) and nginx serving static files (`:8080`).

## Project structure

```
backend/
  main.py            FastAPI app: route matching, translation, health
  data/stops.json     15 Bengaluru stops + mock BMTC/Metro routes + aliases
  requirements.txt
  Dockerfile
frontend/
  index.html          Language picker, mic UI, trip card, split-screen translator
  app.js               Web Speech API wiring, API calls, trip simulation
  style.css
docker-compose.yml
.env.example
```

## API endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | GET | Reports `sarvam_configured` / `gemini_configured` |
| `/api/stops` | GET | Lists all known stops + default origin |
| `/api/plan-trip` | POST | `{text, lang}` → matched route (mode, line, board/alight stop, ETA, fare, stop sequence) |
| `/api/translate` | POST | `{text, source_lang, target_lang}` → translated text via Sarvam, else Gemini, else `"key not set"` |

## Environment variables (`.env`, optional)

| Variable | Effect when set |
|---|---|
| `SARVAM_API_KEY` | Enables Sarvam-powered translation for Mode 2 (primary) |
| `GEMINI_API_KEY` | Enables Gemini-powered translation for Mode 2 (fallback if Sarvam unset/fails) |

## Status

- [x] Mode 1: Get There — voice destination → bus/metro route, board/alight stop, time, fare, "Start Trip" stop announcer. Works with zero keys.
- [x] Mode 2: Talk to Someone — split-screen transcript, quick phrases, translation wired to Sarvam (primary) / Gemini (fallback), graceful "key not set" with neither.
- [x] `docker compose up` verified end-to-end with no `.env`.
- [ ] Pitch deck

## Hackathon compliance

- Voice-first: all user input to both modes is by voice (Web Speech API `SpeechRecognition`); replies are spoken back via `speechSynthesis`.
- Public GitHub repo, runs with `docker compose up`, no secrets committed (`.env` is git-ignored, `.env.example` has placeholders only).
- Starts and shows the main screen with no `.env` present; key-dependent features (Sarvam/Gemini translation) show "key not set" instead of crashing.
