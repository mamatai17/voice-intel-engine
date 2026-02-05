import os
import io
from openai import OpenAI

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

MODEL = "gpt-4o-mini-transcribe"

def transcribe_best_effort(audio_bytes: bytes, filename: str = "audio.wav") -> dict:
    # 1) Try JSON
    bio = io.BytesIO(audio_bytes)
    bio.name = filename
    resp_json = client.audio.transcriptions.create(
        model=MODEL,
        file=bio,
        response_format="json",
    )
    out = resp_json.model_dump()
    text_val = (out.get("text") or "").strip()
    if text_val:
        out["_format_used"] = "json"
        return out

    # 2) Fallback to text
    bio2 = io.BytesIO(audio_bytes)
    bio2.name = filename
    resp_text = client.audio.transcriptions.create(
        model=MODEL,
        file=bio2,
        response_format="text",
    )
    # resp_text may be a string-like object; normalize
    try:
        txt = resp_text if isinstance(resp_text, str) else getattr(resp_text, "text", "")
    except Exception:
        txt = str(resp_text)

    return {"text": (txt or "").strip(), "_format_used": "text"}
