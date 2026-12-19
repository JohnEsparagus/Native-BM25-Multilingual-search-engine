import hashlib
from functools import lru_cache
import re
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "build-python" / "python"))
from multilingual_search import SearchEngine

CHUNK_CHARS = {"english": 500, "chinese": 150, "arabic": 400}
MODEL_NAME = "intfloat/multilingual-e5-small"
RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
BASELINE = "paraphrase-multilingual-MiniLM-L12-v2"

RRF_K = 60
RRF_DEPTH = 100

@lru_cache(maxsize=1)
def encoder(model):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model)


def embed(texts, progress=False, *, model=MODEL_NAME, query=False):
    if model == MODEL_NAME:
        prefix = "query: " if query else "passage: "
        texts = [prefix + text for text in texts]
    e = encoder(model).encode(texts, convert_to_numpy=True, show_progress_bar=progress, batch_size=32)
    return e / np.linalg.norm(e, axis=1, keepdims=True)


def fuse(lexical, dense, dense_weight=0.6, k=RRF_K):
    if not 0 <= dense_weight <= 1 or k < 0:
        raise ValueError("Expected dense weight in [0,1] and nonnegative RRF constant")
    fused = {}
    for ranked, weight in ((lexical, 1 - dense_weight), (dense, dense_weight)):
        if weight:
            for rank, i in enumerate(ranked[:RRF_DEPTH], 1):
                fused[i] = fused.get(i, 0.0) + weight / (k + rank)
    return sorted(fused, key=fused.get, reverse=True)


@lru_cache(maxsize=1)
def cross_encoder():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANKER, max_length=512)


def rerank(q, passages, ranked, depth=50):
    if not ranked:
        return []
    candidates = ranked[:depth]
    scores = cross_encoder().predict([(q, passages[i]) for i in candidates],
                                     batch_size=8, show_progress_bar=False)
    return [candidates[i] for i in np.argsort(-np.asarray(scores).reshape(-1), kind="stable")] + ranked[depth:]


def rankings(q, passages, lexical, dense, dense_weight=0.6):
    hybrid = fuse(lexical, dense, dense_weight)
    return {"bm25": lexical, "dense": dense, "rrf": fuse(lexical, dense, 0.5),
            "hybrid": hybrid, "reranked": rerank(q, passages, hybrid)}


def corpus_dir(language):
    return ROOT / "corpus" / f"{language}_docs"

def chunk(text, size):
    chunks, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = " ".join(para.split())
        for i in range(0, len(para), size):
            piece = para[i:i + size]
            if cur and len(cur) + len(piece) > size:
                chunks.append(cur)
                cur = ""
            cur = (cur + " " + piece).strip()
    if cur:
        chunks.append(cur)
    return chunks


class Searcher:
    def __init__(self, language, model=MODEL_NAME):
        self.model = model
        namespace = "" if model == BASELINE else model.replace("/", "_") + "_"
        corpus_dir(language).mkdir(parents=True, exist_ok=True)
        self.docs = {
            p.name: p.read_text(encoding="utf-8", errors="replace")
            for p in sorted(corpus_dir(language).iterdir()) if p.is_file()
        }

        self.passages = []
        self.passage_book = []
        self.embedding_paths = {}
        embeddings = []

        # embeddings are cached per book, so adding or removing one book never re-embeds the rest
        for title, text in self.docs.items():
            chunks = chunk(text, CHUNK_CHARS[language])
            if not chunks:
                continue
            book_hash = hashlib.md5("\n".join(chunks).encode("utf-8")).hexdigest()[:12]
            emb_path = ROOT / "storage" / f"embeddings_{namespace}{language}_{book_hash}.npy"

            if emb_path.exists():
                emb = np.load(emb_path)
            else:
                print(f"Embedding {len(chunks)} passages of {title}...")
                emb = embed(chunks, progress=True, model=model)
                emb_path.parent.mkdir(exist_ok=True)
                np.save(emb_path, emb)

            self.passages.extend(chunks)
            self.passage_book.extend([title] * len(chunks))
            self.embedding_paths[title] = emb_path
            embeddings.append(emb)

        self.doc_emb = np.vstack(embeddings) if embeddings else None

        self.engine = SearchEngine(language)
        for text, book in zip(self.passages, self.passage_book):
            self.engine.add_document(text, book)

    def bm25(self, q):
        return [r.doc_id for r in self.engine.search(q, len(self.passages))]

    def dense(self, q):
        if self.doc_emb is None:
            return []
        scores = self.doc_emb @ embed([q], query=True, model=self.model)[0]
        return [int(i) for i in np.argsort(-scores)]

    def hybrid(self, q, dense_weight=0.6):
        return fuse(self.bm25(q), self.dense(q), dense_weight)

    def compare(self, q, dense_weight=0.6):
        return rankings(q, self.passages, self.bm25(q), self.dense(q), dense_weight)


class TextSearcher(Searcher):
    """Searches one pasted text in memory. Nothing is read from or written to the corpus or storage."""

    def __init__(self, language, text, title="Your text"):
        self.model = MODEL_NAME
        self.passages = chunk(text, CHUNK_CHARS[language])
        self.passage_book = [title] * len(self.passages)
        self.doc_emb = embed(self.passages) if self.passages else None

        self.engine = SearchEngine(language)
        for passage in self.passages:
            self.engine.add_document(passage, title)


def cross_lingual(searchers, q, k):
    q_emb = embed([q], query=True)[0]
    hits = []
    for language, searcher in searchers.items():
        if searcher.doc_emb is None:
            continue
        scores = searcher.doc_emb @ q_emb
        for i in np.argsort(-scores)[:k]:
            hits.append((float(scores[i]), language, int(i)))
    return sorted(hits, reverse=True)[:k]


if __name__ == "__main__":
    for language in CHUNK_CHARS:
        Searcher(language)
