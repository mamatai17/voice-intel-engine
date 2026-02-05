import os
import hashlib
from openai import OpenAI
from app.redis_client import get_redis

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
EMBED_MODEL = "text-embedding-3-small"

def _key(text: str) -> str:
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"cache:emb:{EMBED_MODEL}:{h}"

def embed(text: str) -> list[float]:
    r = get_redis()
    k = _key(text)
    cached = r.get(k)
    if cached:
        # store as comma-separated floats for simplicity
        return [float(x) for x in cached.split(",")]

    resp = client.embeddings.create(model=EMBED_MODEL, input=text)
    vec = resp.data[0].embedding
    r.set(k, ",".join(str(x) for x in vec), ex=7 * 24 * 3600)
    return vec
