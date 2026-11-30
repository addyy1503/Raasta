# Architecture

## Overview

Raasta is two containers: a static frontend (nginx) and a FastAPI backend.
The frontend does all speech I/O itself via the browser's Web Speech API — the
backend never touches audio. It only ever receives and returns text.

```
┌─────────────────────────────┐       ┌──────────────────────────────┐
│ Browser (frontend:8080)     │       │ Backend (backend:8000)       │
│                              │       │                                │
│ SpeechRecognition ──text──▶ │──────▶│ /api/plan-trip                │
│  (mic input)                │ POST  │   match_destination()         │
│                              │       │   -> data/stops.json           │
│ speechSynthesis  ◀──text──  │◀──────│   (fuzzy match, no key needed) │
│  (spoken reply)             │       │                                │
│                              │       │ /api/translate                 │
│                              │──────▶│   Sarvam API ──fails/unset──▶ │
│                              │       │   Gemini API ──fails/unset──▶ │
│                              │◀──────│   {"error": "key not set"}     │
└─────────────────────────────┘       └──────────────────────────────┘
```

## Mode 1: Get There

1. User taps mic; browser `SpeechRecognition` transcribes speech to text in
   their chosen language.
2. Frontend POSTs `{text, lang}` to `/api/plan-trip`.
3. Backend's `match_destination()` checks, in order: known aliases/misspellings
   (e.g. "e city" → Electronic City), substring match against the 15 known
   stop names, then `difflib` fuzzy matching over word n-grams of the
   transcript — this absorbs STT noise ("whitefeild", "silkboard") without
   needing any external NLU service.
4. Matched stop looks up its route in `data/stops.json` (mode, line, board
   stop, alight stop, ETA, fare, ordered stop sequence) — all fixed origin
   `Majestic`, since that's the typical first stop for a new arrival.
5. Backend returns the route; frontend renders the trip card and speaks a
   one-line summary via `speechSynthesis`.
6. "Start Trip" walks the `stop_sequence` on a 4-second timer, speaking each
   stop name — a judged-friendly simulation of a real live-location feed,
   which would replace the timer with GPS/vehicle-position data post-hackathon.

This entire mode needs **no API key and no network call beyond the browser's
own built-in speech engine**, satisfying the "must start and work with no
`.env`" requirement.

## Mode 2: Talk to Someone

1. Each side (user / Kannada) has its own mic button and its own
   `SpeechRecognition` instance (`lang` set to the user's chosen language or
   `kn-IN`).
2. On a result, the frontend POSTs `{text, source_lang, target_lang}` to
   `/api/translate`.
3. Backend tries Sarvam AI's translate endpoint first (if `SARVAM_API_KEY` is
   set), then Gemini (`generateContent`, asked to translate and return only
   the translated string) if Sarvam is unset or errors, then returns
   `{"translated": null, "error": "key not set"}` if neither is configured.
4. Frontend logs the transcript + translation to the running conversation
   log and speaks the translated text via `speechSynthesis` in the target
   language.
5. Quick phrases are pre-translated Kannada strings baked into the frontend,
   so they work with zero backend calls and zero keys — always available as
   a fallback even without any translation key.

## Why no database

The hackathon scope is one working prototype flow, not a production service.
Stop/route data is static and small (15 stops, 13 routes), so it ships as a
single JSON file loaded into memory at startup — no migrations, no ORM, no
persistence layer to configure or seed. Swapping this for a real BMTC/BMRCL
GTFS feed or live vehicle-position API is the natural next step and would
only touch `match_destination()` and the data loader in `main.py`.

## Key-optional design

Every external dependency (Sarvam, Gemini) is wrapped so its absence is a
normal, visible state (`"key not set"` in the UI) rather than a startup
failure or silent crash. `/api/health` exposes which keys are configured so
the frontend can show one small badge instead of guessing per-request.
