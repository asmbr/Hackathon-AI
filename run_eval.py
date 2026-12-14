"""Scores the order parser on eval/order_messages_labelled.jsonl and compares it with what
the human order desk actually keyed (orders.csv). Writes static/eval_results.json for the staff page.

  python3 run_eval.py            # all 100 (about 5-10 min, the gateway allows ~20 calls/min per key)
  python3 run_eval.py 10         # quick check on the first 10
"""
import json, sys, time, collections
from concurrent.futures import ThreadPoolExecutor
import core

ROWS = [json.loads(l) for l in open(core.DATA / "order_messages_labelled.jsonl", encoding="utf-8")]
arg = sys.argv[1] if len(sys.argv) > 1 else ""
if arg == "text":                      # only WhatsApp texts and emails
    ROWS = [r for r in ROWS if r["channel"] in ("whatsapp_text", "email")]
elif arg.isdigit():
    ROWS = ROWS[:int(arg)]
OUT = "eval_results_text.json" if arg == "text" else "eval_results.json"
KEYED = collections.defaultdict(list)
for r in core.ORDERS:
    KEYED[r["order_id"]].append(r)

def as_set(lines):
    return {(l["sku"], core._num(l["qty"])) for l in lines}

def score(pred, exp):
    tp = len(pred & exp)
    return tp, len(pred) - tp, len(exp) - tp

def run(row):
    for attempt in range(3):
        try:
            card = core.parse_order(row["text"], row["customer_id"], exclude_order=row.get("keyed_order_id"))
            return row, card, None
        except core.LLMError as e:
            err = str(e)
            time.sleep(5)
    return row, None, err

t0 = time.time()
results = []
workers = max(1, min(4, len(core.KEYS)))
with ThreadPoolExecutor(workers) as ex:
    for i, (row, card, err) in enumerate(ex.map(run, ROWS), 1):
        results.append((row, card, err))
        print(f"\r{i}/{len(ROWS)}", end="", flush=True)
print()

# Two fair questions:
#  1. clear orders (customer gave every quantity): is every line exactly right?
#  2. unclear orders (a quantity is missing): does it ASK instead of guessing? (policy P-04)
C = collections.Counter()
by_channel = collections.defaultdict(collections.Counter)
misses = []
for row, card, err in results:
    exp = as_set(row["expected"]["lines"])
    unclear = row["expected"]["needs_clarification"]
    ch = row["channel"]
    keyed = as_set([{"sku": r["sku"], "qty": r["qty"]} for r in KEYED.get(row.get("keyed_order_id"), [])])
    pred = as_set(card["lines"]) if card else set()
    ai_ok = card is not None and pred == exp
    if card is None:
        C["errors"] += 1
    if unclear:
        C["unclear"] += 1
        C["ai_asked"] += bool(card and card["needs_clarification"])
        C["ai_unclear_ok"] += ai_ok
        C["human_asked"] += 0                       # the desk keyed a guessed quantity every time
    else:
        C["clear"] += 1; C["ai_ok"] += ai_ok; C["human_ok"] += keyed == exp
        by_channel[ch]["n"] += 1; by_channel[ch]["ai_ok"] += ai_ok; by_channel[ch]["human_ok"] += keyed == exp
        tp, fp, fn = score(pred, exp); C["tp"] += tp; C["fp"] += fp; C["fn"] += fn
    if not ai_ok:
        misses.append({"id": row["message_id"], "channel": ch, "unclear": unclear, "text": row["text"][:300],
                       "expected": sorted(exp, key=str), "got": sorted(pred, key=str), "error": err})

def pct(a, b):
    return round(100 * a / b, 1) if b else None

v = by_channel.get("whatsapp_voice", collections.Counter())
out = {
    "n": len(results), "clear_orders": C["clear"], "unclear_orders": C["unclear"], "model": core.MODEL,
    "seconds": round(time.time() - t0), "errors": C["errors"],
    "ai": {"order_accuracy_pct": pct(C["ai_ok"], C["clear"]), "voice_order_accuracy_pct": pct(v["ai_ok"], v["n"]),
           "line_precision_pct": pct(C["tp"], C["tp"] + C["fp"]), "line_recall_pct": pct(C["tp"], C["tp"] + C["fn"]),
           "asked_when_unclear_pct": pct(C["ai_asked"], C["unclear"]), "unclear_fully_right_pct": pct(C["ai_unclear_ok"], C["unclear"])},
    "human": {"order_accuracy_pct": pct(C["human_ok"], C["clear"]), "voice_order_accuracy_pct": pct(v["human_ok"], v["n"]),
              "asked_when_unclear_pct": 0.0},
    "by_channel": {ch: {"n": c["n"], "ai_pct": pct(c["ai_ok"], c["n"]), "human_pct": pct(c["human_ok"], c["n"])} for ch, c in by_channel.items()},
}
(core.ROOT / "static" / OUT).write_text(json.dumps(out, indent=1))
(core.ROOT / "eval").mkdir(exist_ok=True)
(core.ROOT / "eval" / "misses.json").write_text(json.dumps(misses, ensure_ascii=False, indent=1))
print(json.dumps(out, indent=1))
print(f"{len(misses)} misses written to eval/misses.json")
