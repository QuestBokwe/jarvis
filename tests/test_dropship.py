import json, sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "dropship"))
import company as C

FACTS = json.loads((C.DATA / "store_facts.json").read_text())


def order(n, **kw):
    o = {"id": n, "order_number": n, "created_at": "2026-12-01T10:00:00Z", "email": f"c{n}@example.com",
         "total_price": "27.99", "financial_status": "paid",
         "shipping_address": {"country_code": "US", "zip": f"2650{n % 10}"},
         "billing_address": {"country_code": "US"}, "line_items": [{"sku": "FOUNTAIN", "quantity": 1}]}
    o.update(kw)
    return o


def setup(tmp_path):
    con = C.db(tmp_path / "t.db")
    con.execute("INSERT INTO products(sku,name,in_stock) VALUES('FOUNTAIN','Fountain',1),('ROLLER','Roller',0)")
    return con


def act(con, oid, today=date(2026, 12, 2)):
    r = con.execute("SELECT * FROM orders WHERE id=?", (str(oid),)).fetchone()
    return C.review_order(con, r, today)


def test_clean_paid_order_is_fulfilled(tmp_path):
    con = setup(tmp_path); C.import_order(con, order(1001))
    assert act(con, 1001)[0] == "fulfill"


def test_unpaid_order_waits(tmp_path):
    con = setup(tmp_path); C.import_order(con, order(1002, financial_status="pending"))
    assert act(con, 1002)[0] == "wait"


def test_suspicious_orders_held(tmp_path):
    con = setup(tmp_path)
    C.import_order(con, order(1003, billing_address={"country_code": "NG"}))
    C.import_order(con, order(1004, line_items=[{"sku": "FOUNTAIN", "quantity": 9}]))
    C.import_order(con, order(1005, shipping_address={"country_code": "CA", "zip": "X"}))
    for n in (1003, 1004, 1005):
        assert act(con, n)[0] == "hold"


def test_out_of_stock_never_fulfilled(tmp_path):
    con = setup(tmp_path); C.import_order(con, order(1006, line_items=[{"sku": "ROLLER", "quantity": 1}]))
    action, reasons = act(con, 1006)
    assert action == "hold" and "out of stock" in reasons[0]


def test_ftc_clock(tmp_path):
    con = setup(tmp_path); C.import_order(con, order(1007))
    assert act(con, 1007, date(2026, 12, 23))[0] == "contact-customer"
    assert "past FTC" in " ".join(act(con, 1007, date(2026, 12, 31))[1])


def test_missing_tracking_chased_and_never_invented(tmp_path):
    con = setup(tmp_path); C.import_order(con, order(1008))
    con.execute("UPDATE orders SET supplier_order='AE123' WHERE id='1008'")
    assert "no tracking" in " ".join(act(con, 1008, date(2026, 12, 8))[1])
    con.execute("UPDATE orders SET status='shipped' WHERE id='1008'")
    assert act(con, 1008)[0] == "hold"


def test_support_escalates_risky_topics(tmp_path):
    con = setup(tmp_path)
    for msg in ("I'm filing a chargeback", "the fountain sparked and smoked", "package never arrived",
                "it arrived broken", "my lawyer will call", "I want a refund now"):
        assert C.support(con, msg, facts=FACTS)["escalate"], msg


def test_support_answers_routine_from_facts(tmp_path):
    con = setup(tmp_path)
    r = C.support(con, "what is your return policy?", facts=FACTS)
    assert not r["escalate"] and r["reply"] == FACTS["returns_policy"]
    assert "filter" in C.support(con, "how often do I change the filter?", facts=FACTS)["reply"]


def test_support_never_fabricates_status(tmp_path):
    con = setup(tmp_path)
    assert "order number" in C.support(con, "where is my order?", facts=FACTS)["reply"]
    r = C.support(con, "where is my order?", order_id="9999", facts=FACTS)
    assert r["escalate"] and "could not find" in r["reply"]
    C.import_order(con, order(1009))
    r = C.support(con, "where is my order?", order_id="1009", facts=FACTS)
    assert "has not shipped" in r["reply"] and "Tracking:" not in r["reply"]


def test_finance_report_and_cash_alert(tmp_path):
    con = setup(tmp_path)
    con.execute("INSERT INTO ledger(day,type,revenue,product_cost,fees) VALUES('2026-12-01','order',27.99,10.49,1.11)")
    con.execute("INSERT INTO ledger(day,type,other) VALUES('2026-12-01','expense',33)")
    rep = C.report(con, "week", date(2026, 12, 4))
    assert rep["orders"] == 1 and rep["net_profit"] == round(27.99 - 10.49 - 1.11 - 33, 2)
    assert rep["cash_available"] == 33.39 and rep["alert"] == "ok"
    con.execute("INSERT INTO ledger(day,type,product_cost) VALUES('2026-12-02','order',10.49)")
    assert C.report(con, "week", date(2026, 12, 4))["alert"].startswith("LOW CASH")


def test_ceo_routes_commands():
    assert C.route("Give me today's business report") == "finance"
    assert C.route("Investigate delayed orders") == "operations"
    assert C.route("Find five new products worth selling") == "product-research"
    assert C.route("Find a better supplier for our best-selling product") == "supplier"
    assert C.route("Create next week's marketing campaign") == "marketing"


# ---------------- Shopify sync ----------------
import shopify_sync as S


def gql_node(name="#1010", fin="PAID", ful="UNFULFILLED", tracking=None, cancelled=None):
    return {"name": name, "createdAt": "2026-12-05T14:00:00Z", "email": "a@example.com",
            "displayFinancialStatus": fin, "displayFulfillmentStatus": ful, "cancelledAt": cancelled,
            "totalPriceSet": {"shopMoney": {"amount": "24.99"}},
            "shippingAddress": {"countryCodeV2": "US", "zip": "26501"}, "billingAddress": {"countryCodeV2": "US"},
            "lineItems": {"nodes": [{"sku": "FOUNTAIN", "quantity": 1}]},
            "fulfillments": [{"trackingInfo": [{"number": tracking, "company": "USPS"}]}] if tracking else []}


def test_seed_loads_products_from_import_csv(tmp_path):
    con = C.db(tmp_path / "s.db")
    assert S.seed(con) == 3
    assert con.execute("SELECT cost FROM products WHERE sku='FOUNTAIN'").fetchone()[0] == 8.49


def test_sync_paid_order_writes_one_ledger_row(tmp_path):
    con = C.db(tmp_path / "s.db"); S.seed(con)
    S.apply(con, gql_node()); S.apply(con, gql_node())
    rows = con.execute("SELECT revenue, product_cost, fees FROM ledger WHERE order_id='1010'").fetchall()
    assert len(rows) == 1 and tuple(rows[0]) == (24.99, 8.49, round(24.99 * 0.029 + 0.30, 2))
    assert C.review_order(con, con.execute("SELECT * FROM orders WHERE id='1010'").fetchone(), date(2026, 12, 6))[0] == "fulfill"


def test_sync_tracking_marks_shipped_and_refund_recorded_once(tmp_path):
    con = C.db(tmp_path / "s.db"); S.seed(con)
    S.apply(con, gql_node(ful="FULFILLED", tracking="9400111"))
    r = con.execute("SELECT status, tracking FROM orders WHERE id='1010'").fetchone()
    assert tuple(r) == ("shipped", "9400111")
    S.apply(con, gql_node(fin="REFUNDED")); S.apply(con, gql_node(fin="REFUNDED"))
    assert con.execute("SELECT COUNT(*) FROM ledger WHERE type='refund'").fetchone()[0] == 1


def test_unpaid_order_not_in_ledger(tmp_path):
    con = C.db(tmp_path / "s.db"); S.seed(con)
    S.apply(con, gql_node(fin="PENDING"))
    assert con.execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 0
