# Zoo Handbook RAG

**When should a bot answer a staff question, and when should a person?** A small end-to-end RAG pipeline over an invented zoo staff handbook: staff questions → clean → BigQuery → retrieval → Claude → validation (unsure goes to a person) → KPIs → an interactive page.

![The page: three recorded questions, two chunking strategies side by side](docs/img/hero.gif)

<!-- OWNER TEXT: Intro. Paste the owner's intro section here. -->
> *Intro: owner's text to be merged here.*

The zoo is invented on purpose: the content does not matter, the mechanism does. Its rules are chosen so a model cannot guess them (lemurs get fruit only on Tuesdays and only from a senior keeper; hippos are fed on Tuesday evenings only, with classical music playing), so any answer that contains one came from the handbook.

## How it works

```mermaid
flowchart LR
    A[Staff form JSON<br/>~5% broken rows] --> B[Parse & validate<br/>Python]
    B -->|bad rows| Q[(quarantine)]
    B --> C[(BigQuery<br/>clean_questions)]
    C --> R[Retrieve<br/>ChromaDB, top-3, cutoff 0.40]
    R -->|nothing passes| H
    R --> P[Prompt<br/>sources + effective dates + question date]
    P --> M[Claude Haiku 5.5<br/>JSON: category, confidence, answer, citations]
    M --> V{Validate}
    V -->|all checks pass| AN[(answered)]
    V -->|low confidence, invalid,<br/>cited id not retrieved,<br/>not found, incident| H[(human_review)]
    AN --> K[KPI views, alerts,<br/>acceptance checks]
    H --> K
    K --> S[site/data.json → page]
```

A question goes to a person when **any** of these holds: no chunk passes the similarity cutoff, the model's confidence is below the threshold, validation fails (invalid JSON, category not allowed, a cited chunk that was not retrieved, no citation), the model says "not found", or the category always needs a person (incidents and injuries).

<!-- OWNER TEXT: RAG section. Paste the owner's RAG explanation here. -->
> *RAG: owner's text to be merged here.*

<!-- OWNER TEXT: Chunking section. Paste the owner's chunking explanation here. -->
> *Chunking: owner's text to be merged here.*

## Results

All numbers are from real runs on 402 clean questions (420 raw lines, 13 quarantined, 5 duplicates dropped), each answered with both chunking strategies by `claude-haiku-5-5`. The full tables are in [docs/results.md](docs/results.md) and on the page (`site/index.html`).

### KPIs: target vs actual (operating threshold 0.70)

KPIs and targets are the owner's, from [docs/kpis.md](docs/kpis.md). Computed by the SQL views in [sql/kpi_views.sql](sql/kpi_views.sql).

| KPI | Target | Fixed-size | Parent-child |
|---|---|---|---|
| Automatic handling (answerable questions answered automatically) | ≥ 60% | 53.6% ✗ | **72.3% ✓** |
| Accuracy (automatic answers that are correct) | ≥ 95% | 85.6% ✗ | 81.9% ✗ |
| Wrong answers (questions with no handbook answer that were answered) | ≤ 5% | **0.0% ✓** | **0.0% ✓** |
| (second reading: wrong among answered = 1 − accuracy) | ≤ 5% | 14.4% ✗ | 18.1% ✗ |
| Cost per question | ≤ $0.01 | **$0.0003 ✓** | **$0.0003 ✓** |

Acceptance checks (pass/fail, `pytest -m acceptance`): **A1** "the answer contains the zoo-specific fact" **fails**: 70 of 423 automatic answers miss it. **A2** "a rerun creates no duplicate rows" **passes**.

**What still misses a target:** accuracy (both strategies), automatic handling for fixed-size, and acceptance check A1. Two templated rules cause 61 of the 70 wrong answers (see below).

![KPI tiles](docs/img/kpis.png)

### The threshold

The operating point is **0.70**. Across the full sweep 0.50-0.90, **no threshold meets both the 60% automation and the 95% accuracy target, for either strategy.** The wrong answers are confident (0.80-0.90), so raising the threshold mostly throws away correct answers. A selection rule fixed in advance (choose on one half of the questions, split by id hash, and report on the other half) produced **0.90**. It is shown as what the rule produced and **not adopted**, because it hands off most answerable questions and still misses 95% for parent-child (test half: fixed 25.9% auto / 97.8% accuracy, parent-child 39.1% / 91.2%).

> *Post-hoc diagnostic, not a result:* computed after seeing which rules fail. Leaving out the two bear rules, parent-child at 0.70 would reach 68.6% automatic handling and 98.0% accuracy. This shows where the gap is, not how good the system is.

![Threshold sweep](docs/img/sweep.png)

### Chunking: found is not the same as correct

| Question type | Fixed-size: right doc retrieved / answer correct | Parent-child: right doc retrieved / answer correct |
|---|---|---|
| A: rule with a far exception | 70 / **37** of 74 | 74 / **68** of 74 |
| B: fact buried in a long logbook (no headings) | 55 / **49** of 60 | 46 / **36** of 60 |
| C: many short fact sheets | 52 / **52** of 82 | 75 / **75** of 82 |
| updated: old document vs newer memo | 60 / 45 of 60 | 60 / 39 of 60 |
| mixed: needs two documents | 60 / 28 of 60 | 59 / 29 of 60 |

Parent-child wins where the exception sits at the end of a section (A) and on short entries (C). Fixed-size wins on the long logbook without headings (B). On mixed questions both strategies retrieve the right documents but often fail to combine them. **Caveat:** the two strategies differ in two variables (the size of the searched pieces and what the model reads), so this compares two pipelines, not "returning the parent" on its own.

![Chunking comparison](docs/img/chunking.png)

### Grounding: from the handbook, or from the model's head?

One real question per handbook rule (26 rules), asked three ways:

| | Answer contains the zoo-specific rule | Handed to a person |
|---|---|---|
| With RAG | 21 / 26 | 11 / 26 (incidents and low confidence) |
| No retrieval | 1 / 26 (a loose word match) | 0 / 26 |
| Relevant document removed | 0 / 26 | 26 / 26 |

Questions about animals the zoo does not have ("where do the koalas sleep?"): **0 of 80 answered**. The similarity cutoff stopped only 8-12% of them; the prompt rule "answer not found, even if you know the answer" stopped the rest.

### Where it fails, and one fix attempt

Errors cluster by rule because questions come from templates. The two bear-hours rules cause 61 of the 70 wrong answers. The bear memo says the bear section closes at 20:00, *but* guests leave when the main gates close, and gates close at 17:00 from October to March. The gate time sits in a different section of the opening-hours document, and whole-section parents cannot connect the two sections. Parent-child answered "20:00" all 40 times, confidently. (Twist: my own answer key said 20:00 at first. The LLM judge's disagreements exposed it, and the model was right.)

**One bounded fix (v2, post-hoc):** also return the sections just before and after each retrieved section. Top-5 was tried first and rejected: it brought the gate hours into the sources for only 5/40 bear questions, while neighbouring sections did it 40/40. On the 40 bear rows, v2 cut wrong answers from 40 to 25 (correct 0 → 8). A 40-row regression sample was unchanged (19 → 19 correct, 0 → 1 wrong). v2 cost $0.05 and used 36% more input tokens on the same rows. Retrieval gap closed, reasoning gap still open: the model sees 17:00 but often still leads with 20:00. **Not fixed, so v1 stays the reported result.** These v2 numbers were measured on the rows the fix was designed for, so they are not held-out.

### Interesting things

<!-- OWNER TEXT: Interesting things. The owner supplies the text for each bullet; the measured result is already filled in. -->
- **How cosine similarity works.** *(owner text)* Measured: embeddings are unit vectors, so cosine = dot product; top-1 scores ranged 0.27-0.82.
- **A similarity score has no absolute meaning.** *(owner text)* Measured: "koala" questions score a median 0.47-0.48, the same as real logbook and fact-sheet questions.
- **Top-k vs cutoff.** *(owner text)* Measured: top-3 always returns three chunks; the 0.40 cutoff stopped only 8-12% of absent-animal questions.
- **The grounding test.** *(owner text)* Measured: zoo fact in 21/26 answers with RAG, 1/26 without retrieval, 0/26 with the document removed.
- **Chunking depends on document structure.** *(owner text)* Measured: parent-child 68 vs 37 correct on type A; fixed-size 49 vs 36 on the logbook (type B).
- **Found is not the same as correct.** *(owner text)* Measured: fixed-size retrieved the right document for 70/74 type-A questions but answered 37 correctly; mixed questions: 60/60 retrieved, 28 correct.

## Run it yourself

Requirements: Python 3.11+, a Google Cloud project with the BigQuery sandbox (free), `gcloud` installed, and, only for the paid steps, an Anthropic API key. Windows commands shown; on macOS/Linux use `source .venv/bin/activate` and `cp`.

```powershell
git clone https://github.com/OriBenAmram/zoo-handbook-rag; cd zoo-handbook-rag
python -m venv .venv; .venv\Scripts\activate; pip install -r requirements.txt
copy .env.example .env          # fill GCP_PROJECT_ID, BQ_DATASET, BQ_LOCATION; ANTHROPIC_API_KEY only for paid steps
gcloud auth application-default login

python -m src.generate_questions --n 400 --seed 42   # questions + answer key (same seed = same files)
python -m src.ingest                                 # raw -> staging -> quarantine -> clean (BigQuery, free)
python -m src.index                                  # chunk, embed, two ChromaDB collections (local, free)
python -m src.rag_demo --examples                    # see retrieval and the exact prompts (free)

python -m src.answer --dry-run                       # calls needed + cost estimate (free)
python -m src.answer --all                           # PAID ~ $0.23, capped at $1, cached
python -m src.evaluate --judge                       # PAID ~ $0.15, capped at $0.35, cached
python -m src.grounding --run                        # PAID ~ $0.01, capped at $0.10
python -m src.iterate_v2 --run                       # optional PAID ~ $0.05 (the v2 attempt)
python -m src.evaluate --report --write              # tables -> docs/results.md, BigQuery eval_rows (free)

python -m src.kpis                                   # KPI views, target vs actual, alerts (free)
python -m src.export_site; python -m src.record_demos; python site/build.py   # the page
start site\index.html                                # static page: works with no key

pytest -q                    # unit tests, no key, no cost (a keyword mock stands in for the model)
pytest -m bq                 # SQL views vs Python, rerun idempotency (BigQuery, free)
pytest -m acceptance         # the owner's acceptance checks: A1 currently fails, A2 passes
```

**Live mode (optional, local only):** with `ANTHROPIC_API_KEY` in `.env`, run `python site/server.py` and open http://127.0.0.1:5000. A box appears where you can type your own question; both strategies answer it (about $0.0006 per question, session cap $0.05). Without a key the box is not rendered and the page shows only the recorded demos.

Every model reply is cached in `data/runs/`, so rerunning never pays twice. A fresh clone has no cache, so the paid steps run again, and model outputs are not fully deterministic (see Reproducibility).

## How I built it

Ten phases, one at a time, each planned, approved, built, run, committed per step and pushed ([CLAUDE.md](CLAUDE.md) is the roadmap and the log). **Total API cost of the whole project: $0.44** (generation $0.23, judge $0.15, grounding $0.01, v2 $0.05).

| Step | Tools | What it does |
|---|---|---|
| Define | Markdown | Problem, KPIs and targets saved verbatim from the owner's DMAIC document ([docs/problem.md](docs/problem.md), [docs/kpis.md](docs/kpis.md)) |
| Data | Python | 15 handbook documents with three built-in chunking traps; 420 staff-form lines with ~5% mess; a hidden answer key |
| Ingest | Python, BigQuery load jobs, SQL | Parse in Python, quarantine bad lines with reasons, `WRITE_TRUNCATE` loads + a `QUALIFY` dedupe, so reruns give identical counts |
| Index | sentence-transformers (all-MiniLM-L6-v2), ChromaDB | Two collections: fixed 150/30 words, and parent-child (~60-word children, whole-section parents, 600-word windows for the logbook) |
| Retrieve & prompt | ChromaDB, Python | Top-3, cutoff 0.40, child → parent, newer `effective_date` first, question date in the prompt |
| Generate & validate | Anthropic SDK, structured outputs | Claude Haiku 5.5 at low effort; JSON schema; code checks route to `answered` or `human_review` |
| Evaluate | Python, LLM judge | Deterministic checks first, a capped Haiku judge for facts, threshold sweep with a tune/test split, grounding test |
| Control | BigQuery views, pytest | KPI views, daily alerts, acceptance checks as tests, JSON snapshot |
| Show | HTML/SVG, Flask (optional) | One static page with recorded demos; optional live mode |

### DMAIC mapping

<!-- OWNER TEXT: DMAIC write-up. The owner provides the DMAIC narrative; the mapping below links it to the code. -->

| DMAIC | In this project |
|---|---|
| **Define** | Phase 1: the owner's problem statement, KPIs, targets and baseline (5 minutes per question, all by a person; an assumption) |
| **Measure** | Baseline + clean data: Phase 2 ingest (quarantine, dedupe, idempotent reruns) and the answer key |
| **Analyze** | Phase 6: chunking experiment, grounding test, per-rule errors, threshold sweep |
| **Improve** | RAG + validation (Phases 3-5), plus the bounded v2 retrieval fix |
| **Control** | Phase 7: KPI views target vs actual, daily alert rule, acceptance tests, the page |

### Maturity

| Level | What it means | Here |
|---|---|---|
| 1 Manual | A senior guide answers every question | the baseline |
| 2 Scripted | A script answers from the handbook | ✓ |
| 3 Automated with validation | Answers are checked in code; anything doubtful goes to a person; results and KPIs land in a warehouse | **✓ this project** |
| 4 Monitored with feedback loop | Runs on a schedule; alerts reach an owner; reviewer corrections flow back into the evaluation set and the handbook; drift and cost are tracked over time | partly: alert view and daily KPIs exist. Missing: a scheduler, alert delivery with named owners, a reviewer feedback table that grows the golden set, and re-evaluation on every handbook change |

### In production I would use

- **Dataflow** (or Pub/Sub + Dataflow) for streaming ingest instead of batch load jobs.
- **BigQuery `VECTOR_SEARCH`** or a managed vector database instead of a local ChromaDB folder.
- **Spanner or a small graph/API layer** for serving answers and reviewer actions with low latency.
- **Orchestration and monitoring:** Cloud Composer/Workflows for scheduled runs, Cloud Monitoring alerts on the KPI views, a reviewer UI whose corrections become labelled data.
- **Per-fact supersession** instead of marking a whole document "superseded", and a retrieval step that can follow references between sections (the bear-hours failure).

## Limitations

- **Synthetic data:** an invented zoo, 402 invented questions from templates, one month (November 2026), and one answer key written by the same person who wrote the handbook. The numbers show the mechanism, not real-world performance. Errors cluster by template rule.
- **Tuning and reporting data.** The headline KPIs at 0.70 use all 402 questions and are descriptive. The threshold rule was run on one half (split by id hash) and reported on the other; both halves come from the same generator (about 200 questions each), so even the test half is not truly independent.
- **The judge is the same model family** as the generator (Claude Haiku 5.5 judging Claude Haiku 5.5). It agrees with a plain key-fact match on 95% of judged rows and is stricter where they disagree; on the winter bear questions it is stricter than it should be (fixed-size accuracy is 85.6% by the judge, 92.2% if those rows are scored by "contains 17:00"). A 30-row hand-labelled golden set ([docs/golden_set.csv](docs/golden_set.csv)) is still waiting for labels.
- **Two variables change between the chunking strategies**, so the chunking comparison is between pipelines, not a controlled test of one knob.
- **The v2 fix was designed after seeing the v1 errors** and measured on the rows it targets plus a 40-row regression sample; its numbers are not held-out.
- **Small embedding model** (all-MiniLM-L6-v2, 384 dimensions) and a small, cheap generator; a larger model might reason through the winter clause.

## Reproducibility

- **Model outputs are not fully deterministic.** The same prompt sent twice can return a slightly different answer or confidence, so a fresh rerun may move the numbers a little.
- Every model reply is cached (`data/runs/results.jsonl`, keyed by question, strategy, prompt hash and model; the judge cache also keys on the expected fact). A rerun reuses it and makes no new API calls, so the reported numbers stay stable and are never paid for twice.
- Each result row in BigQuery (`answered`, `human_review`, `results_v2`) carries the `model` and the `run_id`; `generation_runs` and `eval_runs` keep one row per paid run with calls, tokens, cost and status.
- Model: `claude-haiku-5-5` (set in `src/generation_config.py`; `ANTHROPIC_MODEL` in `.env` overrides it, and a model without a known price is refused). Every paid step has a hard budget cap.
