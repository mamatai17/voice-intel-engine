from dotenv import load_dotenv
load_dotenv()

import os
import uuid
import datetime
import time
import json

from fastapi import FastAPI, UploadFile, File, Form
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.redis_client import get_redis
from app.db import engine, SessionLocal
from app.models import Base, Call, Chunk
from app.storage import ensure_bucket, put_bytes, get_bytes
from app.utils import sha256_bytes
from app.asr import transcribe_best_effort
from app.chunking import chunk_text
from app.embed import embed
from app.index import build_index, save_index, load_index, search as faiss_search
from app.agent import answer as agent_answer

app = FastAPI(title="Voice Intel Engine")


# -------------------------
# Startup
# -------------------------
@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    ensure_bucket()


# -------------------------
# Health + Debug
# -------------------------
@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "voice-intel-engine",
        "env": os.getenv("ENV", "local"),
        "git_sha": os.getenv("GIT_SHA", "dev"),
    }


@app.get("/debug/redis")
def debug_redis():
    r = get_redis()
    r.set("ping", "pong", ex=60)
    return {"redis": "ok", "value": r.get("ping")}


@app.get("/debug/db")
def debug_db():
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO kv (k, v) VALUES (:k, :v) "
                "ON CONFLICT (k) DO UPDATE SET v = :v"
            ),
            {"k": "hello", "v": "world"},
        )
        row = conn.execute(
            text("SELECT k, v FROM kv WHERE k = :k"),
            {"k": "hello"},
        ).fetchone()

    return {"db": "ok", "row": {"k": row[0], "v": row[1]}}


@app.get("/debug/blob")
def debug_blob():
    key = "debug/hello.txt"
    put_bytes(key, b"hello-blob", content_type="text/plain")
    data = get_bytes(key)
    return {"blob": "ok", "key": key, "value": data.decode("utf-8")}


@app.get("/debug/audio/{call_id}")
def debug_audio(call_id: str):
    db: Session = SessionLocal()
    call = db.get(Call, call_id)
    db.close()
    if not call:
        return {"error": "not_found"}

    b = get_bytes(call.audio_s3_key)
    return {
        "call_id": call_id,
        "s3_key": call.audio_s3_key,
        "bytes": len(b),
        "head_hex": b[:32].hex(),
    }


@app.post("/debug/migrate")
def debug_migrate():
    # Dev-only migrations / safety
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE calls "
                "ADD COLUMN IF NOT EXISTS transcript_json JSONB DEFAULT '{}'::jsonb"
            )
        )
    # create new tables if missing (e.g., chunks)
    Base.metadata.create_all(bind=engine)
    return {"migrate": "ok"}


@app.get("/debug/stats")
def stats():
    db: Session = SessionLocal()
    calls = db.execute(text("SELECT COUNT(*) FROM calls")).scalar()
    chunks = db.execute(text("SELECT COUNT(*) FROM chunks")).scalar()
    total_chars = db.execute(
        text(
            "SELECT COALESCE(SUM(LENGTH(COALESCE(transcript_json->>'text',''))),0) FROM calls"
        )
    ).scalar()
    db.close()
    return {"calls": int(calls), "chunks": int(chunks), "total_transcript_chars": int(total_chars)}


@app.get("/debug/cache_stats")
def cache_stats():
    r = get_redis()
    stats = r.hgetall("metrics:counters")
    return {"metrics": stats}


# -------------------------
# Ingest + Retrieve
# -------------------------
@app.post("/ingest")
async def ingest(file: UploadFile = File(...), call_id: str = Form(None)):
    call_id = call_id or str(uuid.uuid4())
    r = get_redis()
    r.hset(f"job:{call_id}", mapping={"status": "queued"})
    r.expire(f"job:{call_id}", 3600)

    audio_bytes = await file.read()
    audio_sha = sha256_bytes(audio_bytes)

    s3_key = f"audio/{call_id}/{file.filename}"
    put_bytes(
        s3_key,
        audio_bytes,
        content_type=file.content_type or "application/octet-stream",
    )

    db: Session = SessionLocal()
    now = datetime.datetime.utcnow().isoformat()
    db.merge(
        Call(
            id=call_id,
            audio_s3_key=s3_key,
            audio_sha256=audio_sha,
            created_at=now,
        )
    )
    db.commit()
    db.close()

    r.hset(f"job:{call_id}", mapping={"status": "stored", "s3_key": s3_key})
    return {"call_id": call_id, "status": "stored", "s3_key": s3_key}


@app.get("/calls/{call_id}")
def get_call(call_id: str):
    db: Session = SessionLocal()
    call = db.get(Call, call_id)
    db.close()

    r = get_redis()
    job = r.hgetall(f"job:{call_id}")

    if not call:
        return {"error": "not_found", "job": job}

    return {
        "call_id": call.id,
        "audio_s3_key": call.audio_s3_key,
        "audio_sha256": call.audio_sha256,
        "created_at": call.created_at,
        "job": job,
    }


# -------------------------
# ASR
# -------------------------
@app.post("/transcribe/{call_id}")
def transcribe(call_id: str):
    r = get_redis()
    r.hset(f"job:{call_id}", mapping={"status": "running", "stage": "asr"})

    db: Session = SessionLocal()
    call = db.get(Call, call_id)
    if not call:
        db.close()
        r.hset(f"job:{call_id}", mapping={"status": "failed", "error": "not_found"})
        return {"error": "not_found"}

    t0 = time.time()
    try:
        audio_bytes = get_bytes(call.audio_s3_key)
        vjson = transcribe_best_effort(audio_bytes, filename="call.wav")

        call.transcript_json = vjson
        db.commit()

        text_val = (vjson.get("text") or "").strip()
        fmt = vjson.get("_format_used", "unknown")

        r.hset(
            f"job:{call_id}",
            mapping={
                "status": "transcribed",
                "chars": str(len(text_val)),
                "asr_ms": str(int((time.time() - t0) * 1000)),
                "format": fmt,
            },
        )
        return {"call_id": call_id, "status": "transcribed", "chars": len(text_val), "format": fmt}

    except Exception as e:
        db.rollback()
        r.hset(f"job:{call_id}", mapping={"status": "failed", "error": repr(e)[:500]})
        return {"error": "transcribe_failed", "details": repr(e)}

    finally:
        db.close()


@app.get("/transcript/{call_id}")
def get_transcript(call_id: str):
    db: Session = SessionLocal()
    call = db.get(Call, call_id)
    db.close()

    if not call or not call.transcript_json:
        return {"error": "not_found_or_empty"}

    t = (call.transcript_json.get("text") or "").strip()
    fmt = call.transcript_json.get("_format_used", "unknown")
    return {"call_id": call_id, "format": fmt, "chars": len(t), "preview": t[:400]}


# -------------------------
# Chunking
# -------------------------
@app.post("/chunk/{call_id}")
def chunk(call_id: str, max_chars: int = 400, overlap: int = 60):
    r = get_redis()
    r.hset(f"job:{call_id}", mapping={"status": "running", "stage": "chunk"})

    db: Session = SessionLocal()
    call = db.get(Call, call_id)
    if not call:
        db.close()
        r.hset(f"job:{call_id}", mapping={"status": "failed", "error": "not_found"})
        return {"error": "not_found"}

    text_val = (call.transcript_json.get("text") or "").strip()
    if not text_val:
        db.close()
        r.hset(f"job:{call_id}", mapping={"status": "failed", "error": "empty_transcript"})
        return {"error": "empty_transcript"}

    # idempotent rebuild for this call
    db.query(Chunk).filter(Chunk.call_id == call_id).delete()

    chunks = chunk_text(text_val, max_chars=max_chars, overlap=overlap)

    import uuid as _uuid
    for c in chunks:
        db.add(
            Chunk(
                id=str(_uuid.uuid4()),
                call_id=call_id,
                idx=c["idx"],
                start_char=c["start_char"],
                end_char=c["end_char"],
                text=c["text"],
            )
        )

    db.commit()
    db.close()

    avg_chars = int(sum(len(c["text"]) for c in chunks) / max(len(chunks), 1))
    r.hset(
        f"job:{call_id}",
        mapping={"status": "chunked", "chunks": str(len(chunks)), "avg_chunk_chars": str(avg_chars)},
    )

    return {"call_id": call_id, "status": "chunked", "chunks": len(chunks), "avg_chunk_chars": avg_chars}


@app.get("/chunks/{call_id}")
def get_chunks(call_id: str):
    db: Session = SessionLocal()
    rows = (
        db.query(Chunk)
        .filter(Chunk.call_id == call_id)
        .order_by(Chunk.idx.asc())
        .all()
    )
    db.close()

    return {
        "call_id": call_id,
        "chunks": len(rows),
        "preview": [
            {"idx": r.idx, "start_char": r.start_char, "end_char": r.end_char, "text": r.text[:200]}
            for r in rows[:5]
        ],
    }


# -------------------------
# Index + Search
# -------------------------
@app.post("/index/rebuild")
def index_rebuild():
    db: Session = SessionLocal()
    rows = db.query(Chunk).order_by(Chunk.call_id.asc(), Chunk.idx.asc()).all()
    db.close()

    if not rows:
        return {"error": "no_chunks"}

    vectors = []
    chunk_ids = []
    for rrow in rows:
        vectors.append(embed(rrow.text))
        chunk_ids.append(rrow.id)

    index, idmap = build_index(vectors, chunk_ids)
    save_index(index, idmap)

    return {"status": "ok", "chunks_indexed": len(rows), "dim": len(vectors[0])}


@app.post("/search")
def search(q: str, k: int = 5):
    r = get_redis()
    cache_key = f"cache:search:{k}:{q}"
    cached = r.get(cache_key)
    if cached:
        r.hincrby("metrics:counters", "search_cache_hit", 1)
        return {"cached": True, **json.loads(cached)}

    r.hincrby("metrics:counters", "search_cache_miss", 1)

    if not os.path.exists("faiss.index"):
        return {"error": "index_missing", "hint": "POST /index/rebuild"}

    index, idmap = load_index()
    qvec = embed(q)
    scores, ids = faiss_search(index, qvec, k=k)

    db: Session = SessionLocal()
    out = []
    for s, fid in zip(scores, ids):
        if fid < 0:
            continue
        chunk_id = idmap.get(str(fid))
        if not chunk_id:
            continue
        ch = db.get(Chunk, chunk_id)
        if not ch:
            continue
        out.append(
            {
                "score": s,
                "chunk_id": ch.id,
                "call_id": ch.call_id,
                "idx": ch.idx,
                "text": ch.text[:300],
            }
        )
    db.close()

    payload = {"results": out}
    r.set(cache_key, json.dumps(payload), ex=3600)
    return {"cached": False, **payload}


# -------------------------
# Ask (Agent)
# -------------------------
@app.post("/ask")
def ask(q: str, k: int = 5):
    r = get_redis()
    cache_key = f"cache:ask:{k}:{q}"
    cached = r.get(cache_key)
    if cached:
        r.hincrby("metrics:counters", "ask_cache_hit", 1)
        return {"cached": True, **json.loads(cached)}

    r.hincrby("metrics:counters", "ask_cache_miss", 1)

    sr = search(q=q, k=k)
    results = sr.get("results", [])

    excerpts = []
    for i, row in enumerate(results, start=1):
        excerpts.append(
            {
                "id": i,
                "call_id": row["call_id"],
                "chunk_id": row["chunk_id"],
                "text": row["text"],
            }
        )

    if not excerpts:
        payload = {
            "question": q,
            "answer": "Not enough evidence in indexed conversations.",
            "citations": [],
        }
        r.set(cache_key, json.dumps(payload), ex=3600)
        return {"cached": False, **payload}

    ans = agent_answer(q, excerpts)
    payload = {"question": q, "answer": ans, "citations": excerpts}

    r.set(cache_key, json.dumps(payload), ex=3600)
    return {"cached": False, **payload}
