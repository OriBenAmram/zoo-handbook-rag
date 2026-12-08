# Zoo Handbook RAG

Small portfolio project: staff questions -> clean -> BigQuery -> RAG over an invented zoo staff handbook -> LLM answer with citations -> validation (unsure goes to a person) -> KPIs -> an interactive visual page + README.
The zoo is invented on purpose: the content does not matter, the mechanism does. The owner is learning each tool hands-on. Goal: a clear story, documented, reusable for any data role. Not production quality.

## Starting state
The folder contains only this `CLAUDE.md`. Nothing else exists yet: you create everything (repo files, folders, environment, data, code). Do not assume any file, dataset or table exists until you have created it.

## Problem statement
Repeated staff questions waste time twice: a senior guide is responsible for checking the sources and answering every time, and staff wait minutes for an answer in the help center. A bot answers from the staff handbook when it has a source and enough confidence, and hands everything else to a person.

Hand off to a person when ANY of these holds:
1. No chunk passes the similarity cutoff (no source).
2. The model's confidence is below the threshold.
3. Validation fails (invalid JSON, category not allowed, cited chunk was not retrieved).
4. The category always requires a person (e.g. incidents and injuries).

## Success is defined by the owner, not by you
The owner defines the problem, the KPIs, the targets and the baseline in his own DMAIC document. Do not propose, define or change KPIs or targets. In Phase 1, ask the owner to paste them and save them verbatim to `docs/problem.md` and `docs/kpis.md`. Later phases measure exactly those.

## Working rules
- Work one phase at a time, in plan mode. Each plan has this order: (1) the concepts and technologies involved, max 3 lines per technology; (2) the files you will write, the functions in each, and what each function is for; (3) the owner decisions the phase needs. Wait for my approval before building. Then build, run it and show real output.
- If a new tool/concept appears mid-phase, explain it in 3 lines max.
- Owner decisions: for each non-trivial choice write briefly: the decision to make, the options, your recommendation, and your DEFAULT (what you will do if I don't answer). Not a multiple-choice menu: I answer in free text. Wait for my answer; if I don't give one, use the default.
- Small commits, one per step. Tick a checkbox below when the step is verified working.
- Never commit secrets (.env, keys, credentials). Keep `.env.example` current (variable names only, no values).
- Ask before anything that costs money or changes cloud settings.
- Keep answers short.
- End every phase with a hands-on walkthrough of what each tool did (bq CLI, SQL, gcloud, Python libraries, git): rerunnable commands and real output. Commit per step; push to GitHub once at the end of each phase.
- Stack: Python 3.11+, BigQuery sandbox (GCP project id `support-triage-pipeline`, dataset `zoo_handling_rag`, display name "Zoo Handling RAG", location US), Anthropic API (small model), `sentence-transformers` for embeddings, ChromaDB as local vector DB, pytest. Repo name: `zoo-handbook-rag`. The owner works on Windows.
- Sandbox caveat: if MERGE/DML is blocked, get idempotency with deterministic IDs + load jobs (WRITE_TRUNCATE on a staging table, or a dedupe view).
- Mock generator: a fake answer generator that answers by simple keyword rules, used ONLY in unit tests, so tests run without an API key and without cost and give deterministic output. Never use it for any reported result.

## Domain: the invented zoo
- About 15 handbook documents in `kb/`, 300-1500 words each: feeding rules, opening hours and schedules, safety, animal care, tickets and visits, incident procedure, plus a few memos.
- Rules the model cannot guess or that go against common sense, at least one per category, some of them funny. Examples: lemurs get fruit only on Tuesdays, only from a senior keeper, never from visitors; hippos must be fed on Tuesday evenings only with classical music playing, otherwise they get angry and dangerous; when it is above 35 degrees, penguins are moved to the shade zone; red pandas are never fed in public; night walks need two keepers; incidents are reported within 30 minutes. List them in `kb/RULES.md` (for testing only, not indexed).
- Updated rules: some topics have an old document and a newer memo that contradicts it (e.g. bear area closing time: old 18:00, new memo 20:00). Every document has metadata `effective_date`. The answer must follow the newest and cite it.
- Questions about animals the zoo does not have (e.g. koalas): the right behavior is "not found" and a handoff, never invention.
- Categories (starting proposal): feeding, hours and schedules, safety, animal care, tickets and visits, incidents (always a person), other/unknown.
- Questions come only from staff, in a single format (staff form JSON), with about 5% broken rows.

### The KB is built so chunking matters (every question is tagged with its type)
- **Type A, rule with a far exception:** a section of about 400 words where the exception sits in the last paragraph. Fixed-size chunks cut the rule from its exception.
- **Type B, fact buried in a long document without headings:** a keepers' logbook of about 1500 words. Heading-based chunking would make one giant chunk.
- **Type C, many short entries:** animal fact sheets, one short entry each. Oversized chunks mix many animals.

## Chunking experiment (the part the owner finds most interesting)
Compare exactly two strategies:
- **Fixed-size:** about 150 words with about 30 words overlap. The simple baseline.
- **Parent-child:** search small child chunks, but return the whole parent section to the model (the parent of a document without headings is a window of about 600 words around the child).
Measure per case type: (a) retrieval hit rate (right source retrieved), (b) answer correctness. Found is not the same as correct: a chunk can be retrieved and still give a wrong answer if the exception was cut off. Report both.
Optional only after the main work is done: semantic chunking (split where the similarity between adjacent sentences drops).

## Showcase of interesting questions
Keep `docs/showcase.md`: the questions and answers that are the most interesting, both the ones that broke the system and the ones that worked great, with the result under each chunking strategy and a short explanation of why. Make them a little funny (hippos, lemurs, koalas). These feed the interactive page and the README.

## Roadmap
Layout: `src/`, `data/` (generated, gitignored except samples), `kb/`, `sql/`, `docs/`, `site/`, `tests/`.
Each phase: Essence, Owner decisions, steps.

### Phase 0 - Setup
Essence: get the repo, the cloud project and the credentials working, so every later phase can run.
- [x] Check the folder (only `CLAUDE.md` expected); create repo structure, venv, `.gitignore`, `.env.example`, `requirements.txt`
- [x] BigQuery sandbox + dataset `zoo_handling_rag`; auth via `gcloud auth application-default login` (the owner has already installed gcloud and is signed in)
- [x] Smoke test: one query from Python

### Phase 1 - Define (from the owner's documents) and create the zoo and the questions
Essence: record the problem and success exactly as the owner defined them, then invent the zoo and its questions, with a hidden answer key for measuring.
Owner decisions: categories; the mix of question types.
- [x] Ask the owner for the problem statement, KPIs, targets and baseline; save verbatim to `docs/problem.md` and `docs/kpis.md`
- [x] `docs/domain.md`: the zoo, categories, the rules list and the three case types
- [x] Question generator: about 400 questions, each belonging to a case type (A, B, C, updated rule, absent animal, mixed)
- [x] Inject mess: missing fields, bad timestamps, duplicates, malformed rows (about 5%)
- [x] Separate `truth.csv`: per question the true category, the expected key fact, whether a person is needed, and the case type. Evaluation only, never fed to the model

### Phase 2 - Ingest and clean
Essence: turn the raw staff-form file into one clean table in BigQuery, safely and repeatably.
Owner decisions: what counts as a bad row; how reruns avoid duplicates.
- [x] Parser and validation to one schema (id, ts, channel, text). Note: BigQuery load jobs fail on malformed JSON lines by default, so parse in Python first and quarantine bad lines
- [x] Bad rows go to a `quarantine` table with a reason
- [x] Load raw -> staging -> clean; rerun gives identical row counts (test it)

### Phase 3 - RAG part 1: indexing
Essence: prepare the handbook once, in advance: split documents into chunks, turn each into numbers (embedding), and store them in a vector DB that finds the closest ones fast.
Owner decisions: chunk size and overlap; parent size; metadata fields; embedding model.
- [ ] Write the `kb/` documents, the three case types and `kb/RULES.md`
- [ ] Parsing: clean text, keep headings and `effective_date`
- [ ] Two chunkers: fixed-size, and parent-child
- [ ] Embedding with `sentence-transformers`
- [ ] Two ChromaDB collections (one per strategy), with vector + text + metadata (doc id, section, parent id, effective_date)

### Phase 4 - RAG part 2: retrieval and augmentation
Essence: for each question, find the most relevant chunks by meaning, then build the prompt the model will see: instruction + sources + the question.
Owner decisions: top-k; similarity cutoff; how conflicting sources are handled (default: prefer the later `effective_date`).
- [ ] Query embedding, semantic search, top-k (default 3), cutoff (default 0.40)
- [ ] Parent-child: map each found child to its parent section
- [ ] Filtering: drop weak or duplicate chunks; sort conflicting versions by `effective_date`
- [ ] Context assembly with a source id next to each chunk
- [ ] Prompt builder; print 5 full example prompts for the owner to read. The question date (from `ts`) must go into the prompt: some rules are day-dependent (e.g. lemurs, hippos on Tuesdays)

### Phase 5 - Generation and validation
Essence: the model reads the prompt and returns a category, a confidence and an answer with citations. Code then checks it and sends doubtful ones to a person.
Owner decisions: confidence threshold (final after Phase 6); validation rules; the "no answer" behavior.
- [ ] Output JSON: `{category, confidence, answer, cited_chunk_ids}`
- [ ] Validation: valid JSON, category allowed, cited ids really retrieved, confidence >= threshold, category not in the always-a-person list
- [ ] No chunk passes the cutoff -> "not found" without calling the model
- [ ] Failures go to `human_review`; the rest to `answered`
- [ ] Run on all clean rows with both chunking strategies, write results to BigQuery, log tokens and cost

### Phase 6 - Evaluate
Essence: measure honestly how often the system is right, and use the numbers to make the open decisions.
Owner decisions: which chunking to keep; the threshold.
- [ ] Chunking experiment: both strategies, per case type, retrieval hit rate and answer correctness
- [ ] Grounding test: for each rule in `kb/RULES.md`, run the same questions three ways: (a) with RAG, (b) without retrieval, (c) with the relevant document removed from the index. Expected: (a) states the zoo rule and cites it; (b) gives a generic answer; (c) says "not found" or hands off. Report the share of answers containing the zoo-specific fact
- [ ] Citation check: every cited id was retrieved, and the cited chunk contains the claim (spot-check 20)
- [ ] Updated-rule check: answers follow the newest document
- [ ] Accuracy vs `truth.csv`, per category; 30-row hand-labeled golden set by the owner
- [ ] Threshold sweep: auto-rate vs accuracy; choose and justify
- [ ] Fill `docs/showcase.md` and `docs/prompt-notes.md` (prompts that worked or failed)

### Phase 7 - Measure the owner's KPIs
Essence: compute exactly the KPIs the owner defined in `docs/kpis.md` from the real results, compare to targets and baseline, show a trend.
Owner decisions: whether any target changes now that we have real numbers; alert thresholds; owners.
- [ ] SQL views in `sql/` for every KPI in `docs/kpis.md`, target and actual side by side
- [ ] The acceptance checks from `docs/kpis.md` as pass/fail tests
- [ ] Alert rule: flag a day when a KPI crosses its threshold
- [ ] Daily counts for the trend line
- [ ] Export a small JSON snapshot to `site/data.json`

### Phase 8 - Interactive visual page
Essence: one page that tells the story and lets a visitor try it: pick one of three funny questions and watch what happens, or (locally, with a key) type their own.
Owner decisions: which 3 questions; style.
- [ ] Page contents: problem, pipeline diagram, KPI tiles, trend chart, the chunking comparison per case type, decisions and limits
- [ ] Demo: pick one of 3 preset funny questions (from `docs/showcase.md`); the page shows the question, what each chunking strategy retrieved, the final prompt, the model's answer, the validation result, and the scenarios we expected for each chunking and why
- [ ] The 3 demos show real recorded outputs from actual runs (labeled as recorded); the page works as a static page with no key
- [ ] Free-text box: only rendered when a local server is running and `ANTHROPIC_API_KEY` is set (small local server, e.g. Flask). Without a key the box is not rendered at all, so no part of the page is broken
- [ ] `site/build.py` generates the page from `data.json` and the recorded demos; screenshots into `docs/`

### Phase 9 - README
Essence: the written story a reader understands in two minutes.
- [ ] Problem, diagram (mermaid), how to run (including the optional live mode with a key), results with screenshots
- [ ] KPI table from `docs/kpis.md`, target vs actual
- [ ] Maturity table: levels 1 manual -> 2 scripted -> 3 automated with validation -> 4 monitored with feedback loop; mark where this project is and what level 4 needs
- [ ] DMAIC mapping: Define = Phase 1, Measure = baseline and clean data, Analyze = Phase 6, Improve = RAG + validation, Control = Phase 7 (the owner provides the DMAIC write-up)
- [ ] "Interesting things" section: short bullets of non-trivial learnings; the owner supplies the text (how cosine similarity works; a similarity score has no absolute meaning; top-k vs cutoff; the grounding test; chunking depends on document structure; found is not the same as correct). Add each with its measured result
- [ ] "In production I would use": Dataflow for streaming ingest, Spanner or a graph API layer for serving, BigQuery `VECTOR_SEARCH` or a managed vector DB, orchestration and monitoring
- [ ] Honest limits (synthetic data, small golden set, small embedding model)

## Running example (use it in every phase and show real versions of it in outputs)
1. Raw staff form (JSON): `{"id":"Q-0412","ts":"2026-11-17T09:12:03Z","channel":"staff-form","subject":"Lemur feeding","body":"A visitor wants to give the lemurs some apple. Is that okay today?"}` (2026-11-17 is a Tuesday)
2. Bad row -> quarantine: `{"id":"Q-0413","ts":"14/11/26 ??","channel":"staff-form","subject":"","body":null}`; reason: missing body, unparseable timestamp. A second `Q-0412` is dropped and counted.
3. Parsed row: `id=Q-0412 | ts=2026-11-17T09:12:03Z | channel=staff-form | text="Lemur feeding. A visitor wants to give the lemurs some apple. Is that okay today?"`
4. KB document `kb/lemur-feeding.md`: sections Overview, Visitor feeding (about 400 words; the last paragraph holds the exception: only a senior keeper may give fruit, and only on Tuesdays), Keeper schedule.
5. Fixed-size chunks cut that section: `kb-03-f4` holds the rule "visitors never feed lemurs", `kb-03-f5` holds the exception. Parent-child keeps child chunks small and returns the whole parent section `kb-03-p2`.
6. Retrieval with fixed-size finds `kb-03-f4` (0.71) but not the exception; with parent-child it finds the child (0.71) and returns the full section. An unrelated chunk (0.32) is dropped by the 0.40 cutoff.
7. Prompt the model sees: instruction ("answer only from the sources, cite ids, say if unsure") + `[kb-03-p2] ...` + the question.
8. Answer with parent-child: `{"category":"feeding","confidence":0.93,"answer":"Visitors may not feed the lemurs. Only a senior keeper may give fruit, and only on Tuesdays, which today is.","cited_chunk_ids":["kb-03-p2"]}`. With fixed-size the answer says "no" and misses the exception: found, but not correct.
9. Validation: JSON valid, category allowed, cited id was retrieved, 0.93 >= threshold -> table `answered`.
10. Counter-cases: "where do the koalas sleep?" -> no chunk passes the cutoff -> "not found", no model call -> `human_review`. "A visitor fell near the otters" -> always-a-person category -> `human_review`. Bear area closing time -> two documents conflict -> the answer follows the later `effective_date` and cites it.
11. Funny showcase case: "It's Tuesday 19:00 and the hippos are restless, what do we do?" -> the answer must include the classical-music rule and cite it; without retrieval the model gives a generic answer.

## Definition of done
Fresh clone + `.env` -> documented commands reproduce the numbers; the page and README tell the story in 2 minutes.