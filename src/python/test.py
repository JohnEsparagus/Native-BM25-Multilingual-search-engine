import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "python"))            # for qrels
from qrels import load_qrels
from search import BASELINE, MODEL_NAME, Searcher, fuse

LANGUAGE = sys.argv[1] if len(sys.argv) > 1 else "english"

K = 3
QRELS_PATHS = [ROOT / "eval" / f"{LANGUAGE}.tsv", ROOT / "eval" / f"{LANGUAGE}_thematic.tsv"]



def books_in_rank_order(ranked_passages):
    return list(dict.fromkeys(searcher.passage_book[i] for i in ranked_passages))[:K]

def recall_at_k(ranked, relevant, k):
    return len(set(ranked[:k]) & relevant) / len(relevant)

def mrr(ranked, relevant, k):
    for i, t in enumerate(ranked[:k], start=1):
        if t in relevant:
            return 1.0 / i
    return 0.0

for model in (BASELINE, MODEL_NAME):
    searcher = Searcher(LANGUAGE, model=model)
    print(f"{LANGUAGE} {model}: {len(searcher.docs)} books, {len(searcher.passages)} passages")
    for path in QRELS_PATHS:
        qrels = load_qrels(path)
        print(f"\n{path.name}: {len(qrels)} queries")
        scores = {}
        for q, rel in qrels:
            if model == BASELINE:
                lexical, dense = searcher.bm25(q), searcher.dense(q)
                runs = {"bm25": lexical, "dense": dense, "rrf": fuse(lexical, dense, 0.5)}
            else:
                runs = searcher.compare(q)
            for name, ids in runs.items():
                books = books_in_rank_order(ids)
                scores.setdefault(name, []).append((recall_at_k(books, rel, K), mrr(books, rel, K)))
        for name, rows in scores.items():
            r, m = np.mean(rows, axis=0)
            print(f"{name:<14} Recall@{K}: {r:.3f}   MRR: {m:.3f}")
    del searcher
