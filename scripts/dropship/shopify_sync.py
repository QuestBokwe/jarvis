"""Pull Shopify orders into company.db (read-only API access).

Needs a Shopify custom app with read_orders, read_products, read_fulfillments scopes.
Set in .env (never in chat or under data/):
  SHOPIFY_STORE=your-store.myshopify.com
  SHOPIFY_TOKEN=shpat_...
  SHOPIFY_API_VERSION=2026-10   (verify current version on first run)

  python scripts/dropship/shopify_sync.py seed      # load products from shopify/products_import.csv
  python scripts/dropship/shopify_sync.py pull      # fetch last 60 days of orders, update DB + ledger
"""
import csv, json, os, sys, urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import company as C

ROOT = Path(__file__).resolve().parents[2]
QUERY = """query($q: String!, $after: String) {
  orders(first: 50, after: $after, query: $q, sortKey: CREATED_AT) {
    pageInfo { hasNextPage endCursor }
    nodes {
      name createdAt email displayFinancialStatus displayFulfillmentStatus cancelledAt
      totalPriceSet { shopMoney { amount } }
      shippingAddress { countryCodeV2 zip }
      billingAddress { countryCodeV2 }
      lineItems(first: 20) { nodes { sku quantity } }
      fulfillments { trackingInfo { number company } }
    }
  }
}"""


def env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
    store, token = os.environ.get("SHOPIFY_STORE"), os.environ.get("SHOPIFY_TOKEN")
    if not store or not token:
        sys.exit("SHOPIFY_STORE and SHOPIFY_TOKEN are not set in .env (Level 4 step).")
    return store, token, os.environ.get("SHOPIFY_API_VERSION", "2026-10")


def to_order(n):
    """GraphQL order node -> (shape company.import_order expects, tracking, status)."""
    oid = n["name"].lstrip("#")
    ship, bill = n.get("shippingAddress") or {}, n.get("billingAddress") or {}
    order = {"id": oid, "order_number": oid, "created_at": n["createdAt"], "email": n.get("email") or "",
             "total_price": n["totalPriceSet"]["shopMoney"]["amount"],
             "financial_status": (n.get("displayFinancialStatus") or "").lower(),
             "shipping_address": {"country_code": ship.get("countryCodeV2", ""), "zip": ship.get("zip", "")},
             "billing_address": {"country_code": bill.get("countryCodeV2", "")},
             "line_items": [{"sku": li.get("sku") or "", "quantity": li["quantity"]} for li in n["lineItems"]["nodes"]]}
    nums = [t["number"] for f in (n.get("fulfillments") or []) for t in (f.get("trackingInfo") or []) if t.get("number")]
    tracking = ", ".join(nums)
    fin = order["financial_status"]
    status = ("cancelled" if n.get("cancelledAt") else "refunded" if fin in ("refunded",)
              else "shipped" if n.get("displayFulfillmentStatus") == "FULFILLED" else "new")
    return order, tracking, status


def apply(con, n):
    order, tracking, status = to_order(n)
    C.import_order(con, order)
    con.execute("UPDATE orders SET status=?, tracking=COALESCE(NULLIF(?, ''), tracking) WHERE id=?", (status, tracking, order["id"]))
    # one ledger row per paid order; refunds recorded once
    paid = order["financial_status"] in ("paid", "partially_refunded", "refunded")
    has = lambda t: con.execute("SELECT 1 FROM ledger WHERE order_id=? AND type=?", (order["id"], t)).fetchone()
    total = float(order["total_price"])
    if paid and not has("order"):
        cost = 0.0
        for li in order["line_items"]:
            p = con.execute("SELECT cost FROM products WHERE sku=?", (li["sku"],)).fetchone()
            cost += (p["cost"] or 0) * li["quantity"] if p else 0
        con.execute("INSERT INTO ledger(day,type,description,order_id,revenue,product_cost,fees) VALUES(?,?,?,?,?,?,?)",
                    (order["created_at"][:10], "order", f"Shopify #{order['id']}", order["id"], total, round(cost, 2),
                     round(total * 0.029 + 0.30, 2)))
    if order["financial_status"] == "refunded" and not has("refund"):
        con.execute("INSERT INTO ledger(day,type,description,order_id,refund) VALUES(?,?,?,?,?)",
                    (date.today().isoformat(), "refund", f"Refund #{order['id']}", order["id"], total))
    con.commit()
    return order["id"], status


def seed(con, path=None):
    path = path or C.DATA / "shopify" / "products_import.csv"
    n = 0
    for r in csv.DictReader(open(path, encoding="utf-8")):
        con.execute("INSERT OR REPLACE INTO products(sku,name,price,cost,in_stock,active) VALUES(?,?,?,?,1,?)",
                    (r["Variant SKU"], r["Title"], float(r["Variant Price"]), float(r["Cost per item"] or 0),
                     1 if r["Status"] == "active" else 0))
        n += 1
    con.commit()
    return n


def pull(con, days=60):
    store, token, ver = env()
    url = f"https://{store}/admin/api/{ver}/graphql.json"
    q, after, seen = f"created_at:>={(date.today() - timedelta(days=days)).isoformat()}", None, []
    while True:
        body = json.dumps({"query": QUERY, "variables": {"q": q, "after": after}}).encode()
        req = urllib.request.Request(url, body, {"Content-Type": "application/json", "X-Shopify-Access-Token": token})
        data = json.load(urllib.request.urlopen(req, timeout=30))
        if data.get("errors"):
            sys.exit(f"Shopify API error: {data['errors']}")
        page = data["data"]["orders"]
        seen += [apply(con, n) for n in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    C.log(con, "store-manager", "shopify-pull", f"{len(seen)} orders synced")
    return seen


if __name__ == "__main__":
    con = C.db()
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "seed":
        print(f"{seed(con)} products loaded")
    elif cmd == "pull":
        for oid, st in pull(con):
            print(f"#{oid} {st}")
    else:
        sys.exit(__doc__)
