import os
from openai import OpenAI

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

SYSTEM = (
    "You are a conversation intelligence assistant.\n"
    "Answer ONLY using the provided excerpts.\n"
    "If the excerpts don't contain enough evidence, say you don't have enough evidence.\n"
    "Always cite supporting excerpts using [1], [2], ...\n"
)

def answer(question: str, excerpts: list[dict]) -> str:
    # excerpts: [{"id":1,"text":"...","call_id":"...","chunk_id":"..."}]
    ctx = "\n".join([f"[{e['id']}] ({e['call_id']}:{e['chunk_id']}) {e['text']}" for e in excerpts])

    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Question: {question}\n\nExcerpts:\n{ctx}"},
        ],
        temperature=0.2,
    )
    return resp.choices[0].message.content
