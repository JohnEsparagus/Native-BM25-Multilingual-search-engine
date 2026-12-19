"""MIRACL dev passage retrieval using the native BM25 engine."""
import argparse
import gzip
import json
import math
from collections import defaultdict
from urllib.request import urlopen

import numpy as np

from search import MODEL_NAME, SearchEngine, embed, rankings

LANG = {"ar": "arabic", "en": "english", "zh": "chinese"}
BASE = "https://huggingface.co/datasets/miracl"


def data(code, limit):
    name = f"miracl-v1.0-{code}"
    def rows(kind):
        url = f"{BASE}/miracl/resolve/main/{name}/{kind}/{kind}.{name}-dev.tsv"
        with urlopen(url, timeout=120) as response:
            for line in response:
                yield line.decode().strip().split("\t")

    queries = dict(rows("topics"))
    relevant = defaultdict(set)
    for q, _, doc, label in rows("qrels"):
        if int(label) > 0:
            relevant[q].add(doc)

    with urlopen("https://huggingface.co/api/datasets/miracl/miracl-corpus", timeout=60) as response:
        meta = json.load(response)
    shards = [x["rfilename"] for x in meta["siblings"]
              if x["rfilename"].startswith(f"miracl-corpus-v1.0-{code}/docs-")]
    if not shards:
        raise ValueError("Missing MIRACL corpus")
    docs = {}
    for shard in sorted(shards, key=lambda s: int(s.split("-")[-1].split(".")[0])):
        with urlopen(f"{BASE}/miracl-corpus/resolve/main/{shard}", timeout=180) as response:
            for line in gzip.GzipFile(fileobj=response):
                row = json.loads(line)
                docs[row["docid"]] = row["title"] + " " + row["text"]
                if limit and len(docs) >= limit:
                    return docs, queries, relevant
    return docs, queries, relevant


def metrics(ids, rel):
    def dcg(hits):
        return sum(hit / math.log2(i + 2) for i, hit in enumerate(hits))
    return (dcg([i in rel for i in ids[:10]]) / dcg([1] * min(10, len(rel))),
            len(set(ids[:100]) & rel) / len(rel))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("code", choices=LANG)
    parser.add_argument("--limit", type=int, help="first N passages, smoke test only")
    parser.add_argument("--enhanced", action="store_true")
    parser.add_argument("--dense-weight", type=float, default=0.6)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if not 0 <= args.dense_weight <= 1:
        parser.error("--dense-weight must be between 0 and 1")
    docs, queries, relevant = data(args.code, args.limit)
    ids = list(docs)
    passages = list(docs.values())
    del docs
    engine = SearchEngine(LANG[args.code])
    for key, passage in zip(ids, passages):
        engine.add_document(passage, key)
    if args.enhanced:
        vectors = embed(passages, progress=True)
    pool = set(ids)
    scores = defaultdict(list)
    for key, query in queries.items():
        rel = relevant[key]
        if args.limit:
            rel = rel & pool
        if not rel:
            continue
        lexical = [r.doc_id for r in engine.search(query, 100)]
        runs = {"bm25": lexical}
        if args.enhanced:
            similarities = vectors @ embed([query], query=True)[0]
            dense = np.argsort(-similarities)[:100].tolist()
            runs = rankings(query, passages, lexical, dense, args.dense_weight)
        for name, ranked in runs.items():
            scores[name].append(metrics([ids[i] for i in ranked[:100]], rel))
    if not scores:
        parser.error("No relevant documents found. Increase --limit.")
    print(json.dumps(dict(dataset="MIRACL dev", language=args.code, subset=bool(args.limit),
                          passages=len(ids), queries=len(scores["bm25"]),
                          model=MODEL_NAME if args.enhanced else None, dense_weight=args.dense_weight,
                          scores={name: dict(zip(["nDCG@10", "Recall@100"],
                                                [sum(col)/len(rows) for col in zip(*rows)]))
                                  for name, rows in scores.items()}), indent=2))


if __name__ == "__main__":
    main()
