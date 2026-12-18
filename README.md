# RHP Lens

Ask questions of an Indian IPO prospectus and get answers that cite the page they came from, plus a
red-flag report on the things investors miss: litigation, related-party deals, customer concentration,
where the IPO money goes, valuation against peers and governance.

A Red Herring Prospectus (RHP) is the 500–600 page document a company files with SEBI before an IPO.
Almost nobody reads it. RHP Lens indexes it by chapter, retrieves the right passages for a question and
has Claude answer only from them, with a check that every sentence is backed by a citation.

## How it works

1. **Parse by chapter.** SEBI prescribes the chapters an RHP must have, in order. The parser finds the
   chapter headings (including forms like "SECTION II: RISK FACTORS"), then keeps the longest run of
   headings that follows SEBI's order, which drops the table of contents, running headers and
   cross-references. Text is cut into ~1,400-character chunks that never cross a chapter.
2. **Index.** Each chunk is embedded locally (`bge-small-en-v1.5`, ONNX, no API) into Postgres with
   pgvector, and indexed for full-text search with the chapter name weighted in.
3. **Retrieve.** Keyword search and vector search run in parallel, are merged with reciprocal rank
   fusion and the top 40 are reranked by a local cross-encoder. A question can be limited to chapters.
4. **Answer.** Claude gets the top passages, numbered, and must cite them as `[n]`. The reply streams
   to the browser; afterwards every sentence is checked for a valid citation and the result is shown
   as "grounded" or not. If the passages don't answer the question, it says so.
5. **Red-flag report.** Seven areas, each with its own chapters, search queries and instructions. Claude
   returns structured flags (severity, finding, why it matters, citations), which are resolved back to
   page numbers and excerpts.

Every request is traced in [llm-lens](https://github.com/aniketkambli/llm-lens): retrieval timings,
reranking, the model call, tokens and cost. The model is a setting (`RHP_MODEL`, default
`claude-opus-5-5`).

## Evaluation

`evals/dataset.json` holds 45 questions over 9 RHPs filed in Nov–Dec 2026. Each answerable question
was written by hand from one randomly sampled passage and paraphrased so it does not reuse the
passage's wording; each RHP also has one question it cannot answer (listing price, grey market premium).

**Retrieval** (36 answerable questions; a hit is a retrieved passage on the source pages; runs locally):

| Mode | Recall@1 | Recall@5 | Recall@8 | MRR | p50 latency |
|---|---|---|---|---|---|
| Keyword search only (BM25-style) | 33% | 67% | 78% | 0.46 | 6 ms |
| Embedding search only | 50% | 86% | 89% | 0.63 | 15 ms |
| Hybrid (keyword + embedding, RRF) | 44% | 81% | 81% | 0.58 | 28 ms |
| Hybrid + cross-encoder rerank | 58% | 83% | 86% | 0.69 | 1.1 s |

With 36 questions each one is ~3 points, so treat small gaps as noise. What holds up: embeddings beat
keywords on paraphrased questions, and the reranker puts the right passage first most often (best
recall@1 and MRR), at the cost of about a second of CPU time. Latency is on an Apple-silicon laptop.

`uv run python -m evals.run_eval answers` grades the full pipeline: answer correctness (LLM judge
against the reference answer), citation accuracy, grounding and whether unanswerable questions are
declined. Results show on the site's Method page and as eval runs in llm-lens.

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 20+. Claude API access
(`ant auth login`, or `ANTHROPIC_API_KEY` on a server) is needed for answers and reports only.

```bash
./fetch_data.sh                              # the 9 RHPs from sebi.gov.in (data/raw/sources.csv)
docker compose up -d                         # Postgres + pgvector on 127.0.0.1:5435
uv sync
uv run python -m rhplens.ingest --no-report  # parse, embed and index (local, about 3 min per RHP)
uv run python -m evals.run_eval retrieval    # retrieval metrics, no API
cd web && npm ci && npm run build && cd ..
uv run uvicorn rhplens.api:app --port 8200   # open http://localhost:8200

# with Claude access
uv run python -m rhplens.ingest --report-only   # build the red-flag reports
uv run python -m evals.run_eval answers         # answer-quality eval
uv run pytest
```

Settings are environment variables with the `RHP_` prefix; see `.env.example`. The public demo limits
questions per visitor per hour and stops answering when the day's spend reaches a cap.

`docker build -f rhp-lens/Dockerfile .` from the parent folder builds one image (the embedding and
reranking models are downloaded at build time; the build needs the llm-lens SDK next to this repo).

## Layout

| Path | What it is |
|---|---|
| `rhplens/parse.py` | Chapter detection and chunking |
| `rhplens/embed.py` | Local embeddings and reranker |
| `rhplens/retrieve.py` | Keyword, vector and hybrid search with fusion and reranking |
| `rhplens/answer.py` | Cited, streamed answers and the citation check |
| `rhplens/redflags.py` | Issue summary and the seven-area red-flag report |
| `rhplens/api.py` | FastAPI: documents, page images with highlights, streaming answers |
| `evals/` | Dataset, retrieval and answer evals |
| `web/` | React front end |

## Limits

- Text-based PDFs only. Some RHPs on SEBI's site are mostly scanned images; those were left out.
- Not investment advice. The report points at what to read in the RHP; it does not rate the IPO.
