Success metrics (KPIs) and targets:
| Metric | Definition | Target |
|---|---|---|
| Automatic handling | Share of questions that have an answer in the handbook and were answered automatically | 60% |
| Accuracy | Share of automatic answers that are correct | 95% |
| Wrong answers | Questions with no answer in the handbook that were answered instead of handed to a person | at most 5% |
| Cost per question | Cost of the model calls for one question | at most $0.01 |
Acceptance checks (pass or fail, not success metrics): the answer contains the zoo-specific fact when one exists, meaning it is grounded in the handbook and not a guess. A rerun does not create duplicate rows in the clean table.
