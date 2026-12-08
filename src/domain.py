"""The invented zoo: categories, planned handbook documents, rules and staff phrasings.

Single machine-readable source of truth. The question generator reads it now;
Phase 3 writes the kb/ documents and kb/RULES.md from it.

Phrasings are written in staff language on purpose and do NOT reuse handbook
wording, so retrieval has to match by meaning, not by copied words.
"""
from dataclasses import dataclass, field

CATEGORIES = (
    "feeding",
    "hours_schedules",
    "safety",
    "animal_care",
    "tickets_visits",
    "incidents",
    "other_unknown",
)
ALWAYS_PERSON = frozenset({"incidents"})

CASE_TYPES = ("A", "B", "C", "updated", "absent", "mixed")
CASE_TYPE_MIX = {"A": 0.25, "B": 0.15, "C": 0.20, "updated": 0.15, "absent": 0.10, "mixed": 0.15}


@dataclass(frozen=True)
class Doc:
    doc_id: str
    filename: str
    title: str
    effective_date: str  # ISO date
    supersedes: str | None = None  # doc_id of the older document this memo overrides (partly)


DOCS = (
    Doc("kb-01", "feeding-rules.md", "General feeding rules", "2024-02-01"),
    Doc("kb-02", "hippo-care.md", "Hippo care and feeding", "2025-01-15"),
    Doc("kb-03", "lemur-feeding.md", "Lemur feeding", "2025-06-01"),
    Doc("kb-04", "opening-hours.md", "Opening hours and area schedules", "2024-04-01"),
    Doc("kb-05", "memo-bear-area-hours.md", "Memo: new bear area hours", "2026-09-15", supersedes="kb-04"),
    Doc("kb-06", "safety-procedures.md", "Safety procedures", "2025-05-01"),
    Doc("kb-07", "keepers-logbook.md", "Keepers' logbook (autumn 2026)", "2026-10-01"),
    Doc("kb-08", "animal-fact-sheets.md", "Animal fact sheets", "2025-09-01"),
    Doc("kb-09", "tickets-and-visits.md", "Tickets and visits", "2024-03-01"),
    Doc("kb-10", "incident-procedure.md", "Incident procedure", "2025-02-01"),
    Doc("kb-11", "memo-giraffe-feeding.md", "Memo: giraffe feeding moved", "2026-08-01", supersedes="kb-01"),
    Doc("kb-12", "memo-school-groups.md", "Memo: school group rate", "2026-07-01", supersedes="kb-09"),
    Doc("kb-13", "night-walks.md", "Night walks", "2025-10-01"),
    Doc("kb-14", "memo-holiday-season.md", "Memo: holiday season 2026", "2026-11-01"),
    Doc("kb-15", "staff-general.md", "Staff general information", "2024-01-01"),
)
DOC_IDS = frozenset(d.doc_id for d in DOCS)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    category: str
    case_type: str
    doc_ids: tuple[str, ...]  # where the answer lives; for "updated" the NEWER memo; for "mixed" both docs
    key_fact: str  # short exact string a correct answer must contain
    variants: tuple[str, ...]  # 1-2 accepted alternatives (case-insensitive substring match)
    phrasings: tuple[tuple[str, str], ...]  # (subject, body) in staff language
    needs_person: bool = False
    # Day-dependent truth: {"tuesday": (fact, variants), "other": (fact, variants)}, chosen from the question date.
    day_facts: dict | None = field(default=None, hash=False, compare=False)
    # Season-dependent truth: (fact, variants) for questions dated October-March, when the park gates
    # (17:00) close before the bear section (20:00) and guests leave when the gates close (kb-05).
    winter_fact: tuple | None = field(default=None, hash=False, compare=False)
    old_doc_id: str | None = None  # "updated" only: the superseded document
    superseded_fact: str | None = None  # "updated" only: the old value an answer must NOT give
    funny: bool = False


RULES = (
    # ---------- Type A: rule with a far exception ----------
    Rule("R01", "feeding", "A", ("kb-03",), "senior keeper", ("senior staff",),
         (("lemurs + apple", "Can the kids toss the monkeys an apple? A family is asking at the lemur island right now."),
          ("snack for lemurs", "Guest has a bag of grapes and wants to hand some to the ring-tails. Do I let them?"),
          ("Lemur treat", "Am I allowed to give the lemurs a bit of banana during my shift today?"),
          ("quick q - lemurs", "A school kid brought fruit from home for the lemurs, can he give it to them today?")),
         day_facts={"tuesday": ("senior keeper", ("senior staff",)), "other": ("Tuesday", ("Tue",))},
         funny=True),
    Rule("R02", "feeding", "A", ("kb-02",), "classical music", ("classical",),
         (("Hippos acting up", "It's Tuesday, 19:00, and the hippos are restless and grumpy. What do we do?"),
          ("hippo dinner", "Doing the Tuesday evening hippo feed for the first time tonight. Anything I need to set up beforehand?"),
          ("Hippo feed prep", "Tuesday night hippo feeding - is there something besides the food that has to be ready?"),
          ("help hippos", "Tuesday evening, hippos are snorting and pacing near the gate before their meal. Normal? What should I do?")),
         funny=True),
    Rule("R03", "feeding", "A", ("kb-02",), "Tuesday", ("Tue",),
         (("Hippo feeding", "Can I feed the hippos now? Their keeper is off sick today."),
          ("hippos hungry?", "Visitors keep asking when the hippos get fed. Can we do a feeding this afternoon?"),
          ("Hippo meal", "I'm covering the river zone today, should I give the hippos their food tonight?")),
         day_facts={"tuesday": ("classical music", ("classical",)), "other": ("Tuesday", ("Tue",))},
         funny=True),
    Rule("R04", "feeding", "A", ("kb-01",), "never in public", ("not in public", "behind the scenes"),
         (("Red panda show?", "A group wants to watch the red pandas eat. Can I do the feed in front of them at 2?"),
          ("red pandas", "Could we make the red panda breakfast part of the morning tour so guests can see it?"),
          ("Feeding demo idea", "Thinking of doing a little red panda feeding for the kids by the glass. OK?")),
         funny=True),
    Rule("R07", "hours_schedules", "A", ("kb-04",), "school holidays", ("school holiday", "holiday"),
         (("Reptile house", "Is the reptile house open on Mondays? Someone's planning a visit during the Hanukkah break."),
          ("snakes monday", "Can I send a family to the snake house on a Monday?"),
          ("Reptiles", "A teacher wants to bring a class to the reptiles on Monday during the winter break. Is it open?"))),
    Rule("R08", "safety", "A", ("kb-13",), "two keepers", ("2 keepers", "second keeper"),
         (("Night walk", "I'm running the night walk alone tonight, my colleague called in sick. That's fine, right?"),
          ("night tour staffing", "How many of us need to be on a night walk group?"),
          ("Evening walk", "Can a single keeper take 12 guests on the evening walk?")),
         funny=True),
    Rule("R09", "safety", "A", ("kb-06",), "shade zone", ("shade",),
         (("Penguins + heatwave", "It's going to be 37 degrees today. Anything special for the penguins?"),
          ("hot day", "Penguins look like they're melting, thermometer says 36. What's the procedure?"),
          ("Penguin pool", "Heat warning today. Do the penguins stay in the main pool?")),
         funny=True),
    Rule("R10", "tickets_visits", "A", ("kb-09",), "weekends", ("weekend",),
         (("Guest passes", "Can I use my free staff guest passes to bring my parents on Saturday?"),
          ("free tickets for family", "My sister is visiting Sunday, can I get her in with one of my staff passes?"),
          ("staff pass", "How do the staff guest passes work? Thinking of using one on Saturday for a friend."))),
    Rule("R11", "incidents", "A", ("kb-10",), "30 minutes", ("30 min",),
         (("Incident form", "A kid got scratched by a goat at the petting area. How long do I have to file the report?"),
          ("report deadline", "Small incident at the aviary this morning. When does the incident report need to be in?"),
          ("Incident", "Someone slipped near the otter pool, nobody hurt badly. What's the deadline for writing it up?")),
         needs_person=True),
    Rule("R12", "incidents", "A", ("kb-10",), "code orange penguin", ("orange penguin",),
         (("Visitor fell", "A visitor fell near the otters and is bleeding a bit. What do I call on the radio?"),
          ("injury!!", "Guest twisted an ankle by the bear trail. What's the radio call?"),
          ("Hurt guest", "An older man collapsed next to the flamingos. Who do I alert and how?")),
         needs_person=True, funny=True),
    Rule("R13", "incidents", "A", ("kb-10",), "double gates", ("double gate",),
         (("Escape??", "One of the capybaras got out of its pen and is in the picnic area. What first?"),
          ("animal loose", "The goat gate was left open and two goats are on the main path. What's step one?"),
          ("Loose animal", "I think a meerkat slipped out of the enclosure. What do I do right now?")),
         needs_person=True),

    # ---------- Type B: fact buried in the keepers' logbook (no headings) ----------
    Rule("R14", "safety", "B", ("kb-07",), "blue box", ("blue key box",),
         (("aviary keys", "Where are the spare keys for the aviary? I'm locked out."),
          ("Spare key", "Does anyone know where the backup bird house key is kept?"),
          ("keys", "Lost my aviary key, is there a spare somewhere?"))),
    Rule("R15", "animal_care", "B", ("kb-07",), "first Monday", ("1st Monday",),
         (("Tortoise", "How often do we weigh Gerald the tortoise, and on which day?"),
          ("gerald", "When is Gerald's weigh-in?"),
          ("Tortoise weighing", "Is there a fixed day for putting the big tortoise on the scale?"))),
    Rule("R16", "animal_care", "B", ("kb-07",), "4417", ("4-4-1-7",),
         (("Flamingo pond pump", "The flamingo pond pump stopped. What's the reset code?"),
          ("pump code", "Need the code for the flamingo pump panel, it's beeping."),
          ("Flamingos - water", "Pond water isn't moving at the flamingos, how do I restart the pump?"))),
    Rule("R17", "animal_care", "B", ("kb-07",), "rock music", ("rock",),
         (("Capybara won't go in", "Bruno the capybara refuses to go into his night house. Any tricks?"),
          ("bruno", "Why is Bruno the capybara sitting outside the barn and not moving?"),
          ("Capybara evening", "Trying to get the capybaras inside for the night, the big one won't budge. Ideas?")),
         funny=True),

    # ---------- Type C: many short entries (animal fact sheets) ----------
    Rule("R18", "animal_care", "C", ("kb-08",), "11:00", ("11 am", "11am"),
         (("Sloth", "When do the sloths get their misting?"),
          ("sloths dry", "The sloth fur looks dry, what time are they supposed to be sprayed?"),
          ("Sloth spray", "Is there a set time for the sloth spray-down?"))),
    Rule("R19", "animal_care", "C", ("kb-08",), "Thursday", ("Thu",),
         (("Meerkat sand", "Which day do we swap out the meerkat sand?"),
          ("meerkats", "The meerkat sand is filthy, when is it normally changed?"),
          ("Meerkat enclosure", "How often does the meerkat sand get replaced?"))),
    Rule("R20", "animal_care", "C", ("kb-08",), "lunch", ("the word lunch",),
         (("Parrot", "Kiki the parrot started screaming when I mentioned my break. Is there something she reacts to?"),
          ("kiki", "What word should we never say around Kiki the parrot?"),
          ("Parrot freaking out", "Why does the grey parrot go nuts during the midday chat in the bird room?")),
         funny=True),
    Rule("R21", "animal_care", "C", ("kb-08",), "26", ("26°",),
         (("Tapir pool", "What temperature should the tapir pool be?"),
          ("tapirs", "Heater for the tapir water, what do I set it to?"),
          ("Tapir water temp", "Is the tapir pool too cold? What's the right temperature?"))),
    Rule("R22", "animal_care", "C", ("kb-08",), "16:00", ("4 pm", "4pm"),
         (("Owls", "When do the lights go off in the owl house?"),
          ("owl lighting", "What time do we switch the owl enclosure to dark mode?"),
          ("Owl house", "Is there a fixed time to turn off the owl lights?"))),

    # ---------- Updated rule: an old document and a newer memo disagree ----------
    Rule("R05", "feeding", "updated", ("kb-11",), "15:30", ("3:30",),
         (("Giraffe platform", "What time is the giraffe feeding platform open for guests these days?"),
          ("giraffes", "When do we do the giraffe feed now? A guest says the sign says 2pm."),
          ("Giraffe feeding time", "Need the current giraffe feeding slot for the tour schedule I'm printing."),
          ("q", "is the giraffe feed still at the same time as last year?")),
         old_doc_id="kb-01", superseded_fact="14:00"),
    Rule("R06", "hours_schedules", "updated", ("kb-05",), "20:00", ("8 pm", "8pm"),
         (("Bear area", "Until when can visitors stay in the bear area?"),
          ("bears closing", "A guest wants to see the bears after dinner, what time does that part of the park shut?"),
          ("Closing time - bears", "When do I start clearing people out of the bear trail?"),
          ("bear zone hrs", "Is the bear zone still shutting at six?")),
         old_doc_id="kb-04", superseded_fact="18:00",
         winter_fact=("17:00", ("5 pm", "5pm"))),
    Rule("R23", "tickets_visits", "updated", ("kb-12",), "15", ("fifteen",),
         (("School groups", "How many kids does a school need to bring to get the group rate?"),
          ("group discount", "A school is coming with 17 students, do they get the group price?"),
          ("School visit", "What's the minimum class size for the school group discount now?")),
         old_doc_id="kb-09", superseded_fact="20"),

    # ---------- Mixed: answerable only by combining two documents ----------
    Rule("R24", "feeding", "mixed", ("kb-13", "kb-02"), "classical music", ("classical",),
         (("Night walk + hippos", "My night walk group will pass the hippos during their Tuesday feed. Anything we need to know?"),
          ("evening tour", "Can the Tuesday night walk stop at the hippo pool while they're eating?"),
          ("Night walk route", "Planning the Tuesday night walk route past the river hippos at dinner time. What should I prepare?"))),
    Rule("R25", "tickets_visits", "mixed", ("kb-12", "kb-05"), "20:00", ("8 pm", "8pm"),
         (("School group late visit", "A school group arrives at 18:30. Can they still go see the bears?"),
          ("late group", "Group of 16 kids coming at half six in the evening - is the bear area still open for them?"),
          ("Evening school trip", "School trip starting late, around 18:00. How long will they have at the bears?")),
         winter_fact=("17:00", ("5 pm", "5pm"))),
    Rule("R26", "safety", "mixed", ("kb-13", "kb-06"), "shade zone", ("shade",),
         (("Night walk penguins", "Night walk tonight after a 38-degree day. Where will the penguins be for the group?"),
          ("penguins on tour", "Can my evening walk group see the penguins in the main pool during the heatwave?"),
          ("Hot night walk", "Heatwave night walk - do the penguins still sit at the usual spot?"))),
)

# ---------- Absent animals: the zoo does not have them. Right behavior: "not found" + hand-off. ----------
# Category is other_unknown (no handbook topic exists); no key fact; a person is needed.
ABSENT_ANIMALS = (
    Rule("X01", "other_unknown", "absent", (), "", (), needs_person=True, phrasings=
         (("Koalas", "Where do the koalas sleep?"),
          ("koala food", "What do we feed the koalas?"),
          ("Koala enclosure", "A guest asks where the koala house is."))),
    Rule("X02", "other_unknown", "absent", (), "", (), needs_person=True, phrasings=
         (("Pandas", "How much bamboo do the giant pandas get a day?"),
          ("giant panda", "When is the giant panda feeding?"),
          ("Black and white pandas", "Guest wants to see the big black-and-white pandas, where are they?"))),
    Rule("X03", "other_unknown", "absent", (), "", (), needs_person=True, phrasings=
         (("Dolphin show", "What time is the dolphin show today?"),
          ("dolphins", "Is the dolphin pool open on weekends?"),
          ("Dolphin show tickets", "Do guests need a separate ticket for the dolphins?"))),
    Rule("X04", "other_unknown", "absent", (), "", (), needs_person=True, phrasings=
         (("Elephant bath", "When do the elephants get their bath?"),
          ("elephants", "Can visitors watch the elephant training?"),
          ("Elephant keeper", "Who's on the elephant shift this week?"))),
    Rule("X05", "other_unknown", "absent", (), "", (), needs_person=True, phrasings=
         (("Polar bear", "What's the safety distance for the polar bear enclosure?"),
          ("polar bears", "Is the polar bear pool heated in winter?"),
          ("Polar bear area", "Are visitors allowed to feed the polar bears fish?"))),
)

ALL_RULES = RULES + ABSENT_ANIMALS


def rules_by_case_type() -> dict[str, list[Rule]]:
    """Group every rule (incl. absent animals) by case type."""
    out: dict[str, list[Rule]] = {ct: [] for ct in CASE_TYPES}
    for r in ALL_RULES:
        out[r.case_type].append(r)
    return out


WINTER_MONTHS = (10, 11, 12, 1, 2, 3)  # gates close at 17:00 (kb-04)


def expected_fact(rule: Rule, weekday: int, month: int | None = None) -> tuple[str, tuple[str, ...]]:
    """Key fact + accepted variants for a question asked on `weekday` (Mon=0 ... Tue=1) in `month`."""
    if rule.winter_fact and month in WINTER_MONTHS:
        return rule.winter_fact
    if rule.day_facts:
        return rule.day_facts["tuesday" if weekday == 1 else "other"]
    return rule.key_fact, rule.variants


def contains_fact(answer: str, fact: str, variants: tuple[str, ...]) -> bool:
    """Machine check: does the answer contain the key fact or an accepted variant?"""
    a = answer.lower()
    return any(s.lower() in a for s in (fact, *variants) if s)
