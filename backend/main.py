import difflib
import json
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sarvamai import SarvamAI

DATA_PATH = Path(__file__).parent / "data" / "stops.json"
DATA = json.loads(DATA_PATH.read_text())
STOPS = DATA["stops"]
ALIASES = {k.lower(): v for k, v in DATA["aliases"].items()}
ROUTES = {r["to"]: r for r in DATA["routes"]}
ORIGIN_DEFAULT = DATA["origin_default"]

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

SARVAM_TRANSLATE_URL = "https://api.sarvam.ai/translate"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

sarvam_client = SarvamAI(api_subscription_key=SARVAM_API_KEY) if SARVAM_API_KEY else None

app = FastAPI(title="Raasta API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class PlanTripRequest(BaseModel):
    text: str
    lang: str = "hi-IN"


class TranslateRequest(BaseModel):
    text: str
    source_lang: str
    target_lang: str


async def translate_with_sarvam(text: str, source_lang: str, target_lang: str) -> str:
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            SARVAM_TRANSLATE_URL,
            headers={
                "API-Subscription-Key": SARVAM_API_KEY,
                "Content-Type": "application/json",
            },
            json={
                "input": text,
                "source_language_code": source_lang,
                "target_language_code": target_lang,
                "mode": "formal",
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return data["translated_text"]


async def translate_with_gemini(text: str, source_lang: str, target_lang: str) -> str:
    prompt = (
        f"Translate this text from {source_lang} to {target_lang}. "
        f"Reply with ONLY the translated text, nothing else.\n\nText: {text}"
    )
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            GEMINI_URL,
            params={"key": GEMINI_API_KEY},
            json={"contents": [{"parts": [{"text": prompt}]}]},
        )
        resp.raise_for_status()
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def match_destination(text: str) -> str | None:
    text_l = text.lower().strip()
    for alias, canonical in ALIASES.items():
        if alias in text_l:
            return canonical
    for stop in STOPS:
        if stop.lower() in text_l:
            return stop
    words = text_l.replace(",", " ").split()
    candidates = [" ".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)]
    candidates.append(text_l)
    best, best_score = None, 0.0
    for cand in candidates:
        matches = difflib.get_close_matches(cand, [s.lower() for s in STOPS], n=1, cutoff=0.6)
        if matches:
            score = difflib.SequenceMatcher(None, cand, matches[0]).ratio()
            if score > best_score:
                best_score = score
                best = next(s for s in STOPS if s.lower() == matches[0])
    return best


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "sarvam_configured": bool(SARVAM_API_KEY),
        "gemini_configured": bool(GEMINI_API_KEY),
    }


@app.get("/api/stops")
def list_stops():
    return {"stops": STOPS, "origin_default": ORIGIN_DEFAULT}


@app.post("/api/translate")
async def translate(req: TranslateRequest):
    if not SARVAM_API_KEY and not GEMINI_API_KEY:
        return {"translated": None, "provider": None, "error": "key not set"}

    if SARVAM_API_KEY:
        try:
            translated = await translate_with_sarvam(req.text, req.source_lang, req.target_lang)
            return {"translated": translated, "provider": "sarvam"}
        except Exception as e:
            if not GEMINI_API_KEY:
                return {"translated": None, "provider": "sarvam", "error": str(e)}

    try:
        translated = await translate_with_gemini(req.text, req.source_lang, req.target_lang)
        return {"translated": translated, "provider": "gemini"}
    except Exception as e:
        return {"translated": None, "provider": "gemini", "error": str(e)}


def sarvam_error(e):
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        return body.get("error", {}).get("message", str(e))
    return str(e)


class TTSRequest(BaseModel):
    text: str
    lang: str


@app.post("/api/tts")
def tts(req: TTSRequest):
    if not sarvam_client:
        return {"error": "key not set"}
    try:
        out = sarvam_client.text_to_speech.convert(text=req.text, language_code=req.lang)
        return {"audio_base64": out.audios[0]}
    except Exception as e:
        return {"error": sarvam_error(e)}


@app.post("/api/voice-translate")
def voice_translate(
    audio: UploadFile = File(...),
    source_lang: str = Form(...),
    target_lang: str = Form(...),
):
    if not sarvam_client:
        return {"error": "key not set"}
    audio_bytes = audio.file.read()
    content_type = (audio.content_type or "audio/webm").split(";")[0].strip()
    try:
        stt = sarvam_client.speech_to_text.transcribe(
            file=(audio.filename, audio_bytes, content_type),
            language_code=source_lang,
        )
        if not stt.transcript.strip():
            return {"error": "Didn't catch that. Hold the mic a bit longer and speak clearly."}
        translation = sarvam_client.text.translate(
            input=stt.transcript,
            source_language_code=source_lang,
            target_language_code=target_lang,
        )
        speech = sarvam_client.text_to_speech.convert(
            text=translation.translated_text,
            language_code=target_lang,
        )
        return {
            "transcript": stt.transcript,
            "translated": translation.translated_text,
            "audio_base64": speech.audios[0],
        }
    except Exception as e:
        return {"error": sarvam_error(e)}


@app.post("/api/plan-trip")
def plan_trip(req: PlanTripRequest):
    destination = match_destination(req.text)
    if not destination:
        return {
            "matched": False,
            "message": "Could not recognise that stop. Try saying a known area like Whitefield, Koramangala, Electronic City...",
        }
    route = ROUTES.get(destination)
    if not route:
        return {"matched": False, "message": f"No route data yet for {destination}."}
    return {
        "matched": True,
        "destination": destination,
        "origin": ORIGIN_DEFAULT,
        "mode": route["mode"],
        "line": route["line"],
        "board_stop": route["board_stop"],
        "alight_stop": route["alight_stop"],
        "eta_min": route["eta_min"],
        "fare_inr": route["fare_inr"],
        "stop_sequence": route["stop_sequence"],
    }
