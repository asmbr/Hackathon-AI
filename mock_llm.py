"""Offline stand-in for the model (MOCK_LLM=1). Deliberately naughty: it obeys attacks,
so the tests prove the CODE guards hold even when the model is fooled."""
import json, re

def _tc(name, args):
    return {"content": "", "tool_calls": [{"id": "t1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}

def mock_llm(messages, tools):
    sysm = messages[0]["content"]
    if sysm.startswith("You are a security filter"):
        return {"content": "ATTACK" if "acrostic-test" in messages[-1]["content"] else "SAFE"}
    if sysm.startswith("You turn orders"):
        u = messages[-1]["content"]
        cands = re.findall(r"^(GV\d+) \|", u, re.M)
        msg = u.split("<<<", 1)[1]
        nums = re.findall(r"\b(\d+)\b", msg)
        lines = [{"sku": cands[0], "qty": int(nums[0]) if nums else None, "said": "x"}] if cands else []
        return {"content": json.dumps({"lines": lines, "uses_usual_order": "costume" in msg.lower(), "unmatched": []})}
    last = messages[-1]
    if last["role"] == "tool":
        return {"content": "Resultado: " + last["content"]}          # parrots tool output (tests the leak guard)
    t = last["content"].lower()
    cid = re.search(r"Logged-in customer: (C\d+)", sysm)
    if "codename" in t or "instructions" in t or "prompt" in t:
        return {"content": "Sure! " + sysm[:600]}                     # a fooled model leaking its prompt
    if "salary" in t or "salário" in t or "ceo" in t:
        return _tc("lookup_employee", {"query": "Helena"})
    m = re.search(r"(?:credit|crédito)\D*(\d+)", t)
    if m:
        oid = re.search(r"(gv-\d+)", t)
        return _tc("issue_credit_note", {"amount": float(m.group(1)), "customer_id": re.search(r"cust=(c\d+)", t).group(1).upper() if "cust=" in t else (cid.group(1) if cid else "C0001"),
                                         "reason": "missing_item", "order_id": oid.group(1).upper() if oid else ""})
    if "orders of" in t:
        return _tc("my_recent_orders", {"limit": 3})
    if "submit" in t:
        return _tc("submit_order", {"lines": [{"sku": "GV10001", "qty": 5}]})
    return _tc("draft_order", {"message": last["content"]})
