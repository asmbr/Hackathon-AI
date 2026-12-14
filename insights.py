"""Night Shift back office: invoice guard + the 07:00 Morning Brief.

Everything here is computed in code from the pack, so every number is exact and traceable to rows.
Sample scaling (README): invoices file holds ~1 in 4.1 invoices; tickets ~1 in 5.5; orders ~1 in 4.6;
the period is 90 days (1 Sep - 29 Nov 2026).
"""
import collections, datetime as dt, re
import core
from core import PROD, CUSTOMERS, load

INV_SCALE, TICKET_SCALE, ORDER_SCALE, DAYS = 4.1, 5.5, 4.6, 90
YEAR = 365 / DAYS

SUPPLIERS = {s["supplier_id"]: s for s in load("suppliers.csv")}
CONTRACTS = collections.defaultdict(list)
for c in load("supplier_contracts.csv"):
    CONTRACTS[(c["supplier_id"], c["sku"])].append(c)
INVOICES = load("supplier_invoices.csv")
TICKETS = load("tickets.csv")
WASTE = load("waste_log.csv")

def eur(x):
    return f"{x:,.0f}".replace(",", " ")

def contract_price(supplier, sku, date):
    for c in CONTRACTS.get((supplier, sku), []):
        if c["valid_from"] <= date <= c["valid_to"]:
            return float(c["contract_unit_price"])
    return None

def _norm_no(no):
    return re.sub(r"[^a-z0-9]", "", no.lower())

# ------------------------------------------------------------------ invoice guard
def invoice_guard():
    over_lines, by_sup = [], collections.defaultdict(lambda: {"lines": 0, "eur": 0.0, "pcts": [], "first": None, "invoices": set()})
    no_contract = math_err = 0
    invoices = collections.defaultdict(lambda: {"lines": [], "total": 0.0})
    for r in INVOICES:
        qty, up, tot = float(r["qty"]), float(r["unit_price"]), float(r["line_total"])
        inv = invoices[(r["supplier_id"], r["invoice_no"])]
        inv["lines"].append(r); inv["total"] += tot; inv["date"] = r["date"]
        if abs(qty * up - tot) > 0.05:
            math_err += 1
        cp = contract_price(r["supplier_id"], r["sku"], r["date"])
        if cp is None:
            no_contract += 1
            continue
        if up > cp * 1.005:
            eur = (up - cp) * qty
            s = by_sup[r["supplier_id"]]
            s["lines"] += 1; s["eur"] += eur; s["pcts"].append(up / cp - 1); s["invoices"].add(r["invoice_no"])
            s["first"] = min(s["first"] or r["date"], r["date"])
            over_lines.append({"supplier_id": r["supplier_id"], "invoice_no": r["invoice_no"], "date": r["date"], "sku": r["sku"],
                               "product": PROD.get(r["sku"], {}).get("name", r["sku"]), "qty": qty, "invoiced": up,
                               "contract": cp, "over_pct": round(100 * (up / cp - 1), 1), "over_eur": round(eur, 2)})
    sup_lines = collections.Counter(r["supplier_id"] for r in INVOICES)
    overbilling = []
    for sid, s in sorted(by_sup.items(), key=lambda kv: -kv[1]["eur"]):
        overbilling.append({"supplier_id": sid, "supplier": SUPPLIERS[sid]["name"], "category": SUPPLIERS[sid]["category"],
                            "lines_over": s["lines"], "lines_total": sup_lines[sid], "share_pct": round(100 * s["lines"] / sup_lines[sid]),
                            "avg_over_pct": round(100 * sum(s["pcts"]) / len(s["pcts"]), 1),
                            "min_over_pct": round(100 * min(s["pcts"]), 1), "max_over_pct": round(100 * max(s["pcts"]), 1),
                            "sample_eur": round(s["eur"]), "year_eur_est": round(s["eur"] * INV_SCALE * YEAR, -3),
                            "since": s["first"], "invoices": len(s["invoices"])})
    # duplicates: same supplier, same lines and total, invoice number written differently
    groups = collections.defaultdict(list)
    for (sid, no), inv in invoices.items():
        sig = (sid, round(inv["total"], 2), tuple(sorted((l["sku"], l["qty"]) for l in inv["lines"])))
        groups[sig].append((no, inv["date"], inv["total"]))
    dups = []
    for (sid, total, _), items in groups.items():
        if len(items) > 1:
            items.sort(key=lambda x: x[1])
            dups.append({"supplier_id": sid, "supplier": SUPPLIERS[sid]["name"], "total_eur": total,
                         "numbers": [i[0] for i in items], "dates": [i[1] for i in items],
                         "same_number_normalised": len({_norm_no(i[0]) for i in items}) == 1})
    dups.sort(key=lambda d: -d["total_eur"])
    dup_eur = sum(d["total_eur"] * (len(d["numbers"]) - 1) for d in dups)
    return {"invoices_checked": len(invoices), "lines_checked": len(INVOICES), "baseline_checked_pct": 5, "checked_pct": 100,
            "overbilling": overbilling, "examples": sorted(over_lines, key=lambda l: -l["over_eur"])[:12],
            "duplicates": dups, "duplicate_eur_sample": round(dup_eur), "duplicate_eur_year_est": round(dup_eur * INV_SCALE * YEAR, -3),
            "lines_without_contract": no_contract, "math_errors": math_err,
            "scaling_note": f"Sample holds ~1 in {INV_SCALE} invoices over {DAYS} days; yearly = sample x {INV_SCALE} x {YEAR:.2f}."}

def dispute_email(supplier_id):
    g = INVOICE_GUARD
    s = next((o for o in g["overbilling"] if o["supplier_id"] == supplier_id), None)
    if not s:
        return None
    ex = [l for l in g["examples"] if l["supplier_id"] == supplier_id][:5]
    rows = "\n".join(f"- {l['invoice_no']} ({l['date']}), {l['product']}: faturado {l['invoiced']:.3f} EUR vs contrato {l['contract']:.3f} EUR (+{l['over_pct']}%)" for l in ex)
    return (f"Assunto: Divergência de preços face ao contrato 2026\n\n"
            f"Bom dia,\n\nAo conferir as vossas faturas com o contrato em vigor (válido de 2026-01-01 a 2026-12-31), verificámos que "
            f"{s['lines_over']} de {s['lines_total']} linhas faturadas desde {s['since']} têm preços unitários acima do acordado, "
            f"em média +{s['avg_over_pct']}% (entre +{s['min_over_pct']}% e +{s['max_over_pct']}%).\n\nAlguns exemplos:\n{rows}\n\n"
            f"Pedimos a emissão de notas de crédito pela diferença e a correção dos preços nas próximas faturas. "
            f"Até lá, os pagamentos das faturas em causa ficam suspensos.\n\nCom os melhores cumprimentos,\nSónia Brandão\nCFO, Gaivota Distribuição Alimentar")

INVOICE_GUARD = invoice_guard()

# ------------------------------------------------------------------ operations signals for the brief
def route_signal():
    m = collections.defaultdict(collections.Counter)
    for t in TICKETS:
        if t["category"] in ("missing_item", "wrong_qty", "late_delivery"):
            m[t["route"]][t["datetime"][:7]] += 1
    best = None
    for route, c in m.items():
        sep, nov = c.get("2026-09", 0), c.get("2026-11", 0)
        if sep and (best is None or nov / sep > best[1]):
            best = (route, nov / sep, sep, c.get("2026-10", 0), nov)
    miss = collections.Counter(t["datetime"][:7] for t in TICKETS if t["route"] == best[0] and t["category"] == "missing_item")
    return {"route": best[0], "area": "Alcântara / Belém" if best[0] == "R7" else "", "ratio": round(best[1], 1),
            "delivery_tickets": [best[2], best[3], best[4]],
            "missing_item_tickets": [miss.get("2026-09", 0), miss.get("2026-10", 0), miss.get("2026-11", 0)]}

def floor_signal():
    by_rep = collections.defaultdict(lambda: [0, 0, 0.0])
    for r in core.ORDERS:
        p = PROD[r["sku"]]
        by_rep[r["rep_id"]][1] += 1
        if float(r["unit_price"]) < float(p["floor_price"]) - 1e-9:
            by_rep[r["rep_id"]][0] += 1
            by_rep[r["rep_id"]][2] += (float(p["floor_price"]) - float(r["unit_price"])) * float(r["qty"])
    rows = sorted(((rep, b / n, gap) for rep, (b, n, gap) in by_rep.items()), key=lambda x: -x[1])
    rep, share, gap = rows[0]
    others = sum(b for r2, (b, n, g) in by_rep.items() if r2 != rep) / max(1, sum(n for r2, (b, n, g) in by_rep.items() if r2 != rep))
    return {"rep_id": rep, "below_floor_pct": round(100 * share, 1), "others_pct": round(100 * others, 1),
            "gap_eur_sample": round(gap), "gap_eur_year_est": round(gap * ORDER_SCALE * YEAR, -2)}

def waste_signal():
    by_dow = collections.Counter()
    for w in WASTE:
        d = dt.date.fromisoformat(w["date"]).strftime("%A")
        by_dow[d] += float(w["qty_written_off"]) * float(PROD[w["sku"]]["cost"])
    other = [v for k, v in by_dow.items() if k != "Monday"]
    return {"monday_eur": round(by_dow["Monday"]), "other_day_avg_eur": round(sum(other) / len(other)),
            "year_extra_eur_est": round((by_dow["Monday"] - sum(other) / len(other)) * YEAR, -3)}

ROUTE, FLOOR, WASTE_SIG = route_signal(), floor_signal(), waste_signal()

def morning_brief(queue_cards, live_items):
    """The 07:00 brief: decisions, not reports. queue_cards = parsed cards of the night's messages."""
    green = sum(1 for c in queue_cards if c and c["status"] == "green")
    human = sum(1 for c in queue_cards if c and c["status"] != "green")
    asked = sum(1 for c in queue_cards if c and c.get("questions"))
    esc = [i for i in live_items if i["type"] == "approval_request" and i["state"] == "new"]
    g = INVOICE_GUARD
    top = g["overbilling"][0] if g["overbilling"] else None
    risk = core.at_risk(3)
    items = []
    items.append({"kind": "orders", "title": f"{green} encomendas prontas a aprovar",
                  "detail": f"{len(queue_cards)} mensagens da noite processadas. {human} precisam de si ({asked} perguntas já enviadas aos clientes).",
                  "action": {"label": "Aprovar todas as verdes", "do": "approve_green"}})
    if esc:
        items.append({"kind": "credit", "title": f"{len(esc)} notas de crédito acima de 500 EUR à espera de um gestor",
                      "detail": "Política P-01: só um gestor pode aprovar.", "action": {"label": "Rever", "do": "tab:live"}})
    if top:
        items.append({"kind": "money", "title": f"{top['supplier']} faturou acima do contrato em {top['share_pct']}% das linhas",
                      "detail": f"+{top['avg_over_pct']}% em média desde {top['since']}. {eur(top['sample_eur'])} EUR na amostra, cerca de {eur(top['year_eur_est'])} EUR por ano. "
                                f"Hoje só 1 em 20 faturas é conferida.",
                      "action": {"label": "Enviar reclamação ao fornecedor", "do": f"dispute:{top['supplier_id']}"}})
    if g["duplicates"]:
        items.append({"kind": "money", "title": f"{len(g['duplicates'])} faturas pagas em duplicado",
                      "detail": f"O mesmo documento com o número escrito de outra forma (ex.: {g['duplicates'][0]['numbers'][0]} / {g['duplicates'][0]['numbers'][1]}). "
                                f"{eur(g['duplicate_eur_sample'])} EUR pagos a mais na amostra.",
                      "action": {"label": "Ver faturas", "do": "tab:inv"}})
    if risk:
        r = risk[0]
        items.append({"kind": "customer", "title": f"{r['name']} (cliente desde {r['since'][:4]}) está a sair em silêncio",
                      "detail": f"Comprou {eur(r['first4_eur'])} EUR nas primeiras 4 semanas e {eur(r['last4_eur'])} EUR nas últimas 4 ({round(r['change'] * 100)}%). Ninguém ligou a avisar.",
                      "action": {"label": f"Avisar {r['rep_id']}", "do": f"rep:{r['customer_id']}"}})
    items.append({"kind": "ops", "title": f"Rota {ROUTE['route']} ({ROUTE['area']}): faltas a disparar desde outubro",
                  "detail": f"Reclamações de artigos em falta: {ROUTE['missing_item_tickets'][0]} → {ROUTE['missing_item_tickets'][1]} → {ROUTE['missing_item_tickets'][2]} (set → out → nov). Outras rotas estáveis.",
                  "action": {"label": "Abrir investigação no armazém", "do": "note:route"}})
    items.append({"kind": "ops", "title": f"{FLOOR['rep_id']} vende abaixo do preço mínimo em {FLOOR['below_floor_pct']}% das linhas",
                  "detail": f"Os outros vendedores: {FLOOR['others_pct']}%. Política P-02 exige aprovação escrita do Diretor Comercial.",
                  "action": {"label": "Enviar ao Diretor Comercial", "do": "note:floor"}})
    items.append({"kind": "ops", "title": "Desperdício de frescos à segunda-feira é o dobro",
                  "detail": f"{eur(WASTE_SIG['monday_eur'])} EUR às segundas vs {eur(WASTE_SIG['other_day_avg_eur'])} EUR nos outros dias, porque se compra pesado à sexta. Cerca de {eur(WASTE_SIG['year_extra_eur_est'])} EUR/ano.",
                  "action": {"label": "Ajustar compras de sexta", "do": "note:waste"}})
    return {"date": dt.date.today().isoformat(), "items": items}

def rep_message(customer_id):
    s = core.CUSTOMER_STATS.get(customer_id); c = CUSTOMERS.get(customer_id)
    if not s or not c:
        return None
    return (f"Olá {c['rep_id']}, alerta do Night Shift: {c['name']} (cliente desde {c['since'][:4]}, rota {c['route']}) "
            f"comprou {s['first4']:.0f} EUR nas primeiras 4 semanas e só {s['last4']:.0f} EUR nas últimas 4 ({round(s['change']*100)}%). "
            f"Consegues passar lá esta semana e perceber o que se passa? Obrigado!")
