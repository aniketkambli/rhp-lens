# RHP Lens

[![CI](https://github.com/aniketkambli/rhp-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/aniketkambli/rhp-lens/actions/workflows/ci.yml)

**Live demo:** https://rhp-lens.aniketkambli.site (a read-only snapshot; run it locally for the full app)

Ask questions of an Indian IPO prospectus and get answers that cite the page they came from, plus a
red-flag report on the things investors miss: litigation, related-party deals, customer concentration,
where the IPO money goes, valuation against peers and governance.

A Red Herring Prospectus (RHP) is the 500–600 page document a company files with SEBI before an IPO.
Almost nobody reads it. RHP Lens indexes it by chapter, retrieves the right passages for a question and
has Claude answer only from them, with a check that every sentence is backed by a citation.

![Tour: red flags with their source page, a cited answer, financial charts, the comparison table](docs/demo.gif)

**In numbers** (details under [Evaluation](#evaluation)):

- 9 real RHPs filed with SEBI (492 to 623 pages each), 16,521 passages indexed locally.
- Retrieval: the right passage is in the top 8 for 86% of 36 hand-written questions (MRR 0.69).
- Answers: 94% judged correct, 86% cite the source page, 100% of unanswerable questions declined,
  at $0.0007 and 4.7 s per answer with Claude Haiku 5.5.
- Financial figures for 7 of 9 RHPs read from the tables with no AI, which caught one model error.

```mermaid
flowchart LR
    pdf["RHP PDF<br/>500-600 pages"] --> parse["Split by SEBI chapter<br/>~1,400-char chunks"]
    parse --> pg[("Postgres<br/>pgvector + full text")]
    parse --> fin["Financial tables<br/>PyMuPDF, no AI"]
    q["Question"] --> hyb["Keyword + vector search<br/>RRF fusion"]
    pg --> hyb
    hyb --> rr["Local cross-encoder<br/>rerank top 40"]
    rr --> claude["Claude<br/>cites passages as [n]"]
    claude --> check["Citation check<br/>grounded or not"]
    check --> ui["Answer with page links<br/>and highlighted page"]
    pg --> flags["Red-flag report<br/>7 areas, structured output"]
    claude -. "every call traced" .-> lens["llm-lens"]
```

## How it works

![A red flag with its source page highlighted](docs/red-flags.jpg)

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
6. **Financial charts, without AI** (`rhplens/financials.py`). The parser finds the "Summary of
   Restated Financial Information" pages and reads their tables with PyMuPDF: revenue, total income,
   profit after tax and total equity for the last three fiscal years and the latest part year, with
   the unit (lakhs or millions) read from the table header and converted to ₹ crore. A number is kept
   only when it passes consistency checks (one value per period, revenue no larger than total income,
   profit no larger than income); otherwise it is left out rather than guessed. 7 of the 9 RHPs give
   full figures; the other 2 print this summary as text, not tables, and say so.
   Where the two methods overlap, the table figures match the headline figures Claude extracted for
   the issue summary, with one exception: for Hotel Polo Towers Claude read the quarter's total income
   as ₹9,085 million, while the table says ₹404 million (which its stated profit and margin confirm).
   So the page header shows the table figures, each linked to its page, wherever they exist, and the
   model's figures only for the two RHPs without tables.
7. **Compare page.** All IPOs side by side: latest fiscal year revenue, growth, profit, margin and
   equity from the tables, next to each one's red-flag counts, sortable by any column.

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

**Answers** (all 45 questions, Claude Haiku 5.5 at low effort; correctness graded by the same model
against the reference answer):

| Retrieval | Correct (judge) | Cites the source page | Every sentence cited | Declines unanswerable | p50 | Cost per answer |
|---|---|---|---|---|---|---|
| Embedding search only | 91% | 83% | 53% | 100% | 2.5 s | $0.0007 |
| Hybrid + cross-encoder rerank | 94% | 86% | 49% | 100% | 4.7 s | $0.0007 |

Answers are almost always right and point at the right page. The strict check that every sentence
carries a citation passes only about half the time: Haiku often leaves the opening summary sentence
or a bullet uncited. Medium effort moved it from 49% to 56% at no gain in correctness, so the demo
runs at low effort; a larger model is a one-line setting (`RHP_MODEL`). The UI marks each answer
grounded or not.

### Evals in CI

Every push and pull request runs, at no API cost:

- `evals.check`: each saved answer run records a fingerprint of the answer prompt it tested. If the prompt
  in `rhplens/answer.py` changed and the eval was not re-run, CI fails, so a prompt edit can't be merged on
  old scores.
- The [llm-lens eval gate](https://github.com/aniketkambli/llm-lens#eval-gate-in-ci) compares the saved
  runs in `evals/results/` with the base branch's and fails if correctness, citation accuracy or refusal
  drops by more than 2 points, listing the questions whose score fell.

So the workflow for a prompt change is: edit, run `uv run python -m evals.run_eval answers` locally,
commit the new results with the change, and let CI judge the scores.

## Use it from Claude (MCP)

`rhplens/mcp_server.py` is an MCP server, so Claude Desktop, Claude Code or any MCP client can research
the IPOs directly: `list_ipos`, `get_ipo`, `get_red_flags` (by area and severity), `get_financials`,
`compare_ipos` and `search_rhp` (the app's own hybrid search and rerank, with pages). No tool calls a
model, so the client's model does the reading and answering and nothing is billed to this app.

```bash
claude mcp add rhp-lens -- uv run --directory /path/to/rhp-lens python -m rhplens.mcp_server
```

It reads the local database, so run the steps below first.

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
| `rhplens/financials.py` | Financial summary tables read without AI, and the comparison rows |
| `rhplens/api.py` | FastAPI: documents, page images with highlights, streaming answers |
| `rhplens/mcp_server.py` | MCP server: IPO facts, red flags, financials, comparison and search as tools |
| `evals/` | Dataset, retrieval and answer evals; `check.py` ties saved runs to the prompt |
| `.github/workflows/ci.yml` | Tests, the prompt check, the eval gate and the web build |
| `web/` | React front end |

## What I'd do next

- **Questions that span chapters.** The eval set has one source passage per question; real investor
  questions ("is the valuation justified by growth?") need several chapters. A multi-hop set would show
  whether retrieval should become an agent that searches more than once.
- **Peer valuation from market data.** The RHP lists its chosen peers; checking their P/E against live
  market prices would flag a cherry-picked comparison.
- **OCR for scanned RHPs**, which are left out today.
- **Bigger model, same eval.** The eval and the CI gate are in place, so trying Sonnet or Opus is a
  setting plus one run, judged on the same 45 questions.

## Limits

- Text-based PDFs only. Some RHPs on SEBI's site are mostly scanned images; those were left out.
- Financial charts cover RHPs whose financial summary is a real table; text-layout summaries are
  skipped, not guessed.
- Not investment advice. The report points at what to read in the RHP; it does not rate the IPO.
