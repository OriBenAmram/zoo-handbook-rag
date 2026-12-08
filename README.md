# Zoo Handbook RAG: staff questions answered with sources, or handed to a person

Zoo staff ask a question in plain words. The system finds the right handbook page, answers with citations, and sends anything uncertain to a human.
Built with Python, SQL on BigQuery, vector search and the Claude API, and measured on 402 questions.

<img src="docs/hero.gif" width="100%" alt="Recorded output from the real run">

*Recorded output from the real run. No key needed.*

## Contents

- [Intro](#intro)
- [What is RAG](#what-is-rag)
- [The chunking experiment](#the-chunking-experiment)
- [Results](#results)
- [Run it yourself](#run-it-yourself)
- [How I built it](#how-i-built-it)
- [Honest limits and production](#honest-limits-and-production)

## Intro

I built this project to get hands-on with RAG, SQL and BigQuery. I also worked in DMAIC terms (Define, Measure, Analyze, Improve, Control). I left the formal write-up out of this README, but the method shaped the work, especially the RAG part.

I started from a concrete problem: zoo staff who need an answer wait for a person to check a long handbook. That is slow, and the quality depends on who checks. I set out to replace that wait with AI. The AI must stay safe, so it answers only when it is sure, cites its source, and hands everything else to a person.

I decided the non-trivial part is chunking, meaning how the handbook is cut into searchable pieces. The handbook is written so that cutting matters. Some rules sit in exceptions that a careless cut separates from their rule, and some rules were updated by a newer memo. The project therefore runs the same 402 questions through two chunking strategies and compares them, per question type.

The zoo is invented on purpose. Its rules are ones a model cannot guess. Lemurs get fruit only on Tuesdays, and only from a senior keeper. Hippos are fed on Tuesday evenings only, with classical music playing. When an answer contains such a rule, it came from the handbook.

## What is RAG

RAG means retrieval-augmented generation. A language model on its own answers from what it learned in training. With RAG, the system first finds the relevant pages in your own documents. It then hands those pages to the model, together with the question. The model answers from those pages and says which ones it used. This project runs RAG in four stages.

1. **Indexing.** The 15 handbook documents are cut into pieces. Each piece becomes a list of 384 numbers, called a vector, that captures its meaning. The vectors are stored in a local vector database (ChromaDB).
2. **Retrieval.** The question becomes a vector in the same way. The system takes the 3 closest pieces and drops any piece with a similarity below 0.40. If no piece is left, the question goes straight to a person and the model is never called.
3. **Augmentation.** The kept pieces go into the prompt, each with its id and effective date. When an old document and a newer memo disagree, the newest effective date wins. The prompt also carries the date the question was asked, because some rules depend on the weekday.
4. **Generation and validation.** Claude Haiku 5.5 returns JSON with a category, a confidence, an answer and the ids of the pieces it cited. Code then checks the reply. It must be valid, cite only pieces that were retrieved, reach the confidence threshold, and not be an incident. Any failure sends the question to a person.

A similarity score only says how close two texts are. It is not the chance that an answer is right. It also means something only when compared with other scores from the same embedding model.

## The chunking experiment

**Fixed-size**
- Search unit: about 150 words, with 30 words of overlap between neighbouring pieces.
- What the model reads: the same 150-word pieces that were found.
- Risk: a cut can separate a rule from its exception, so the model sees only half of it.

**Parent-child**
- Search unit: small pieces of about 60 words, cut at sentence ends.
- What the model reads: the whole parent section the small piece belongs to. A document without headings uses a 600-word window around the piece instead.
- Risk: a fact that sits in a different section never reaches the model, and the prompts are longer.

The two strategies differ in more than one variable, so the result compares two pipelines and not single causes.

## Results

Parent-child answers more questions automatically, 72.3% against 53.6% for fixed-size. Neither strategy reaches the 95% accuracy target. No question about an animal the zoo does not have was ever answered, and each question costs about $0.0003.

All numbers come from real runs on 402 clean questions, each answered with both strategies. Full tables are in [docs/results.md](docs/results.md).

### KPIs at the operating threshold 0.70

The KPIs and targets come from my own definition in [docs/kpis.md](docs/kpis.md). The SQL views in [sql/kpi_views.sql](sql/kpi_views.sql) compute them.

| KPI | Target | Fixed-size | Parent-child |
|---|---|---|---|
| Automatic handling (answerable questions answered automatically) | at least 60% | 53.6% (fail) | 72.3% (pass) |
| Accuracy (automatic answers that are correct) | at least 95% | 85.6% (fail) | 81.9% (fail) |
| Wrong answers (questions with no handbook answer that were answered) | at most 5% | 0.0% (pass) | 0.0% (pass) |
| Wrong among answered (second reading of the same KPI) | at most 5% | 14.4% (fail) | 18.1% (fail) |
| Cost per question | at most $0.01 | $0.0003 (pass) | $0.0003 (pass) |

![KPI tiles from the page](docs/img/kpis.png)

### Coverage per question type

Answered automatically, out of the questions the handbook can answer. The number in brackets is how many of those answers were correct.

| Question type | Fixed-size | Parent-child |
|---|---|---|
| A, rule with a far exception | 39 of 74 (34 correct) | 59 of 74 (55 correct) |
| B, fact buried in a long logbook | 17 of 60 (17 correct) | 27 of 60 (27 correct) |
| C, many short fact sheets | 50 of 82 (50 correct) | 71 of 82 (71 correct) |
| Updated rule, old document against a newer memo | 57 of 60 (42 correct) | 60 of 60 (39 correct) |
| Mixed, needs two documents | 17 of 60 (11 correct) | 26 of 60 (7 correct) |
| Absent animal, must go to a person | 0 of 40 answered | 0 of 40 answered |

Finding the right document is not the same as answering correctly. Fixed-size retrieved the right document for 70 of 74 type A questions but got only 37 right. Parent-child got 68 right. On the logbook without headings, fixed-size was better, with 49 correct against 36.

![Chunking comparison from the page](docs/img/chunking.png)

### Answerable questions that went to a person

The handbook could answer 336 questions per strategy. Fixed-size still handed 156 of them to a person, and parent-child handed off 93. In 57 and 48 of those cases the answer was already correct. The system errs on the side of caution, which is safe but costs automation.

| Main reason for the hand-off | Fixed-size | Parent-child |
|---|---|---|
| Low confidence, with no other check failing | 72 | 49 |
| The model said "not found" | 36 | 29 |
| No piece passed the similarity cutoff | 26 | 12 |
| The model labelled the question as an incident | 22 | 3 |
| Total handed off | 156 of 336 | 93 of 336 |

Together, "not found" and "no piece passed the cutoff" cover 62 answerable questions for fixed-size and 41 for parent-child.

### The threshold

The operating point is 0.70. I swept the threshold from 0.50 to 0.90. No threshold meets both the automation target and the accuracy target, for either strategy. For parent-child, accuracy moves only from 83.5% at 0.50 to 91.0% at 0.90. Automatic handling drops from 84.8% to 39.6% over the same range. The wrong answers come with high confidence, so a higher threshold mostly removes correct ones.

A selection rule was fixed in advance. It picks the threshold on one half of the questions and reports it on the other half. It produced 0.90. That is shown as what the rule produced and is not adopted. On the test half at 0.90, fixed-size answers 25.9% automatically at 97.8% accuracy. Parent-child answers 39.1% at 91.2% accuracy.

### Grounding test

Each of the 26 handbook rules got one real question, asked three ways.

| Setup | Answer contains the zoo rule | Sent to a person |
|---|---|---|
| With the handbook (RAG) | 21 of 26 | 11 of 26 |
| No retrieval, the model alone | 1 of 26 (a loose word match) | 0 of 26 |
| Relevant document removed | 0 of 26 | 26 of 26 |

### The bear-hours finding

Two rules about the bear area cause 61 of the 70 wrong answers. A memo moves the bear closing time to 20:00. The same memo says guests leave when the main gates close, and gates close at 17:00 from October to March. All questions are from November, so the right answer is 17:00. The gate time sits in a different section of the opening-hours document. Parent-child returns whole sections, so the model never saw it. It answered 20:00 in all 40 cases, with high confidence. My first answer key also said 20:00. The LLM judge disagreed with it, and the model turned out to be right.

I tried one fix, which I call v2. Parent-child also returns the sections just before and after each retrieved section. Taking the top 5 pieces instead of 3 was tried first and rejected. It brought the gate hours in for only 5 of 40 bear questions. Neighbouring sections did it for all 40.

| Rows (parent-child) | v1 answered wrong | v2 answered wrong | v1 answered correct | v2 answered correct |
|---|---|---|---|---|
| 40 bear questions | 40 | 25 | 0 | 8 |
| 40-row sample of all other types | 0 | 1 | 19 | 19 |

v2 used 36% more input tokens on these rows and cost $0.05 in total. The model now sees the gate hours but often still leads with 20:00. The gap is not fixed, so v1 is the reported result. v2 was designed after seeing the errors, so its numbers are not held out.

### Errors by rule

| Rule | Fixed-size wrong | Parent-child wrong |
|---|---|---|
| R06 bear area closing time | 15 | 21 |
| R25 school group late visit to the bears | 6 | 19 |
| R10 staff guest passes not valid on weekends | 3 | 2 |
| R07 reptile house in school holidays | 2 | 0 |
| R01 lemur fruit only from a senior keeper | 0 | 1 |
| R03 hippos fed only on Tuesday evenings | 0 | 1 |
| All other rules | 0 | 0 |

### Judge, golden set and acceptance checks

An LLM judge (Claude Haiku 5.5) decided whether each answer states the right fact. It agrees with a plain text match of the expected fact on 95.2% of the 544 judged rows.

The golden set in [docs/golden_set.csv](docs/golden_set.csv) has 30 parent-child rows, labelled with AI assistance and confirmed by me. The evaluation agrees with my correctness labels on 29 of 30 rows. The LLM judge alone agrees on 18 of the 19 rows it judged. The one disagreement is Q-0224, where the judge was stricter than me. My hand-off labels match the answer key on 30 of 30. They match the system's actual route on 23 of 30, and all 7 misses are unnecessary hand-offs. The labels come from the key facts in truth.csv, so this shows the pipeline is consistent, not independently validated. The set is stratified at 5 rows per question type, so these numbers must not be extrapolated to the full set.

Acceptance check A1 says every automatic answer must contain the zoo-specific fact. It fails, because 70 of 423 automatic answers miss it. Check A2 says a rerun must not create duplicate rows. It passes.

### Cost

The whole project cost $0.44 in API calls. Generation cost $0.23 for 757 calls. The judge cost $0.15, the grounding test $0.01 and the v2 attempt $0.05.

### Interesting things

- **How cosine similarity works.** Each text becomes a vector of 384 numbers with length 1. The similarity of two texts is then their dot product. Top-1 scores ranged from 0.27 to 0.82.
- **A similarity score has no absolute meaning.** Questions about koalas, which the zoo does not have, scored a median of 0.47 to 0.48. Real logbook and fact-sheet questions scored about the same.
- **Top-k against cutoff.** Top 3 always returns three pieces, even for nonsense. The 0.40 cutoff stopped only 8% to 12% of the absent-animal questions. A prompt rule stopped the rest, and none of 80 was answered.
- **The grounding test.** The zoo rule appeared in 21 of 26 answers with the handbook. It appeared in 1 of 26 without it, and in 0 of 26 with the document removed.
- **Chunking depends on document structure.** Parent-child won on rules with a far exception, 68 against 37 correct. Fixed-size won on the long logbook without headings, 49 against 36.
- **Found is not the same as correct.** On mixed questions both strategies retrieved the right documents almost every time. Only 28 and 29 of 60 answers were correct.

## Run it yourself

You need Python 3.11 or later, a Google Cloud project with the free BigQuery sandbox, and the gcloud tool. An Anthropic API key is needed only for the paid steps. The commands below are for Windows PowerShell.

```powershell
git clone https://github.com/OriBenAmram/zoo-handbook-rag; cd zoo-handbook-rag
python -m venv .venv; .venv\Scripts\activate; pip install -r requirements.txt
copy .env.example .env      # fill GCP_PROJECT_ID, BQ_DATASET, BQ_LOCATION (ANTHROPIC_API_KEY only for paid steps)
gcloud auth application-default login
```

These steps need no key and cost nothing.

```powershell
python -m src.generate_questions --n 400 --seed 42   # questions and answer key
python -m src.ingest                                 # raw, staging, quarantine, clean tables in BigQuery
python -m src.index                                  # chunk, embed, two ChromaDB collections
python -m src.rag_demo --examples                    # retrieval and the exact prompts
python -m src.answer --dry-run                       # model calls needed and a cost estimate
pytest -q                                            # unit tests, a keyword mock stands in for the model
start site\index.html                                # the page, with the recorded demos
```

These steps call the model. Each one has a hard budget cap and caches every reply, so a rerun never pays twice.

```powershell
python -m src.answer --all              # about $0.23, cap $1
python -m src.evaluate --judge          # about $0.15, cap $0.35
python -m src.grounding --run           # about $0.01, cap $0.10
python -m src.iterate_v2 --run          # optional v2 attempt, about $0.05
```

These steps rebuild the results, KPIs and page from what is stored. They need no key.

```powershell
python -m src.evaluate --report --write   # docs/results.md and the eval_rows table
python -m src.kpis                        # KPI views, target against actual, alert days
python -m src.export_site; python -m src.record_demos; python site/build.py
pytest -m bq                              # SQL views against the Python numbers
pytest -m acceptance                      # A1 currently fails, A2 passes
```

**Optional live mode.** Put ANTHROPIC_API_KEY in .env, run `python site/server.py` and open http://127.0.0.1:5000. A box appears where you can type your own question. Both strategies answer it for about $0.0006, with a $0.05 cap per session. Without a key the box is not shown.

## How I built it

| Phase | What was done | Technologies |
|---|---|---|
| 0 Setup | Repo, virtual environment, BigQuery dataset, a first query from Python | Python, gcloud, BigQuery sandbox, git |
| 1 Define | Problem and KPIs saved from my own document, the invented zoo, 420 staff questions with about 5% broken rows, a hidden answer key | Python, Markdown |
| 2 Ingest and clean | Parse in Python, quarantine bad rows with a reason, load into raw, staging and clean tables, reruns give identical counts | Python, BigQuery load jobs, SQL with QUALIFY |
| 3 Indexing | 15 handbook documents, two chunkers, 384-number vectors, one collection per strategy | sentence-transformers (all-MiniLM-L6-v2), ChromaDB |
| 4 Retrieval and prompt | Top 3, cutoff 0.40, child to parent, newest document first, question date in the prompt | ChromaDB, Python |
| 5 Generation and validation | JSON answers, code checks, routing to answered or human review, cost log, budget cap, reply cache | Anthropic API (Claude Haiku 5.5), structured outputs, BigQuery |
| 6 Evaluation | Text-match checks, an LLM judge, grounding test, threshold sweep with a tune and test split, one v2 fix attempt | Python, Claude Haiku 5.5 as judge, BigQuery |
| 7 KPIs | KPI views with target against actual, daily alert rule, acceptance checks as tests, a JSON snapshot | BigQuery SQL views, pytest |
| 8 Page | One static page with recorded demos, an optional live mode, screenshots and the hero animation | HTML, SVG, JavaScript, Flask, headless Chrome, Pillow |
| 9 README | This document | Markdown |

## Honest limits and production

- **Synthetic data.** The zoo, its 15 documents and the 402 questions are invented. Questions come from templates, so errors cluster by rule. The numbers show the mechanism, not real-world performance.
- **Small golden set.** Only 30 rows, labelled with AI assistance and confirmed by me. It is stratified at 5 per question type, so its agreement numbers do not carry over to the full set.
- **The judge comes from the same model family.** Claude Haiku 5.5 judged answers written by Claude Haiku 5.5. It is strict on the winter bear questions. Scoring those rows by a text match instead raises fixed-size accuracy from 85.6% to 92.2%.
- **Small embedding model.** all-MiniLM-L6-v2 is small and fast. A larger model might rank sections differently.
- **Two variables at once.** The strategies differ in piece size and in what the model reads. The comparison is between two pipelines, not one cause.
- **v2 was designed after seeing the results.** Its numbers come from the rows it was built for, plus a 40-row sample. They are not held out.
- **Tuning and reporting.** The threshold rule picked on one half of the questions and reported on the other. Both halves come from the same generator and hold about 200 questions each. The 0.70 numbers use all 402 questions and are descriptive.
- **Outputs are not fully deterministic.** The same prompt can return a slightly different answer. The reply cache keeps the reported numbers stable.

**In production I would use**

- Dataflow for streaming ingest.
- Spanner or a graph API layer for serving answers and reviewer actions.
- BigQuery VECTOR_SEARCH or a managed vector database instead of a local ChromaDB folder.
- Orchestration and monitoring, with scheduled runs, alerts that reach a named owner, and reviewer corrections that flow back into the evaluation set.
