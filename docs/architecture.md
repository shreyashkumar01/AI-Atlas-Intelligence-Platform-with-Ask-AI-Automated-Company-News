# AI Atlas — Architecture & Design Decisions

## 1. Data model

Four dataset tables map directly to the CSVs: `companies`, `problems`,
`sectors`, `problem_company_mapping`. Two additional tables support the
AI/automation layers: `news_articles` (Newsletter tab storage) and
`kb_chunks` (the RAG store — one row per embedded, retrievable document).
A `discovery_candidates` table is the staging area for admin review before
anything is promoted to `companies`.

**Natural keys / upsert strategy** (for idempotent ingestion):
- `companies`: slug, derived from the company name (`re.sub` to lowercase
  kebab-case). Re-running ingestion on the same name upserts the same row.
- `problems`: `category` text. If the real dataset has duplicate category
  text with different content, extend this to `(category, ai_solution_use_case)`.
- `sectors`: `segment_name`.
- `problem_company_mapping`: `(problem_category, segment)` — this staging
  file is structured as one row per problem/segment combination in the
  provided dataset.

**Multi-value field normalization**: cells like `segment_tags`,
`use_cases`, `top_german_customers`, and `affected_german_companies` are
split on `;` first, falling back to `,`, with whitespace stripped and blanks
dropped — stored as JSON list columns rather than raw delimited strings, so
the frontend and retrieval layer both consume clean `list[str]`.

**Company↔vendor name matching**: `problem_company_mapping` references
vendors by name string; ingestion resolves these to real `company_id`s via a
case-insensitive name lookup built once per run, and *logs* (rather than
silently drops) any name that doesn't resolve — this was a deliberate choice
over failing the whole ingestion run, since a handful of unmatched vendor
names in a real-world CSV shouldn't block ingesting the other 99%.

## 2. Retrieval design (RAG grounding)

### Embedding choice: offline hashing vectorizer, not a hosted/downloaded model

We embed with a stateless `HashingVectorizer` (scikit-learn) + a
`TfidfTransformer` re-weighting pass (`use_idf=False`, so it needs no corpus
fit), L2-normalized. Rationale:

- **Zero network/download dependency.** No model weights to fetch, no API
  cost, fully reproducible from a clean clone.
- **True statelessness enables true incremental indexing.** A fitted
  `TfidfVectorizer` (or any model requiring a corpus-wide vocabulary/IDF
  table) would need a refit whenever the corpus changes — exactly the
  "rebuild" the brief tells us to avoid. A stateless hashing scheme embeds
  one new document in isolation, so `upsert_chunk()` can genuinely re-index
  a single row with no side effects on any other chunk.
- **Good fit for this specific accuracy bar.** The grading criterion here is
  round-trip fidelity against *structured, name/number-heavy* fields
  (companies, categories, funding figures), not open-domain semantic
  similarity — a term-overlap-sensitive scheme is a reasonable match for that.

**Trade-off, stated plainly:** this embedding is weaker than a trained
semantic model (e.g. `all-MiniLM-L6-v2` or OpenAI's
`text-embedding-3-small`) on paraphrase-heavy queries where the wording
differs a lot from the source text. We mitigate this with hybrid search
(below) and by rendering documents with generous, natural-language phrasing
rather than terse field dumps. Swapping in a real embedding model is a
one-line change behind the `Embedder` interface in `services/embeddings.py`
(and a `.env` flip) if retrieval quality on more open-ended queries becomes
the bottleneck.

### Hybrid search

`retrieve()` blends cosine similarity (semantic_weight=0.6) with a
length-weighted keyword-overlap score (keyword_weight=0.4). This ensures an
exact company name in the query always pulls in the right chunk even when
the hashing embedding's semantic signal is weak — e.g. "Krones' maturity
score" reliably surfaces the Krones chunk because "krones" is a rare,
long, distinctive token that dominates the keyword score.

### Chunking strategy

One row = one chunk (companies, problems, sectors are small enough that
splitting them further would only fragment facts across chunks and hurt
round-trip fidelity). News articles get their own chunk per article. Every
chunk is rendered as a natural-language paragraph containing **every field
verbatim** — this is the single biggest lever for fidelity: if an exact CSV
value isn't in the chunk text, no retrieval or generation strategy can
return it exactly.

### Incremental indexing

`services/kb.py::upsert_chunk(source_type, source_id, content, metadata)` is
the **only** function that writes to `kb_chunks`, called from:
`build_index.py` (initial load), `services/news.py` (each new article),
`services/discovery.py` (on candidate approval), and `routes/admin.py`
(manual add/edit). Because the natural key is `(source_type, source_id)`,
re-calling it for an existing row re-embeds and replaces just that one
chunk — nothing else in the table is touched, and no separate "rebuild"
code path exists anywhere in the system.

## 3. Ask AI

`services/ask_service.py` retrieves top-k chunks, labels them `[S1]...[Sn]`,
and sends a strict system prompt (`SYSTEM_PROMPT` in that file) instructing
the model to answer only from the provided sources, cite inline, and reply
with an exact refusal sentence when the sources don't contain the answer.
Citations returned to the frontend are filtered to only the markers the
model actually used in its answer text, so the UI never shows an unused
source as if it were consulted.

**LLM choice:** Claude (Anthropic API), because Ask AI's job here is closer
to careful, literal extraction-and-synthesis from provided context than
open-ended reasoning, and Claude follows strict system-prompt constraints
(like "cite every claim" and "refuse verbatim") reliably.

**Mock mode:** `services/llm.py` falls back to a deterministic, non-LLM
answer assembler when no `ANTHROPIC_API_KEY` is set. This isn't a demo
crutch alone — it's also what lets `scripts/eval_harness.py` run in CI/local
dev with zero cost. The mock's discovery-extraction path always returns an
empty candidate list rather than fabricating one, preserving the
never-invent-companies guarantee even when running mocked.

## 4. Newsletter automation

`services/news.py` implements a `NewsProvider` interface with a real
`GNewsProvider` (free-tier `gnews.io`) and a `MockNewsProvider` (fixed
fixtures) for offline dev. **Why GNews over NewsAPI**: simpler free-tier
terms for a short-lived assessment project and no email-domain restriction
on where results can be displayed.

**Relevance filtering**, applied before anything is stored: a
distinctive-token match between the company name and the article's
title/description (dropping filler tokens like "gmbh"/"group"), boosted if
the article's link domain matches the company's own website domain. This
alone is enough to separate "Krones AG the packaging company" from
"a person named Krone" in a search result set. An LLM yes/no double-check
hook exists (`llm_relevance_check`) for ambiguous mid-confidence cases but is
off by default to avoid an LLM call per article; flip it on if false
positives persist at higher volume.

**Dedup**: exact URL match, plus near-duplicate title detection (token-set
normalization) to catch re-published/syndicated versions of the same story.

**Failure handling**: `NewsProviderError`/`RateLimitError` are caught per
company inside `fetch_company_news()`, so one company's API failure never
aborts the batch (`refresh_all_companies()`); a truly relevant-article-free
company gets an honest empty result rather than any fallback content.

**Scheduling**: an in-process APScheduler `BackgroundScheduler` job runs
daily (`NEWS_REFRESH_HOURS`); `POST /companies/{slug}/news/refresh` triggers
the same underlying function synchronously for on-demand refresh from the UI.

## 5. Discovery pipeline — anti-hallucination controls

Explicit list, as the brief requests:

1. **Retrieval before extraction, always.** `run_discovery()` calls the web
   search provider first; the LLM extraction prompt is fed *only* the
   returned snippets and is explicitly told it may name a company only if it
   appears in a snippet.
2. **Mandatory evidence.** Any candidate with an empty `source_urls` list is
   discarded before it's even shown to a human.
3. **Evidence must trace back to real retrieved snippets** — candidate
   source URLs are cross-checked against the set of URLs actually returned
   by the search step, defending against the model citing a URL that was
   never in its context window.
4. **Website/URL verification.** `_url_resolves()` does a live HEAD (falling
   back to GET) request; a non-resolving or missing website drags confidence
   down rather than being trusted at face value.
5. **Confidence scoring**, shown to the reviewer: `0.45 × source_score
   (capped at 2+ independent sources) + 0.30 × field_completeness + 0.25 ×
   website_verified`. This is a transparent, inspectable formula, not a
   black-box LLM confidence claim.
6. **De-duplication** against existing companies by website-domain match and
   fuzzy name similarity (`difflib.SequenceMatcher` ratio > 0.9), both at
   discovery time and again at approval time (in case another admin approved
   a similar entry in between).
7. **Human approval required.** `discovery_candidates.status` starts at
   `pending`; nothing is written to `companies` until an admin calls the
   review endpoint with `action="approve"`.
8. **Malformed extraction fails closed.** If the LLM's JSON doesn't parse,
   `extract_candidates()` returns an empty list rather than attempting a
   best-effort partial parse that might smuggle in an unverified guess.
9. **Cited URLs must be among the URLs actually retrieved.** A candidate's
   `source_urls` are cross-checked against the set of URLs the search step
   actually returned (`seen_urls` in `run_discovery`) — a model citing a
   plausible-looking URL that was never in its context is rejected, not
   just a candidate with an empty source list.
10. **Deduplication against pending candidates, not just approved companies.**
    `find_duplicate_pending_candidate()` runs alongside `find_duplicate_company()`
    so re-running discovery for the same sector/country doesn't stage the
    same real company as two separate pending rows.

## 6. Update / re-indexing strategy & scalability

Every write path funnels through `upsert_chunk()`, so "add a new sector or
country" is purely a data operation — more `companies`/`problems`/`sectors`
rows and more `kb_chunks` rows — with **no schema change and no
re-architecture**. The same is true for edits: `PUT /admin/companies/{id}`
re-renders and re-upserts just that company's chunk.

**Known scale limit, stated honestly**: `retrieve()` currently does a full
table scan over `kb_chunks`, scoring every row per query. This is fine for
the current dataset size (low hundreds of chunks) but would need an ANN
index (pgvector's `ivfflat`/`hnsw`, or a dedicated vector DB) to stay fast
at, say, tens of thousands of chunks across many sectors/countries. The
`retrieve()` function signature wouldn't need to change to make that swap —
only its internal implementation.

## 7. Trade-offs & what I'd improve with more time

- **Embedding quality.** The offline hashing vectorizer is a deliberate
  trade for reproducibility and true incremental indexing; a hosted
  embedding model would likely improve recall on paraphrase-heavy natural
  language questions that don't share vocabulary with the source documents.
- **LLM relevance double-check for news** is implemented as a hook but
  disabled by default; with more time/budget I'd enable it selectively for
  mid-confidence articles and measure the precision gain against the added
  latency/cost.
- **Admin auth** is a shared-password bearer token stored in-memory (resets
  on restart) — adequate per the brief's "simple login is fine," but a real
  deployment would want per-admin accounts and persistent sessions.
- **Vector search at scale** — see Section 6; would move to pgvector or a
  dedicated vector store before scaling past a handful of sectors.
- **News on-demand refresh runs synchronously** in the request; a task queue
  (Celery, RQ) would be the next step if refreshing became slow at scale.
