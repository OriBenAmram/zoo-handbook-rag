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


if __name__ == "__main__":
    p = build()
    print(f"wrote {p} ({p.stat().st_size // 1024} KB)")
