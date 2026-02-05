def chunk_text(text: str, max_chars: int = 400, overlap: int = 60):
    text = (text or "").strip()
    if not text:
        return []

    chunks = []
    i = 0
    n = len(text)
    idx = 0

    while i < n:
        end = min(i + max_chars, n)
        chunk = text[i:end].strip()
        if chunk:
            chunks.append({
                "idx": idx,
                "start_char": i,
                "end_char": end,
                "text": chunk
            })
            idx += 1
        i = end - overlap
        if i < 0:
            i = 0
        if end == n:
            break

    return chunks
