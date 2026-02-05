# Voice Intel Engine

Offline conversation intelligence for real-world audio: ingest -> transcribe -> chunk -> embed -> search -> citation-grounded Q&A.

## What it does

- Upload offline audio (POST /ingest) and persist it to S3-compatible storage (MinIO)
- Run speech-to-text (POST /transcribe/{call_id}) and store transcript JSON in Postgres
- Chunk transcripts (POST /chunk/{call_id}) for retrieval
- Build a FAISS index (POST /index/rebuild) using 1536-d embeddings
- Semantic search (POST /search) and grounded Q&A with citations (POST /ask)
- Redis caching for /search and /ask, plus job status tracking

## Architecture

Components
- FastAPI: API + orchestration
- Postgres: call metadata, transcripts, chunks
- MinIO: audio blob storage (S3-compatible)
- Redis: job status + caches
- FAISS: vector search index

Flow
1) POST /ingest
   - Stores audio in MinIO
   - Stores call metadata in Postgres
   - Writes job status in Redis

2) POST /transcribe/{call_id}
   - Loads audio from MinIO
   - Runs ASR and stores transcript JSON in Postgres
   - Updates job status in Redis

3) POST /chunk/{call_id}
   - Splits transcript into overlapping text chunks
   - Stores chunks in Postgres
   - Updates job status in Redis

4) POST /index/rebuild
   - Embeds chunks (1536-d)
   - Builds FAISS index on disk

5) POST /search?q=...&k=...
   - Retrieves top chunks from FAISS
   - Cached in Redis

6) POST /ask?q=...&k=...
   - Uses retrieved chunks as evidence
   - Returns answer with citations
   - Cached in Redis

## Metrics (local bench)

Dataset
- Calls: 6
- Transcript chars: 1,177
- Indexed chunks: 9
- Embedding dim: 1536

Latency
- Search: p50 24 ms, p95 39 ms
- Ask: p50 25 ms, p95 35 ms

Caching
- Search cache hits: 136
- Ask cache hits: 136

## API

Core
- POST /ingest (multipart form file upload)
- POST /transcribe/{call_id}
- GET  /transcript/{call_id}
- POST /chunk/{call_id}
- GET  /chunks/{call_id}
- POST /index/rebuild
- POST /search (query params: q, k)
- POST /ask (query params: q, k)

Debug
- GET  /health
- POST /debug/migrate
- GET  /debug/stats
- GET  /debug/cache_stats
- GET  /debug/audio/{call_id}

## Quickstart

Prereqs
- Docker Desktop
- Python 3.10+

1) Start infra (Postgres, Redis, MinIO)

    docker compose up -d

2) Create venv and install deps

    python -m venv .venv
    .\.venv\Scripts\activate
    pip install -r requirements.txt

3) Create .env (do NOT commit this file)

    OPENAI_API_KEY=YOUR_KEY
    DATABASE_URL=postgresql+psycopg2://app:app@localhost:5432/voiceintel
    REDIS_URL=redis://localhost:6379/0
    S3_ENDPOINT=http://localhost:9000
    S3_ACCESS_KEY=minio
    S3_SECRET_KEY=minio123
    S3_BUCKET=voiceintel

4) Run API

    uvicorn app.main:app --reload --port 8000

5) Run dev migrations (idempotent)

    curl.exe -s -X POST http://127.0.0.1:8000/debug/migrate

## Demo workflow

A) Ingest audio

    curl.exe -s -X POST http://127.0.0.1:8000/ingest -F "file=@C:\path\to\clip.wav"

Copy the call_id from the output.

B) Transcribe

    curl.exe -s -X POST http://127.0.0.1:8000/transcribe/<CALL_ID>
    curl.exe -s http://127.0.0.1:8000/transcript/<CALL_ID>

C) Chunk (use smaller windows to increase chunk count)

    curl.exe -s -X POST "http://127.0.0.1:8000/chunk/<CALL_ID>?max_chars=180&overlap=40"
    curl.exe -s http://127.0.0.1:8000/chunks/<CALL_ID>

D) Rebuild index

    curl.exe -s -X POST http://127.0.0.1:8000/index/rebuild

E) Search

    curl.exe -s -X POST "http://127.0.0.1:8000/search?q=university&k=5"

F) Ask (Windows-safe URL encoding)

    curl.exe -s -X POST --get --data-urlencode "q=What university did the speaker graduate from?" --data-urlencode "k=5" http://127.0.0.1:8000/ask

G) Benchmark

    powershell -ExecutionPolicy Bypass -File .\scripts\bench.ps1 -N 50

## Why this project

Offline businesses produce high-value conversations that usually never become searchable data.
This project turns real-world audio into an indexed, queryable knowledge surface, with durability (S3/MinIO),
structured storage (Postgres), low-latency retrieval (FAISS), and caching (Redis).

## Tech stack

- Python, FastAPI
- Postgres, Redis
- MinIO (S3-compatible object storage)
- OpenAI: ASR + embeddings
- FAISS: vector search
- Docker Compose
