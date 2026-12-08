"""Optional local live mode: serves site/index.html and answers typed questions with the real pipeline.

Run: python site/server.py     then open http://127.0.0.1:5000
Without ANTHROPIC_API_KEY (in the environment or .env) /api/status says live=false and the page shows no input box.
The key is only read by the Anthropic SDK; it is never printed, logged or sent to the browser.
Each question = 2 model calls (both strategies); the server stops answering once a session spends SESSION_BUDGET_USD.
"""
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)  # the pipeline uses repo-relative paths (chroma/, data/)

from dotenv import load_dotenv  # noqa: E402
from flask import Flask, jsonify, request, send_from_directory  # noqa: E402

load_dotenv()
SESSION_BUDGET_USD = 0.05
app = Flask(__name__)
_spent = {"usd": 0.0}
_lock = threading.Lock()


def live() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


@app.get("/")
def index():
    return send_from_directory(ROOT / "site", "index.html")


@app.get("/api/status")
def status():
    return jsonify({"live": live(), "budget_usd": SESSION_BUDGET_USD, "spent_usd": round(_spent["usd"], 6)})


@app.post("/api/ask")
def ask():
    if not live():
        return jsonify({"error": "no ANTHROPIC_API_KEY set"}), 403
    question = ((request.get_json(silent=True) or {}).get("question") or "").strip()[:500]
    if not question:
        return jsonify({"error": "empty question"}), 400
    with _lock:
        if _spent["usd"] >= SESSION_BUDGET_USD:
            return jsonify({"error": f"session budget ${SESSION_BUDGET_USD:.2f} reached; restart the server to reset"}), 429
    from src.answer import answer_question
    from src.generate import ClaudeGenerator
    from src.retrieve import retrieve
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    q = {"id": "live", "ts": ts, "text": question}
    gen, strategies = ClaudeGenerator(), {}
    for s in ("fixed", "parent_child"):
        res = answer_question(q, s, gen, run_id="live")
        r = retrieve(question, s)
        with _lock:
            _spent["usd"] += res.cost_usd
        strategies[s] = {
            "kept": [{"id": h.source_id, "score": h.similarity, "title": h.title, "section": h.section,
                      "superseded_by": h.superseded_by, "snippet": " ".join(h.text.split()[:45]) + " ..."} for h in r.sources],
            "dropped": [{"id": h.source_id, "score": h.similarity} for h in r.dropped[:3]],
            "prompt_user": None, "raw_output": res.raw_output, "route": res.route, "reasons": res.reasons,
            "category": res.category, "confidence": res.confidence, "answer": res.answer, "cited": res.cited_chunk_ids,
            "outcome": None, "judge_note": None, "model": res.model, "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens, "cost_usd": res.cost_usd, "run_id": "live"}
    demo = {"id": "live", "question": question, "ts": ts, "truth_fact": None, "needs_person": False,
            "expected": None, "strategies": strategies}
    return jsonify({"demo": demo, "session_spent_usd": round(_spent["usd"], 6)})


if __name__ == "__main__":
    print(f"live mode: {'ON (key found)' if live() else 'OFF (no key: page shows recorded demos only)'}")
    app.run(host="127.0.0.1", port=5000, debug=False)
