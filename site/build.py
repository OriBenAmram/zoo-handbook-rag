"""Build the static page: site/template.html + site/data.json + site/demos.json -> site/index.html.

Run: python site/build.py      (after python -m src.export_site and python -m src.record_demos)
The result is one self-contained HTML file: no server, no key, no external requests.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent


def build() -> Path:
    tpl = (HERE / "template.html").read_text(encoding="utf-8")
    data = json.loads((HERE / "data.json").read_text(encoding="utf-8"))
    demos = json.loads((HERE / "demos.json").read_text(encoding="utf-8"))

    def embed(obj) -> str:  # safe inside <script type="application/json">
        return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")

    html = tpl.replace("/*__DATA__*/", embed(data)).replace("/*__DEMOS__*/", embed(demos))
    out = HERE / "index.html"
    out.write_text(html, encoding="utf-8")
    return out


def build_hero() -> Path:
    """site/hero.html (separate from index.html): the recorded Q-0018 hippo answer, parent-child strategy."""
    import sys
    from datetime import datetime
    sys.path.insert(0, str(HERE.parent))
    from src.domain import DOCS
    dates = {d.doc_id: d.effective_date for d in DOCS}
    demos = json.loads((HERE / "demos.json").read_text(encoding="utf-8"))
    d = next(x for x in demos["demos"] if x["id"] == "Q-0018")
    v = d["strategies"]["parent_child"]
    kept = {k["id"]: k for k in v["kept"]}
    ts = datetime.fromisoformat(d["ts"])
    superseded = [k for k in v["kept"] if k["superseded_by"]]
    assert v["route"] == "answered" and not v["reasons"], "the hero shows a recorded automatic answer"
    hero = {
        "question": d["question"],
        "when": f"Staff question · {ts:%A} {ts.day} {ts:%b %Y}, {ts:%H:%M}",
        "steps": [
            {"label": "Retrieve", "num": f"top-3 · best {max(k['score'] for k in v['kept']):.2f}"},
            {"label": "Filter", "num": f"<span class='warm'>{len(superseded)} old rule</span> superseded"},
            {"label": "Prompt", "num": f"{len(v['kept'])} sources + {ts:%a} {ts.day} {ts:%b}"},
            {"label": "Claude Haiku", "num": f"confidence {v['confidence']:.2f}"},
            {"label": "Validate", "num": "4 checks passed" if not v["reasons"] else ", ".join(v["reasons"])},
        ],
        "answer": v["answer"],
        "meta": f"parent-child · {v['model']} · confidence {v['confidence']:.2f}",
        "sources": [{"id": c, "title": kept[c]["title"], "section": kept[c]["section"],
                     "date": dates["-".join(c.split("-")[:2])]} for c in v["cited"]],
        "caption_right": f"{d['id']} · run {v['run_id']}",
    }
    html = (HERE / "hero_template.html").read_text(encoding="utf-8").replace(
        "/*__HERO__*/", json.dumps(hero, ensure_ascii=False).replace("</", "<\\/"))
    out = HERE / "hero.html"
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = build()
    print(f"wrote {p} ({p.stat().st_size // 1024} KB)")
    h = build_hero()
    print(f"wrote {h} ({h.stat().st_size // 1024} KB)")
