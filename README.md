# Native-BM25-Multilingual-search-engine


C++20 BM25 search engine with hybrid retrieval and dense retrieval (English, Chinese, Arabic) with an optional pybind11 Python interface.

## Prerequisites
- C++20 compiler, CMake >= 3.18, make, perl, Python >= 3.8
- Snowball and cppjieba are included under `third_party/`. CMake builds `libstemmer.a` on the first build.

## Native build (unchanged)
```bash
./run.sh
```

## Python extension
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install pybind11 pytest

cmake -S . -B build \
  -DBUILD_PYTHON_BINDINGS=ON \
  -DPython_EXECUTABLE="$(which python)" \
  -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
cmake --build build --parallel
```
The module is written to `build/python/multilingual_search*.so`.

## Python smoke test
```bash
PYTHONPATH=build/python pytest tests/python -v
```

## Usage
```python
from multilingual_search import SearchEngine

engine = SearchEngine()            # or SearchEngine("chinese")
engine.add_document("The whale was spotted near the ship.", "moby_dick")
for r in engine.search("white whale", 10):
    print(r.title, r.score)

engine.save("storage/my_index.bin")   # directory must already exist
engine.load("storage/my_index.bin")
```

## Evaluation: BM25 vs dense vs hybrid
```bash
pip install -r requirements.txt
python src/python/test.py english     # or chinese, arabic
```
The first run per language embeds every passage (minutes on CPU) and caches the result in `storage/`.

## Web demo
```bash
uvicorn server:app --app-dir src/python
```
Open http://localhost:8000 and search. Results from BM25, dense and hybrid are shown side by side.

Pick "All languages" to search every book with one query, in any language. This uses dense search only, since BM25 needs the query and the text to share words.

Set `ANTHROPIC_API_KEY` before starting the server to turn on "Ask the books": Claude answers a question from the top hybrid passages and cites them.

Open "Documents" on the page to add your own `.txt` files or remove books. Added files are saved in `corpus/<language>_docs/` and their embeddings in `storage/`, so they are still there after a restart.

## Docker
```bash
docker build -t bm25-search .
docker run -p 8000:8000 -v bm25-corpus:/app/corpus -v bm25-storage:/app/storage bm25-search
```
The image compiles the engine, downloads the dense model and embeds the corpus at build time, so the container runs offline. The two volumes keep documents you add through the page.

To use a different cppjieba dictionary location at runtime, set `JIEBA_DICT_DIR`.

## AI assistance
I used AI for some parts of this project:
- All of the CSS in `web/index.html`.
- `AI_summary.md`, which is an AI-written summary of my evaluation results. My own notes are in `research.md`.
- Help with the pybind11 bindings in `bindings/`.
- Saving and loading the index to disk (`src/Storage.cpp`).
- The evaluation framework and the tests.

## Comparing retrieval methods

Run these from the repository root with the Python extension built and the project environment active.

```bash
python src/python/test.py english
python src/python/miracl.py ar --limit 10000
python src/python/miracl.py ar --limit 150 --enhanced
```

The book evaluation accepts english, arabic or chinese. It reports Recall@3 and
MRR@3 on the original standard and thematic queries. The first block uses
the original MiniLM embeddings and equal RRF. The second uses
`intfloat/multilingual-e5-small` with query and passage prefixes and a separate
cache. Existing MiniLM files and historical scores remain available.

The [MIRACL](https://huggingface.co/datasets/miracl/miracl) runner downloads
dev topics, positive judgments and [Wikipedia passages](https://huggingface.co/datasets/miracl/miracl-corpus)
for ar, en or zh. It scores title plus passage text by original passage ID.
Omit `--limit` for the full language corpus. This requires substantial RAM for
the in-memory C++ index and, with `--enhanced`, exact dense retrieval.
Limited runs take the first N passages in numeric shard order, restrict
judgments to those passages and skip queries with no remaining positives.
Compare only runs with identical corpus and query selection. Subset scores
cannot be compared with published full-corpus scores or book-level results.
Redirect stdout to a new JSON file to retain each run.

BM25 runs alone by default on MIRACL. With `--enhanced`, dense is E5,
rrf is equal fusion, hybrid is weighted fusion (default `--dense-weight 0.6`,
BM25 gets the remainder), and reranked uses
`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` on the first 50 hybrid hits.
Both fusion methods use the top 100 per list and rank constant 60.
Weights are starting values. Reserve dev for comparison when tuning on train.
Reranking leaves ranks 51 onward unchanged, so Recall@100 stays the same.
