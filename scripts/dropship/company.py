"""the store AI company: central database + department agents (rules layer).

Claude is the brain; this file is the shared memory and the guard rails every
agent run goes through. Nothing here sends email, pays, refunds, or orders.

  python scripts/dropship/company.py init
  python scripts/dropship/company.py import-order <shopify_order.json>
  python scripts/dropship/company.py check-orders [--today YYYY-MM-DD]
  python scripts/dropship/company.py support "<customer message>" [--order 1001]
  python scripts/dropship/company.py report [--period day|week|month] [--today YYYY-MM-DD]
  python scripts/dropship/company.py products [--top 5]
  python scripts/dropship/company.py ask "<CEO command>"
"""
import argparse, json, sqlite3, sys
from datetime import date, datetime, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data" / "dropship"
DB = DATA / "company.db"
FACTS = DATA / "store_facts.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS products(sku TEXT PRIMARY KEY, name TEXT, price REAL, cost REAL,
  supplier TEXT, supplier_url TEXT, backup_url TEXT, in_stock INTEGER DEFAULT 1, active INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, created TEXT, email TEXT, total REAL,
  financial_status TEXT, ship_country TEXT, bill_country TEXT, ship_zip TEXT, qty INTEGER,
  skus TEXT, supplier_order TEXT, supplier_paid INTEGER DEFAULT 0, tracking TEXT,
  shipped_on TEXT, status TEXT DEFAULT 'new', flags TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS ledger(day TEXT, type TEXT, description TEXT, order_id TEXT,
  revenue REAL DEFAULT 0, product_cost REAL DEFAULT 0, shipping REAL DEFAULT 0, fees REAL DEFAULT 0,
  refund REAL DEFAULT 0, ads REAL DEFAULT 0, other REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(ts TEXT, agent TEXT, kind TEXT, detail TEXT);
"""

START_CAPITAL = 50.0
LOW_CASH = 25.0
MAX_AUTO_QTY = 3            # more units than this = human review
MAX_AUTO_TOTAL = 150.0      # order value above this = human review
TRACKING_LATE_DAYS = 5      # paid + supplier ordered, no tracking after N days
FTC_WARN_DAY = 21           # FTC Mail Order Rule: ship within 30 days or get consent
FTC_LIMIT_DAY = 30


def db(path=None):
    con = sqlite3.connect(path or DB)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def log(con, agent, kind, detail):
    con.execute("INSERT INTO events VALUES(?,?,?,?)", (datetime.now().isoformat(timespec="seconds"), agent, kind, detail))
    con.commit()


# ---------------- Store Manager: ingest Shopify orders ----------------
def import_order(con, o):
    """Store a Shopify order (webhook orders/create payload shape)."""
    ship = o.get("shipping_address") or {}
    bill = o.get("billing_address") or {}
    items = o.get("line_items") or []
    con.execute("""INSERT OR REPLACE INTO orders(id,created,email,total,financial_status,ship_country,bill_country,
                   ship_zip,qty,skus,status) VALUES(?,?,?,?,?,?,?,?,?,?,COALESCE((SELECT status FROM orders WHERE id=?),'new'))""",
                (str(o.get("order_number") or o["id"]), (o.get("created_at") or "")[:10], o.get("email", ""),
                 float(o.get("total_price") or 0), o.get("financial_status", ""), ship.get("country_code", ""),
                 bill.get("country_code", ""), ship.get("zip", ""), sum(int(i.get("quantity", 0)) for i in items),
                 ",".join(i.get("sku") or "" for i in items), str(o.get("order_number") or o["id"])))
    con.commit()


# ---------------- Operations: order monitor ----------------
def review_order(con, r, today):
    """Return (action, reasons). Actions: fulfill, hold, wait, contact-customer, done."""
    reasons = []
    age = (today - date.fromisoformat(r["created"])).days if r["created"] else 0
    if r["status"] in ("shipped", "delivered", "cancelled", "refunded"):
        if r["status"] == "shipped" and not r["tracking"]:
            return "hold", ["marked shipped but no tracking: get real tracking from supplier, never invent one"]
        return "done", []
    if r["financial_status"] != "paid":
        return "wait", [f"payment status is '{r['financial_status']}', not paid"]
    if r["ship_country"] != "US":
        reasons.append(f"ships to {r['ship_country'] or 'unknown'}: store ships US only")
    if r["bill_country"] and r["bill_country"] != r["ship_country"]:
        reasons.append("billing country differs from shipping country")
    if (r["qty"] or 0) > MAX_AUTO_QTY:
        reasons.append(f"quantity {r['qty']} > {MAX_AUTO_QTY}")
    if (r["total"] or 0) > MAX_AUTO_TOTAL:
        reasons.append(f"total ${r['total']:.2f} > ${MAX_AUTO_TOTAL:.0f}")
    dupes = con.execute("SELECT COUNT(*) FROM orders WHERE ship_zip=? AND email!=? AND created>=?",
                        (r["ship_zip"], r["email"], (date.fromisoformat(r["created"]) - timedelta(days=1)).isoformat())).fetchone()[0]
    if r["ship_zip"] and dupes:
        reasons.append("another customer email ordered to the same ZIP within 24h")
    for sku in filter(None, (r["skus"] or "").split(",")):
        p = con.execute("SELECT in_stock FROM products WHERE sku=?", (sku,)).fetchone()
        if p is None:
            reasons.append(f"unknown SKU {sku}")
        elif not p["in_stock"]:
            reasons.append(f"supplier out of stock for {sku}: do not fulfill, offer wait or refund")
    if age >= FTC_LIMIT_DAY:
        reasons.append(f"day {age}: past FTC 30-day limit without shipping, refund unless customer consented to delay")
    elif age >= FTC_WARN_DAY:
        reasons.append(f"day {age}: send delay notice and get consent before day 30 (FTC Mail Order Rule)")
    if r["supplier_order"] and not r["tracking"] and age >= TRACKING_LATE_DAYS:
        reasons.append(f"supplier ordered {age} days ago, still no tracking: chase supplier")
    if reasons:
        return ("contact-customer" if any("FTC" in x for x in reasons) and len(reasons) == 1 else "hold"), reasons
    if r["supplier_order"]:
        return "wait", ["supplier order placed, waiting for tracking"]
    return "fulfill", ["clean paid order: place supplier order (The user approves while supplier payment is manual)"]


def check_orders(con, today):
    out = []
    for r in con.execute("SELECT * FROM orders ORDER BY created"):
        action, reasons = review_order(con, r, today)
        if action != "done":
            out.append((r["id"], action, reasons))
            con.execute("UPDATE orders SET flags=? WHERE id=?", ("; ".join(reasons), r["id"]))
    con.commit()
    log(con, "operations", "check-orders", f"{len(out)} orders need attention")
    return out


# ---------------- Customer Support ----------------
ESCALATE = {
    "chargeback": ["chargeback", "dispute", "bank", "fraud"],
    "refund dispute": ["want a refund", "want my money", "money back", "still no refund", "refund now", "where is my refund"],
    "damaged item": ["damaged", "broken", "cracked", "defective", "leak", "doesn't work", "not working", "stopped working"],
    "missing package": ["never arrived", "never received", "not received", "missing", "stolen", "lost"],
    "safety concern": ["fire", "smoke", "shock", "burn", "hurt", "injur", "sick", "melt", "spark"],
    "legal complaint": ["lawyer", "attorney", "sue", "lawsuit", "ftc", "attorney general", "bbb"],
}


def support(con, message, order_id=None, facts=None):
    """Return dict(reply, escalate, reason). Never invents order status or tracking."""
    facts = facts or json.loads(FACTS.read_text())
    m = message.lower()
    for reason, words in ESCALATE.items():
        if any(w in m for w in words):
            log(con, "support", "escalate", f"{reason}: {message[:120]}")
            return {"escalate": True, "reason": reason,
                    "reply": "Thanks for telling us. A team member is reviewing this personally and will reply within 1 business day."
                             + (" If you can, reply with a photo of the item and packaging." if reason == "damaged item" else "")}
    if any(w in m for w in ("where", "track", "status", "shipped", "when will")):
        if not order_id:
            return {"escalate": False, "reason": "need order number", "reply": "Happy to check. What is your order number (it starts with #)?"}
        r = con.execute("SELECT * FROM orders WHERE id=?", (str(order_id),)).fetchone()
        if r is None:
            return {"escalate": True, "reason": "order not found", "reply": "I could not find that order number. A team member will look it up and reply within 1 business day."}
        if r["tracking"]:
            return {"escalate": False, "reason": "tracking", "reply": f"Your order shipped. Tracking: {r['tracking']}. {facts['tracking']}"}
        return {"escalate": False, "reason": "not shipped",
                "reply": f"Your order #{r['id']} is being processed and has not shipped yet. Processing takes {facts['processing_days']}, then delivery takes {facts['delivery_estimate_us']}. You will get tracking by email when it ships."}
    if any(w in m for w in ("return", "exchange")):
        return {"escalate": False, "reason": "returns", "reply": facts["returns_policy"]}
    if any(w in m for w in ("cancel",)):
        return {"escalate": False, "reason": "cancel", "reply": facts["cancel_policy"]}
    if any(w in m for w in ("ship", "deliver", "how long")):
        return {"escalate": False, "reason": "shipping", "reply": f"Orders ship in {facts['processing_days']}; delivery takes {facts['delivery_estimate_us']}. We ship within the US."}
    for key, text in facts["products"].items():
        if key in m or (key == "fountain" and "filter" in m):
            return {"escalate": False, "reason": "product", "reply": text}
    log(con, "support", "escalate", f"unusual: {message[:120]}")
    return {"escalate": True, "reason": "unusual request", "reply": "Thanks for reaching out. A team member will reply within 1 business day."}


# ---------------- Finance ----------------
def report(con, period="week", today=None):
    today = today or date.today()
    start = today - {"day": timedelta(days=0), "week": timedelta(days=6), "month": timedelta(days=29)}[period]
    q = "SELECT COALESCE(SUM({}),0) FROM ledger WHERE day BETWEEN ? AND ?"
    s = lambda col: con.execute(q.format(col), (start.isoformat(), today.isoformat())).fetchone()[0]
    rev, cost, ship, fees, refund, ads, other = (s(c) for c in ("revenue", "product_cost", "shipping", "fees", "refund", "ads", "other"))
    orders = con.execute("SELECT COUNT(*) FROM ledger WHERE type='order' AND day BETWEEN ? AND ?", (start.isoformat(), today.isoformat())).fetchone()[0]
    net = rev - cost - ship - fees - refund - ads - other
    all_net = con.execute("SELECT COALESCE(SUM(revenue-product_cost-shipping-fees-refund-ads-other),0) FROM ledger").fetchone()[0]
    cash = START_CAPITAL + all_net
    unpaid = con.execute("SELECT COUNT(*) FROM orders WHERE status='new' AND financial_status='paid' AND supplier_paid=0").fetchone()[0]
    return {"period": period, "from": start.isoformat(), "to": today.isoformat(), "revenue": round(rev, 2), "orders": orders,
            "aov": round(rev / orders, 2) if orders else 0, "gross_profit": round(rev - cost - ship, 2), "net_profit": round(net, 2),
            "refund_rate": round(refund / rev, 3) if rev else 0, "expenses": round(fees + ads + other, 2),
            "cash_available": round(cash, 2), "unpaid_supplier_orders": unpaid,
            "alert": "LOW CASH: pause promotion, do not accept more orders than cash can front" if cash < LOW_CASH else "ok"}


# ---------------- Product Research ----------------
def products(top=5):
    rows = json.loads((DATA / "raw" / "scored_2026-12-04.json").read_text())
    return [(r["name"], r["total"], r["ae_cost"], r["retail"]) for r in rows if not r["reject"]][:top]


# ---------------- CEO router ----------------
ROUTES = [
    (("report", "business", "today", "finance", "profit"), "finance"),
    (("delayed", "orders", "tracking", "fulfill"), "operations"),
    (("supplier",), "supplier"),
    (("product", "sell", "listing"), "product-research"),
    (("marketing", "campaign", "content", "tiktok"), "marketing"),
]


def route(command):
    c = command.lower()
    for words, dept in ROUTES:
        if any(w in c for w in words):
            return dept
    return "ceo"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd"); ap.add_argument("arg", nargs="?")
    ap.add_argument("--today"); ap.add_argument("--period", default="week"); ap.add_argument("--order"); ap.add_argument("--top", type=int, default=5)
    a = ap.parse_args(argv)
    today = date.fromisoformat(a.today) if a.today else date.today()
    con = db()
    if a.cmd == "init":
        print(f"database ready: {DB}")
    elif a.cmd == "import-order":
        import_order(con, json.loads(Path(a.arg).read_text())); print("imported")
    elif a.cmd == "check-orders":
        for oid, action, reasons in check_orders(con, today):
            print(f"#{oid}: {action.upper()} - " + "; ".join(reasons))
    elif a.cmd == "support":
        print(json.dumps(support(con, a.arg, a.order), indent=1))
    elif a.cmd == "report":
        print(json.dumps(report(con, a.period, today), indent=1))
    elif a.cmd == "products":
        for p in products(a.top): print(p)
    elif a.cmd == "ask":
        print(f"route: {route(a.arg)}")
    else:
        ap.error("unknown command")


if __name__ == "__main__":
    main()
