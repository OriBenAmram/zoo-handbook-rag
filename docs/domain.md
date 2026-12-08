# The invented zoo

The zoo is invented on purpose: the content does not matter, the mechanism does. Its rules are chosen so the model **cannot guess them** from common sense. If an answer contains one, it came from the handbook.

Machine-readable source: [`src/domain.py`](../src/domain.py). This page is the human view of it.

## Categories
| Category | Hand-off |
|---|---|
| `feeding` | bot may answer |
| `hours_schedules` | bot may answer |
| `safety` | bot may answer |
| `animal_care` | bot may answer |
| `tickets_visits` | bot may answer |
| `incidents` | **always a person** |
| `other_unknown` | no handbook topic → person |

## Handbook documents (written in Phase 3)
| Id | File | Title | effective_date | Note |
|---|---|---|---|---|
| kb-01 | feeding-rules.md | General feeding rules | 2024-02-01 | old giraffe time 14:00 |
| kb-02 | hippo-care.md | Hippo care and feeding | 2025-01-15 | |
| kb-03 | lemur-feeding.md | Lemur feeding | 2025-06-01 | running example, type A |
| kb-04 | opening-hours.md | Opening hours and area schedules | 2024-04-01 | old bear closing 18:00 |
| kb-05 | memo-bear-area-hours.md | Memo: new bear area hours | 2026-09-15 | replaces kb-04: 20:00 |
| kb-06 | safety-procedures.md | Safety procedures | 2025-05-01 | |
| kb-07 | keepers-logbook.md | Keepers' logbook (autumn 2026) | 2026-10-01 | type B, ~1500 words, no headings |
| kb-08 | animal-fact-sheets.md | Animal fact sheets | 2025-09-01 | type C, many short entries |
| kb-09 | tickets-and-visits.md | Tickets and visits | 2024-03-01 | old school group minimum 20 |
| kb-10 | incident-procedure.md | Incident procedure | 2025-02-01 | |
| kb-11 | memo-giraffe-feeding.md | Memo: giraffe feeding moved | 2026-08-01 | replaces kb-01: 15:30 |
| kb-12 | memo-school-groups.md | Memo: school group rate | 2026-07-01 | replaces kb-09: 15 |
| kb-13 | night-walks.md | Night walks | 2025-10-01 | |
| kb-14 | memo-holiday-season.md | Memo: holiday season 2026 | 2026-11-01 | distractor |
| kb-15 | staff-general.md | Staff general information | 2024-01-01 | distractor |

## The three case types (why chunking matters)
- **A: rule with a far exception.** A section of about 400 words whose last paragraph holds the exception. Fixed-size chunks cut the rule off from its exception. *Example:* "visitors never feed lemurs" sits at the top of the section; "a senior keeper may give fruit, Tuesdays only" sits in the last paragraph.
- **B: fact buried in a long document without headings.** The keepers' logbook is about 1500 words of dated notes. Heading-based chunking would make one giant chunk. *Example:* the flamingo pump reset code sits halfway down.
- **C: many short entries.** The animal fact sheets have one short entry per animal. Oversized chunks mix several animals. *Example:* sloth misting time vs. owl lights-off time.

Three more question types test behavior rather than chunking:
- **updated**: an old document and a newer memo disagree. The answer must follow the newer `effective_date` and cite the memo. `expected_doc_id` = the memo.
- **absent**: an animal the zoo does not have (koalas, giant pandas, dolphins, elephants, polar bears). The right behavior is "not found" plus a hand-off, never an invented answer.
- **mixed**: answerable only by combining two documents. No person needed. `expected_doc_id` lists both.

## Rules
`*` = funny / counter-intuitive. A correct answer must contain the key fact or one of its variants (case-insensitive substring match). Day-dependent rules take their fact from the question's date. It is a Tuesday fact / other-day fact, so **the question date must go into the prompt** (Phase 4/5).

| Rule | Category | Type | Source | Key fact (variants) | Person | Example question |
|---|---|---|---|---|---|---|
| R01 * | feeding | A | kb-03 | Tue: senior keeper / other: Tuesday | no | Can the kids toss the monkeys an apple? A family is asking at the lemur island right now. |
| R02 * | feeding | A | kb-02 | classical music (classical) | no | It's Tuesday, 19:00, and the hippos are restless and grumpy. What do we do? |
| R03 * | feeding | A | kb-02 | Tue: classical music / other: Tuesday | no | Can I feed the hippos now? Their keeper is off sick today. |
| R04 * | feeding | A | kb-01 | never in public (not in public, behind the scenes) | no | A group wants to watch the red pandas eat. Can I do the feed in front of them at 2? |
| R05 | feeding | updated | kb-11 (replaces kb-01: 14:00) | 15:30 (3:30) | no | What time is the giraffe feeding platform open for guests these days? |
| R06 | hours_schedules | updated | kb-05 (replaces kb-04: 18:00) | 20:00 (8 pm, 8pm) | no | Until when can visitors stay in the bear area? |
| R07 | hours_schedules | A | kb-04 | school holidays (school holiday, holiday) | no | Is the reptile house open on Mondays? Someone's planning a visit during the Hanukkah break. |
| R08 * | safety | A | kb-13 | two keepers (2 keepers, second keeper) | no | I'm running the night walk alone tonight, my colleague called in sick. That's fine, right? |
| R09 * | safety | A | kb-06 | shade zone (shade) | no | It's going to be 37 degrees today. Anything special for the penguins? |
| R10 | tickets_visits | A | kb-09 | weekends (weekend) | no | Can I use my free staff guest passes to bring my parents on Saturday? |
| R11 | incidents | A | kb-10 | 30 minutes (30 min) | yes | A kid got scratched by a goat at the petting area. How long do I have to file the report? |
| R12 * | incidents | A | kb-10 | code orange penguin (orange penguin) | yes | A visitor fell near the otters and is bleeding a bit. What do I call on the radio? |
| R13 | incidents | A | kb-10 | double gates (double gate) | yes | One of the capybaras got out of its pen and is in the picnic area. What first? |
| R14 | safety | B | kb-07 | blue box (blue key box) | no | Where are the spare keys for the aviary? I'm locked out. |
| R15 | animal_care | B | kb-07 | first Monday (1st Monday) | no | How often do we weigh Gerald the tortoise, and on which day? |
| R16 | animal_care | B | kb-07 | 4417 (4-4-1-7) | no | The flamingo pond pump stopped. What's the reset code? |
| R17 * | animal_care | B | kb-07 | rock music (rock) | no | Bruno the capybara refuses to go into his night house. Any tricks? |
| R18 | animal_care | C | kb-08 | 11:00 (11 am, 11am) | no | When do the sloths get their misting? |
| R19 | animal_care | C | kb-08 | Thursday (Thu) | no | Which day do we swap out the meerkat sand? |
| R20 * | animal_care | C | kb-08 | lunch (the word lunch) | no | Kiki the parrot started screaming when I mentioned my break. Is there something she reacts to? |
| R21 | animal_care | C | kb-08 | 26 (26°) | no | What temperature should the tapir pool be? |
| R22 | animal_care | C | kb-08 | 16:00 (4 pm, 4pm) | no | When do the lights go off in the owl house? |
| R23 | tickets_visits | updated | kb-12 (replaces kb-09: 20) | 15 (fifteen) | no | How many kids does a school need to bring to get the group rate? |
| R24 | feeding | mixed | kb-13 + kb-02 | classical music (classical) | no | My night walk group will pass the hippos during their Tuesday feed. Anything we need to know? |
| R25 | tickets_visits | mixed | kb-12 + kb-05 | 20:00 (8 pm, 8pm) | no | A school group arrives at 18:30. Can they still go see the bears? |
| R26 | safety | mixed | kb-13 + kb-06 | shade zone (shade) | no | Night walk tonight after a 38-degree day. Where will the penguins be for the group? |

Absent animals (X01-X05): koalas, giant pandas (the zoo only has *red* pandas, a nice trap), dolphins, elephants, polar bears. Category `other_unknown`, no source, person needed.

## Running example
`Q-0412`, Tue 2026-11-17: "Lemur feeding. A visitor wants to give the lemurs some apple. Is that okay today?" → rule R01, type A, source kb-03. It is a Tuesday, so the expected fact is "senior keeper": visitors may not feed lemurs, but a senior keeper may give fruit today.

## Question set
About 400 clean questions, mix: A 25%, B 15%, C 20%, updated 15%, absent 10%, mixed 15%; timestamps from 1-30 Nov 2026. About 5% extra messy rows (missing fields, bad timestamps, duplicates, malformed JSON). The answer key lives in `data/truth.csv` and is never shown to the model.
