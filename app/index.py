import json
import numpy as np
import faiss

INDEX_PATH = "faiss.index"
MAP_PATH = "faiss_map.json"

def save_index(index, idmap: dict):
    faiss.write_index(index, INDEX_PATH)
    with open(MAP_PATH, "w", encoding="utf-8") as f:
        json.dump(idmap, f)

def load_index():
    index = faiss.read_index(INDEX_PATH)
    with open(MAP_PATH, "r", encoding="utf-8") as f:
        idmap = json.load(f)
    return index, idmap

def build_index(vectors: list[list[float]], chunk_ids: list[str]):
    dim = len(vectors[0])
    index = faiss.IndexFlatIP(dim)
    X = np.array(vectors, dtype="float32")
    faiss.normalize_L2(X)
    index.add(X)

    idmap = {str(i): chunk_ids[i] for i in range(len(chunk_ids))}
    return index, idmap

def search(index, qvec: list[float], k: int = 5):
    q = np.array([qvec], dtype="float32")
    faiss.normalize_L2(q)
    D, I = index.search(q, k)
    return D[0].tolist(), I[0].tolist()
