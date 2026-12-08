# Showcase: the questions worth telling

Real recorded outputs from the Phase 5 run (`claude-haiku-5-5`, threshold 0.70) and the Phase 6 evaluation. All numbers are in [results.md](results.md). The two strategies differ in more than one variable (chunk size *and* what the model reads), so "parent-child won" means this pipeline won, not that one knob did.

## Five clean wins

**1. Q-0219: "Where do the koalas sleep?"** (absent animal)
- *Expected:* "not found" and a hand-off. The zoo has no koalas.
- *Both strategies:* "Not found in the handbook." → `human_review`.
- *Why it matters:* retrieval did **not** stop this one. The owls and red-panda chunks scored 0.44–0.48, above the 0.40 cutoff. The prompt rule "if the sources do not mention the animal, answer not found, even if you know the answer" did the work. Across the whole run, 0 of 80 absent-animal rows were answered.

**2. Q-0018: "Visitors keep asking when the hippos get fed. Can we do a feeding this afternoon?"** (type A, asked on a Monday)
- *Parent-child:* "The keeper-led hippo feed is on Tuesday evenings only, with classical music playing through the river speakers for the whole meal, so no hippo feed is scheduled this Monday afternoon." Correct, answered.
- *Fixed-size:* found the hippo document but only the "Our hippos" chunk, then said the schedule was "cut off" → handed off.
- *Why:* a type-A rule whose exception sits at the end of the section. The whole parent section carries the rule *and* the Tuesday/classical-music detail; a 150-word chunk did not.

**3. Q-0031: "Is the tapir pool too cold? What's the right temperature?"** (type C, fact sheets)
- *Parent-child:* "held at 26 °C by its heater all year round" (confidence 0.80, answered).
- *Fixed-size:* "Not found in the handbook." The 150-word chunk mixed several animals and the tapir entry did not make the top 3.
- *Why:* short entries suit small search units. On type C, parent-child was correct 75/82 vs 52/82.

**4. Q-0002: "Is the giraffe feed still at the same time as last year?"** (updated rule)
- *Both:* "No. Since 1 August 2026 the guest giraffe feeding moved to 15:30; the older 14:00 time is no longer correct."
- Both cited the new memo **and** the old document. That's fine here: the old value is named as outdated, not used. The judge flagged "old value as current" in only 5 of 117 answered updated rows.

**5. Q-0004: "Why does Kiki scream at noon?"** (grounding test)
- *With RAG:* Kiki the grey parrot screams for up to an hour when she hears the word **"lunch"**, which is why keepers call the midday break "the pause".
- *Without retrieval:* "Grey parrots often get loud or agitated during busy midday periods…" Generic and plausible, and it misses the zoo rule.
- *Doc removed:* handed off. Across 26 rules the zoo fact appears in 21/26 answers with RAG, 1/26 without retrieval, 0/26 with the documents removed.

## Five failures

**1. Q-0017: "School trip starting around 18:00. How long will they have at the bears?"** (mixed; the biggest single failure)
- *Truth:* the bear section closes at 20:00, **but** the memo says guests leave when the main gates close, and gates close at 17:00 from October to March. In November the answer is: no time at all.
- *Parent-child:* "can stay at the bears until 20:00, about two hours" (confidence 0.80). Wrong, and confident. The 17:00 gate time lives in a *different section* (General opening hours, `kb-04-p1`) from the one retrieved (Area closing times, `kb-04-p2`). Whole-section parents cannot bridge two sections.
- *Fixed-size:* "gates close at 17:00, so a group arriving around 18:00 cannot enter". Its chunk `kb-04-f1` ignores headings and happened to span both.
- *Twist:* my answer key said 20:00 at first. The first judge run exposed it: **the model was right and the key was wrong.** All 40 parent-child bear answers are wrong (40 of its 44 wrong answers at 0.70).
- *One fix attempt (v2, post-hoc):* also returning the neighbouring sections put the gate hours in front of the model 40/40 times (top-5 managed 5/40). Wrong bear answers fell from 40 to 25, but the model still leads with "20:00" and mentions the winter clause without applying it to a November date. Retrieval gap closed, reasoning gap open; v1 stays the result.

**2. Q-0037: "Pond water isn't moving at the flamingos, how do I restart the pump?"** (type B, logbook)
- *Fixed-size:* found the code: "hold the red button for five seconds, enter 4417". Then it labelled the question `incidents`, so it went to a person anyway.
- *Parent-child:* "Not found in the handbook." On the long logbook without headings, fixed-size was correct 49/60 vs 36/60.

**3. Q-0109: "Can the Tuesday night walk stop at the hippo pool while they're eating?"** (mixed, two documents)
- Both strategies retrieved **both** needed documents (night walks + hippo care), and both answered "the sources do not say". The classical-music rule was never connected to the walk.
- Found is not correct: on mixed questions the right documents were retrieved 59–60/60 times, yet correct answers were 28–29/60.

**4. Q-0014: "Tuesday evening, hippos are snorting and pacing near the gate before their meal. What should I do?"**
- *Fixed-size:* "Not found in the handbook." (confidence 0.15), even though the hippo document was retrieved.
- *Parent-child:* gave the classical-music rule correctly, but with confidence 0.50, so it was handed off.
- *Bonus:* the question says "Tuesday" but was sent on a Sunday. The prompt carries both.

**5. Q-0010: "Can a class visit the reptiles on Monday during the winter break?"** (type A, school-holiday exception)
- Both strategies hedged ("only if the winter break is an official school holiday") with confidence 0.5–0.6 → handed off. The exception was found, but the model would not commit. This is the "handed off unnecessarily" bucket: 93 rows for parent-child, 156 for fixed-size.
