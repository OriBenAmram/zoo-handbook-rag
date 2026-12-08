# Prompt notes: what worked and what did not

Prompts live in `src/prompt.py` (answer) and `src/judge.py` (judge). Evidence below is from [results.md](results.md).

## Worked
- **"If the sources do not mention the animal or topic asked about, answer not found, even if you know the answer from general knowledge."** 0/80 absent-animal rows were answered, although about 90% of them passed the 0.40 similarity cutoff. The cutoff cannot separate "koalas" from real questions (similar scores); this sentence can.
- **Structured outputs (JSON schema in `output_config.format`).** 0 invalid JSON in 757 calls, so the `invalid_json` check never fired. It stays as defence in depth.
- **Question date with weekday in the prompt** ("Question asked: Tuesday 2026-11-17 09:12"). Day-dependent rules (lemurs, hippos on Tuesdays) were answered for the right day.
- **Source header with effective date + "NOTE: superseded by …".** Updated-rule answers almost never present the old value as current (5 of 117 answered rows, judge).
- **Grounding check prompt (no retrieval).** With a plain assistant prompt, the model mostly says "I don't have that information" rather than inventing zoo rules (1/26 contained the zoo fact, and that one was a loose word match).

## Did not work, or needs care
- **"Superseded" marks a whole document, but documents are superseded only partly.** The bear memo replaces only the bear closing time in `opening-hours.md`; the gate hours (17:00 in winter) still apply. Labelling all of `kb-04` as superseded invites the model to ignore it. Combined with section-sized parents, this produced 40 confident wrong bear answers. Fix idea: supersede per fact or section, not per document.
- **Self-reported confidence is coarse and poorly calibrated.** Values cluster at 0.5 / 0.6 / 0.8 / 0.85 / 0.9; wrong bear answers came with 0.80–0.90. Raising the threshold mostly removes correct answers. No threshold met both the 60% automation and 95% accuracy targets.
- **Category drift on practical questions.** A broken flamingo pump was labelled `incidents`, which forces a hand-off even when the answer was right.
- **Judge prompt: "expected key fact" is too literal for "how long / can they" questions.** For the winter bear questions the judge wanted "17:00" as the answer to "how long will they have", and marked "the gates close at 17:00, so they cannot enter" as wrong. Sensitivity in results.md shows the effect (fixed-size accuracy 85.6% judge vs 92.2% key-fact match).
- **My own answer key.** The first key said 20:00 for the bear questions and ignored the memo's winter clause. The judge disagreements exposed it. Lesson: when the model and the key disagree, read the source before blaming the model.
