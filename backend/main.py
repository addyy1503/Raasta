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
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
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


class TTSRequest(BaseModel):
    text: str
    lang: str


def detect_script_lang(text: str) -> str | None:
    for ch in text:
        code = ord(ch)
        if 0x0900 <= code <= 0x097F:
            return "hi-IN"
        if 0x0B80 <= code <= 0x0BFF:
            return "ta-IN"
        if 0x0C00 <= code <= 0x0C7F:
            return "te-IN"
        if 0x0980 <= code <= 0x09FF:
            return "bn-IN"
        if 0x0C80 <= code <= 0x0CFF:
            return "kn-IN"
        if 0x0D00 <= code <= 0x0D7F:
            return "ml-IN"
        if 0x0A80 <= code <= 0x0AFF:
            return "gu-IN"
        if 0x0A00 <= code <= 0x0A7F:
            return "pa-IN"
        if 0x0B00 <= code <= 0x0B7F:
            return "od-IN"
    return None


def identify_text_lang(text: str, fallback: str = "en-IN") -> str:
    script_lang = detect_script_lang(text)
    if script_lang:
        return script_lang
    if sarvam_client and text.strip():
        try:
            res = sarvam_client.text.identify_language(input=text)
            if getattr(res, "language_code", None):
                return res.language_code
        except Exception:
            pass
    return fallback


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


async def translate_text_best_effort(text: str, source_lang: str, target_lang: str) -> str:
    if not text or source_lang == target_lang:
        return text
    if SARVAM_API_KEY:
        try:
            return await translate_with_sarvam(text, source_lang, target_lang)
        except Exception:
            pass
    if GEMINI_API_KEY:
        try:
            return await translate_with_gemini(text, source_lang, target_lang)
        except Exception:
            pass
    return text


def match_destination(text: str) -> str | None:
    text_l = text.lower().strip()
    text_compact = text_l.replace(" ", "")

    for alias, canonical in ALIASES.items():
        if alias in text_l or alias.replace(" ", "") in text_compact:
            return canonical

    for stop in STOPS:
        stop_l = stop.lower()
        if stop_l in text_l or stop_l.replace(" ", "") in text_compact:
            return stop

    words = text_l.replace(",", " ").split()
    candidates = [" ".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)]
    candidates.append(text_l)

    stops_lower = [s.lower() for s in STOPS]
    stops_compact = {s.lower().replace(" ", ""): s for s in STOPS}

    best, best_score = None, 0.0
    for cand in candidates:
        cand_compact = cand.replace(" ", "")
        if cand_compact in stops_compact:
            return stops_compact[cand_compact]
        matches = difflib.get_close_matches(cand, stops_lower, n=1, cutoff=0.6)
        if matches:
            score = difflib.SequenceMatcher(None, cand, matches[0]).ratio()
            if score > best_score:
                best_score = score
                best = next(s for s in STOPS if s.lower() == matches[0])
        compact_matches = difflib.get_close_matches(cand_compact, list(stops_compact.keys()), n=1, cutoff=0.68)
        if compact_matches:
            score = difflib.SequenceMatcher(None, cand_compact, compact_matches[0]).ratio()
            if score > best_score:
                best_score = score
                best = stops_compact[compact_matches[0]]
    return best


def sarvam_error(e):
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        return body.get("error", {}).get("message", str(e))
    return str(e)


async def build_trip_result(raw_text: str, reply_lang: str):
    destination = match_destination(raw_text)
    if not destination and (SARVAM_API_KEY or GEMINI_API_KEY) and raw_text.strip():
        src = identify_text_lang(raw_text, reply_lang if reply_lang != "auto" else "hi-IN")
        if src != "en-IN":
            en_text = await translate_text_best_effort(raw_text, src, "en-IN")
            destination = match_destination(en_text)

    if not destination:
        sample = ", ".join(STOPS[1:9])
        msg_en = f"Could not recognise that stop. Try a Bengaluru area like {sample}, or Koramangala, Indiranagar, Whitefield."
        msg = await translate_text_best_effort(msg_en, "en-IN", reply_lang) if reply_lang != "en-IN" else msg_en
        return {"matched": False, "message": msg, "reply_lang": reply_lang}

    route = ROUTES.get(destination)
    if not route:
        msg_en = f"No route data yet for {destination}."
        msg = await translate_text_best_effort(msg_en, "en-IN", reply_lang) if reply_lang != "en-IN" else msg_en
        return {"matched": False, "message": msg, "reply_lang": reply_lang}

    summary_en = (
        f"Take the {route['mode']} on {route['line']}. "
        f"Board at {route['board_stop']}. "
        f"Get off at {route['alight_stop']}. "
        f"It takes about {route['eta_min']} minutes and costs {route['fare_inr']} rupees."
    )
    summary = await translate_text_best_effort(summary_en, "en-IN", reply_lang) if reply_lang != "en-IN" else summary_en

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
        "summary": summary,
        "reply_lang": reply_lang,
    }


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

    source_lang = req.source_lang
    if source_lang in ("auto", "unknown", ""):
        source_lang = identify_text_lang(req.text, "en-IN")

    if SARVAM_API_KEY:
        try:
            translated = await translate_with_sarvam(req.text, source_lang, req.target_lang)
            return {"translated": translated, "provider": "sarvam", "detected_lang": source_lang}
        except Exception as e:
            if not GEMINI_API_KEY:
                return {"translated": None, "provider": "sarvam", "error": str(e)}

    try:
        translated = await translate_with_gemini(req.text, source_lang, req.target_lang)
        return {"translated": translated, "provider": "gemini", "detected_lang": source_lang}
    except Exception as e:
        return {"translated": None, "provider": "gemini", "error": str(e)}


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
    source_lang: str = Form("auto"),
    target_lang: str = Form("kn-IN"),
):
    if not sarvam_client:
        return {"error": "key not set"}
    audio_bytes = audio.file.read()
    content_type = (audio.content_type or "audio/webm").split(";")[0].strip()
    stt_lang = "unknown" if source_lang in ("auto", "unknown", "") else source_lang
    try:
        stt = sarvam_client.speech_to_text.transcribe(
            file=(audio.filename, audio_bytes, content_type),
            language_code=stt_lang,
        )
        if not stt.transcript.strip():
            return {"error": "Didn't catch that. Hold the mic a bit longer and speak clearly."}
        detected_lang = getattr(stt, "language_code", None)
        if not detected_lang or detected_lang == "unknown":
            detected_lang = source_lang if source_lang not in ("auto", "unknown", "") else "en-IN"

        if detected_lang == target_lang:
            translated_text = stt.transcript
        else:
            translation = sarvam_client.text.translate(
                input=stt.transcript,
                source_language_code=detected_lang,
                target_language_code=target_lang,
            )
            translated_text = translation.translated_text

        speech = sarvam_client.text_to_speech.convert(
            text=translated_text,
            language_code=target_lang,
        )
        return {
            "transcript": stt.transcript,
            "detected_lang": detected_lang,
            "translated": translated_text,
            "audio_base64": speech.audios[0],
        }
    except Exception as e:
        return {"error": sarvam_error(e)}


@app.post("/api/voice-plan-trip")
async def voice_plan_trip(
    audio: UploadFile = File(...),
    lang: str = Form("auto"),
):
    if not sarvam_client:
        return {"error": "key not set"}
    audio_bytes = audio.file.read()
    content_type = (audio.content_type or "audio/webm").split(";")[0].strip()
    try:
        stt = sarvam_client.speech_to_text.transcribe(
            file=(audio.filename, audio_bytes, content_type),
            language_code="unknown",
        )
        transcript = (stt.transcript or "").strip()
        if not transcript:
            return {"error": "Didn't catch that. Hold the mic a bit longer and speak clearly."}

        detected_lang = getattr(stt, "language_code", None)
        if not detected_lang or detected_lang == "unknown":
            detected_lang = identify_text_lang(transcript, lang if lang not in ("auto", "") else "en-IN")

        result = await build_trip_result(transcript, detected_lang)
        result["transcript"] = transcript
        result["detected_lang"] = detected_lang
        return result
    except Exception as e:
        return {"error": sarvam_error(e)}


@app.post("/api/plan-trip")
async def plan_trip(req: PlanTripRequest):
    detected = detect_script_lang(req.text)
    reply_lang = detected or (req.lang if req.lang and req.lang != "auto" else "en-IN")
    result = await build_trip_result(req.text, reply_lang)
    result["detected_lang"] = reply_lang
    return result
