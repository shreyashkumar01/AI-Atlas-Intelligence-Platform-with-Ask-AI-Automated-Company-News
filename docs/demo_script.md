# Demo Run-Through Script (5-10 minutes)

Record in this order. Timings are targets, not hard limits — better to be
clear and slightly over than rushed. Have the backend, frontend, and a
terminal with `make eval` ready in separate windows before you hit record.

**Before recording:** switch `.env` to real keys (`ANTHROPIC_API_KEY`,
`WEB_SEARCH_API_KEY`, `NEWS_API_KEY`) and re-run `make ingest` against the
real `atlas_dataset.zip`. Mock mode is intentionally honest — it will show
zero discovery candidates and templated Ask AI answers — so don't record the
live walkthrough on mock providers, only use mock mode for the sections
where you're explicitly demonstrating the *safety mechanism* (see step 6).

---

## 1. Architecture overview (60-90 sec)

Screen: `docs/architecture.md`, scrolled to the section headers.

Say, briefly, in your own words:
- "Four dataset tables map straight to the CSVs; two more tables —
  `news_articles` and `kb_chunks` — support the automation and RAG layers."
- "Every write path — ingestion, news fetch, discovery approval, manual
  edits — funnels through one function, `upsert_chunk()`. That's what makes
  the 'no rebuild' requirement true rather than just claimed."
- "Retrieval is hybrid: an offline hashing-vectorizer embedding blended with
  keyword overlap, chosen specifically because it's stateless — a single new
  row can be embedded in isolation, which is what real incremental indexing
  needs."

Don't read the doc line by line — the doc exists so you don't have to.

## 2. Ingestion (45-60 sec)

Terminal:
```bash
make ingest
```
Let the row counts print. Point out: "116 companies, 71 problems, 15
sectors, 24 mappings — these match the source CSVs exactly, and this script
is idempotent, so running it again wouldn't create duplicates."

## 3. Directory → Profile → Newsletter, live (90 sec)

Browser, frontend running:
1. Directory page — filter by a segment (e.g. "Packaging & Bottling"),
   show the results narrow.
2. Click into a company profile — Overview tab, point out a couple of
   fields you'll reference later in the Ask AI section (e.g. maturity
   score, funding).
3. Problems Solved tab — show a mapped problem with its ROI/payback fields.
4. Newsletter tab — click "Refresh news now" on a real, well-known vendor.
   Show real articles populate with source/date/link.
5. Open a second, smaller/obscure company's Newsletter tab and show the
   honest "No recent news found" state. Say explicitly: "This is
   intentional — an empty state here is a pass, not a failure. A tab full
   of unrelated articles would score worse."

## 4. Ask AI with citations (90 sec)

1. Ask an in-dataset question whose answer you can immediately verify
   against the CSV/profile you just showed (e.g. "What is [Company]'s
   maturity score?"). Point out the inline `[S1]` citation and click it —
   show it either jumps to the company profile or opens the news article.
2. Ask a clearly out-of-dataset question (e.g. "What is [Company]'s CEO's
   phone number?"). Show the honest refusal. Say: "This matters more than
   it looks — a confidently wrong answer here would fail the round-trip
   fidelity check; the refusal is the correct behavior."
3. (Optional, strong) Run `make eval` in the terminal, let the pass/fail
   table print, and say: "This is the same check, automated — ten
   ground-truth questions from the CSVs, checked every time I change
   anything upstream."

## 5. Admin discovery, live (2-3 min — this is the highest-scrutiny section)

1. Log into `/admin`.
2. Run a discovery for a sector/country combo (ideally one not heavily
   represented in the current dataset, so the result is clearly new).
3. While it runs, narrate: "This queries real web/news search first, then
   feeds only those retrieved snippets to the LLM for extraction — the
   model is never allowed to name a company that isn't in a snippet."
4. Show a candidate card: point at the confidence score and the evidence
   links. Click one — show it's a real, live URL.
5. If a candidate got rejected automatically (no source URL, or an
   unresolvable website), mention it: "This one didn't make it to review at
   all — zero source URLs / the site didn't resolve, so it's rejected before
   a human ever sees it."
6. Approve one candidate.
7. Immediately refresh the Directory — show the new company is there, with
   no restart.
8. Ask Ask AI a question about that exact company — show it's answered,
   cited, live, in the same session.

## 6. Anti-hallucination approach (60-90 sec)

Say the explicit list (this maps directly to `docs/architecture.md` §5):
1. Retrieval before extraction, always — the model only sees real snippets.
2. Mandatory evidence — zero-source candidates are dropped before review.
3. Cited URLs are cross-checked against what was actually retrieved.
4. Website verification — a live HTTP check, not a trust-the-model check.
5. Transparent confidence scoring — a visible formula, not a black-box claim.
6. De-duplication against both existing companies and other pending
   candidates.
7. Human approval is mandatory — nothing reaches the directory without it.
8. Malformed model output fails closed to zero candidates, never a guess.

(Optional, if you have time: briefly switch `WEB_SEARCH_PROVIDER`/`ANTHROPIC_API_KEY`
to mock and re-run discovery once, live, to show it returns real fixture
data with a deliberately-rejected zero-URL candidate — this demonstrates the
gates are actually enforced in code, not just described.)

## 7. Validation approach, trade-offs, next steps (60-90 sec)

- "Round-trip fidelity is checked two ways: manually, by comparing Ask AI's
  answers to the CSV values directly, and automatically, via the eval
  harness I just ran."
- "The main trade-off I made deliberately: the RAG embedding is an offline
  hashing scheme, not a hosted semantic model — I traded some recall on
  paraphrase-heavy queries for zero network dependency and true incremental
  indexing. That's documented and swappable behind one interface."
- "With more time, I'd move retrieval off a full table scan onto a proper
  ANN index once the dataset grows past a handful of sectors, and I'd turn
  on the optional LLM relevance double-check for news at higher volume."

---

## Checklist before you stop recording

- [ ] Every "Live:" bullet from Section 8 of the brief was actually shown on
      screen, not just described
- [ ] At least one honest empty/refusal state was shown (news or Ask AI)
- [ ] The approve → directory → Ask AI loop was shown without a restart
- [ ] You stated the anti-hallucination controls out loud as an explicit list
- [ ] Total runtime is 5-10 minutes
