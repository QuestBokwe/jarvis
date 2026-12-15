"""Build the project workbooks from scored research data.

Run: python scripts/dropship/build_workbooks.py
Writes PRODUCT_RESEARCH.xlsx, SUPPLIER_DATABASE.xlsx, PROFITABILITY_ANALYSIS.xlsx,
BUSINESS_FINANCES.xlsx into data/dropship/. Profitability and finance sheets use live
Excel formulas so the user can change inputs.
"""
import json
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2] / "data" / "dropship"
RAW = ROOT / "raw"
DATE = "2026-12-04"
HDR = PatternFill("solid", fgColor="2F3E46")
EST = PatternFill("solid", fgColor="FFF4CC")   # yellow = estimate / input
VER = PatternFill("solid", fgColor="DDF2E3")   # green = observed / verified
BAD = PatternFill("solid", fgColor="F8D7DA")
AE = "https://www.aliexpress.us/item/{}.html"


def sheet(wb, title, headers, rows, widths=None, first=False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = HDR
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    return ws


def legend(ws):
    ws.append([])
    ws.append(["Legend: green = observed on " + DATE + " (verified on the page that day); yellow = estimate or input; red = rejected."])


scored = json.loads((RAW / f"scored_{DATE}.json").read_text())
live = [r for r in scored if not r["reject"]]
short15 = live[:15]
top10 = live[:10]

# ---------------- PRODUCT_RESEARCH.xlsx ----------------
wb = Workbook()
sheet(wb, "Scoring Model", ["Criterion", "Points", "How it is scored", "Data type"], [
    ["Market demand", 20, "10 = log Walmart review count (top 20 results) / 20k; 10 = log AliExpress units sold (top 20) / 100k", "Observed counts, scaled"],
    ["Profit potential", 20, "10 = net margin / 50%; 10 = net $ per order / $12. Retail = 1.3x Walmart median of listings with 20+ reviews", "Formula on observed prices + estimates"],
    ["Competition", 15, "Judgment: brand dominance, listing saturation, price anchoring", "ESTIMATE"],
    ["Supplier reliability", 15, "1.2 pts per proven AE listing (50+ sold, no promo price), max 10; +5 if top rating >= 4.7", "Observed"],
    ["Shipping speed", 10, "10 = 3+ real US-stock listings; 7 = 1-2; 4 = China only (~7-13 days); -2 if bulky", "Observed, title-matched"],
    ["Marketing potential", 10, "Judgment: visual demo, before/after, problem-solution hook", "ESTIMATE"],
    ["Differentiation", 10, "Judgment: room for bundle, better design, brand story", "ESTIMATE"],
    ["Hard rejects", "0", "Lithium battery, lasers, medical/health claims, patents/trademarks, water-filtration claims", "Rule"],
], [22, 8, 90, 30], first=True)

cols = ["Rank", "Product", "Category", "Total /100", "Demand /20", "Profit /20", "Competition /15", "Supplier /15",
        "Shipping /10", "Marketing /10", "Differentiation /10", "AE cost $ (observed median)", "AE units sold top20",
        "Real US-stock listings", "Walmart price $ (observed)", "Walmart reviews top20", "Suggested retail $ (est)",
        "Extra shipping $ (est)", "Gross margin (est)", "Net margin (est)", "Net $/order (est)", "Top AE listing", "Risks", "Reject reason"]
rows = []
for i, r in enumerate(scored, 1):
    rows.append([i, r["name"], r["category"], r["total"], r["s_demand"], r["s_profit"], r["s_comp"], r["s_supplier"],
                 r["s_shipping"], r["s_marketing"], r["s_diff"], r["ae_cost"], r["ae_sold_top20"], r["us_proven"],
                 r["wm_price"], r["wm_reviews"], r["retail"], r["ship_est"],
                 r["gross_margin"] and round(r["gross_margin"], 3), r["net_margin"] and round(r["net_margin"], 3),
                 r["net_per_order"] and round(r["net_per_order"], 2),
                 AE.format(r["ae_top_id"]) if r["ae_top_id"] else "", r["risk"], r["reject"]])
ws = sheet(wb, "All 50 Scored", cols, rows, [5, 28, 11, 9, 8, 8, 9, 9, 9, 9, 9, 10, 10, 9, 10, 10, 10, 9, 9, 9, 9, 48, 50, 50])
for row in ws.iter_rows(min_row=2, max_row=51):
    for c in row[11:16]: c.fill = VER
    for c in row[16:21]: c.fill = EST
    for c in (row[6], row[9], row[10]): c.fill = EST
    if row[23].value: row[1].fill = BAD
legend(ws)

sheet(wb, "Shortlist 15", ["Rank", "Product", "Category", "Total", "AE cost $", "Retail $ (est)", "Net $/order (est)", "Real US stock", "Main risk"],
      [[i, r["name"], r["category"], r["total"], r["ae_cost"], r["retail"], r["net_per_order"] and round(r["net_per_order"], 2), r["us_proven"], r["risk"]]
       for i, r in enumerate(short15, 1)], [5, 28, 11, 8, 9, 10, 10, 9, 70])

ws = sheet(wb, "Top 3 + Pick", ["Role", "Product", "Why", "Verified on " + DATE, "Open questions"], [
    ["PRIMARY", "Cat Water Fountain (1.5L, USB pump, filter)",
     "Score #1 (83). Highest net $/order. Filters = repeat purchases. Strong demo content (cats drinking). Cat owners spend on wellness.",
     "AE listing 3256813079719465: $8.49 sale (list $17.01), seller 'Super Popular Discount Store', 264 own sales, 10,000+ across similar items, delivery Dec 11-17 (75.7% <= 11 days), free returns 90 days, refund if no delivery in 30 days. Only 13 units in stock.",
     "Spec lists 'Battery Included: Yes'; confirm the pump is USB-wired, no battery. Order 1 sample. Check CJ for US stock."],
    ["SECOND", "Reusable Pet Hair Roller (washable sticky roller)",
     "Score 77.6. $1-2 cost vs $14-19 retail. Best before/after video product. Cross-sells to the same cat owner.",
     "AE listing 3256807159056356: $1.09 shown, seller 'Shop1103726987 Store' with 10,000+ own sales, 4.9 / 2,272 reviews, free returns 90 days.",
     "Avoid ChomChom-style ratchet design (patented). China ship only."],
    ["THIRD", "Pet Grooming Glove (2-piece)",
     "Score 72.7. Bundle filler: Shed Kit = roller + glove. Raises AOV without new supplier risk.",
     "AE listing 3256811495810937: $2.84, 4.9 / 2,773 reviews across similar items, but this seller only 9 own sales.",
     "Find a seller with 1,000+ own sales before listing."],
    ["NOT CHOSEN (higher score, off-brand)", "Motion-sensor cabinet lights, acrylic organizer, heatless curling rod",
     "Scored 77-78 but split the brand across home/beauty. Kept as phase-2 tests.", "", ""],
], [22, 34, 60, 80, 55])
for row in ws.iter_rows(min_row=2, max_row=4):
    row[3].fill = VER

src = [["Supplier prices, units sold, ratings, US stock", "aliexpress.us search + product pages", DATE, "Fetched in browser; promo/new-shopper prices excluded from medians"],
       ["Retail prices and review counts", "walmart.com search", DATE, "Fetched in browser"],
       ["Amazon prices", "amazon.com", DATE, "NOT USED: Amazon blocks AI agents; respected"],
       ["CJdropshipping prices / US stock", "cjdropshipping.com (The user's logged-in Chrome)", DATE, "Fountain: no US stock, $13.16 + $17.12 shipping. Glove: $0.57, 12 US units"],
       ["Shopify pricing", "shopify.com/pricing, tech.co, nerdwallet", DATE, "$1/mo for 3 months on Basic/Starter; Basic then $39/mo monthly ($29 annual); Starter $5/mo, Spotlight theme only"],
       ["Shopify Payments", "nerdwallet, ecommerce-platforms.com", DATE, "2.9% + $0.30 online US cards on Basic; +1% intl cards"]]
sheet(wb, "Sources", ["What", "Source", "Date", "Notes"], src, [40, 40, 12, 80])
wb.save(ROOT / "PRODUCT_RESEARCH.xlsx")

# ---------------- SUPPLIER_DATABASE.xlsx ----------------
wb = Workbook()
sup = [
    ["AliExpress (Choice / marketplace)", "aliexpress.us", "Cat Water Fountain", 8.49, 0, "China", "Dec 11-17 from Dec 4 (7-13 days)", "Free returns 90 days; refund if no delivery in 30 days", "Yes", "Seller 264 own sales", "DSers (free plan)", "VERIFIED " + DATE, "Medium: low stock (13), price swings $8.49-$12.45"],
    ["AliExpress backup listing", AE.format("3256812807678445"), "Cat Water Fountain 1.2L", 7.33, 0, "China", "Not checked on page", "Not checked", "Yes", "1,000+ sold, 4.9", "DSers", "Search data only", "Medium"],
    ["CJdropshipping", "https://cjdropshipping.com/product/pet-cat-dog-stainless-steel-automatic-circulation-water-dispenser-intelligent-fountain-pets-accessories-p-1651788214971146240.html", "Cat Water Fountain 2L, 304 stainless, US plug (SKU CJMY174605316PK)", 13.16, 17.12, "China (no CJ US-warehouse fountain found, 2 pages checked)", "Processing 1-4 days, delivery 7-13 days (CJPacket SP Sensitive)", "Per CJ policy", "Yes", "3,764 store lists, 0 disputes, factory stock 14,539", "CJ Shopify app (free)", "VERIFIED 2026-12-04 (logged in)", "High: $30.28 landed > $27.99 price. Not viable"],
    ["CJdropshipping", "https://cjdropshipping.com/product/pet-hair-remover-mitt-pet-hair-remover-gloves-deshedding-brush-glove-for-dog-cat-rabbit-with-long-short-curly-hair-p-2503191148021601200.html", "Pet Hair Remover Mitt (SKU CJYD233200837KP)", 0.57, None, "US warehouse (12 units) + China (large stock)", "Not shown on page", "Per CJ policy", "Yes", "7,339 store lists, SKU dispute rate 0.05%", "CJ Shopify app (free)", "VERIFIED 2026-12-04 (logged in)", "Low-Medium: tiny US stock; shipping cost not shown"],
    ["AliExpress", AE.format("3256807159056356"), "Reusable Pet Hair Roller", 1.09, 0, "China", "Not shown on page", "Free returns 90 days", "Yes", "Seller 10,000+ own sales, 4.9 / 2,272", "DSers", "VERIFIED " + DATE, "Low"],
    ["AliExpress backup", AE.format("3256806675555455"), "Pet Hair Roller w/ self-cleaning base", 1.33, 0, "China", "Not checked", "Not checked", "Yes", "10,000+ sold", "DSers", "Search data only", "Medium: design may resemble patented product"],
    ["AliExpress", AE.format("3256811495810937"), "Pet Grooming Glove 2pc", 2.84, 0, "China", "Not shown", "Free returns 90 days", "Yes", "Seller only 9 own sales", "DSers", "VERIFIED " + DATE, "High: weak seller, replace"],
    ["AliExpress US-stock", AE.format("3256812914450137"), "Pet Grooming Mitt (US stock)", 9.05, 0, "US", "Not checked", "Not checked", "Yes", "4 sold", "DSers", "Search data only", "High: no track record"],
    ["Spocket", "spocket.co", "US/EU supplier catalog", None, None, "US/EU", "Faster", "Varies", "Yes", "", "Shopify app, from $39.99/mo (Capterra)", "Pricing via 3rd party", "Over budget"],
    ["AutoDS", "autods.com", "Automation + sourcing", None, None, "", "", "", "", "", "From ~$9.90-19.90/mo (conflicting)", "Pricing via 3rd party", "Over budget at start"],
    ["Zendrop", "zendrop.com", "Sourcing + fulfillment", None, None, "", "", "", "", "", "Free plan claimed; paid from $49/mo", "Not verified", "Check free-plan limits"],
]
ws = sheet(wb, "Suppliers", ["Supplier", "Website / listing", "Product", "Product cost $", "Shipping $", "Ships from", "Estimated delivery", "Returns / refunds", "Tracking", "Rating / history", "Integration", "Verification", "Risk"],
           sup, [28, 48, 30, 10, 9, 14, 26, 34, 8, 30, 30, 22, 36], first=True)
for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
    if str(row[11].value).startswith("VERIFIED"): row[11].fill = VER
    elif "NOT" in str(row[11].value): row[11].fill = BAD
    else: row[11].fill = EST
sheet(wb, "Primary vs Backup", ["Product", "Primary", "Backup", "Action before launch"], [
    ["Cat Water Fountain", "AliExpress 3256813079719465 ($8.49, free shipping)", "AliExpress 3256812807678445 ($7.33)", "CJ checked 2026-12-04: no US-stock fountain; best CJ option lands at $30.28, rejected"],
    ["Reusable Pet Hair Roller", "AliExpress 3256807159056356", "AliExpress 3256806675555455", "Order 1 sample with the fountain sample"],
    ["Pet Grooming Glove", "CJ CJYD233200837KP ($0.57, 7,339 lists, US + China stock)", "AliExpress 3256811495810937", "Get CJ shipping quote to US in the CJ shipping calculator"],
], [26, 40, 46, 70])
sheet(wb, "Top 10 Detail", ["Rank", "Product", "AE cost $ (median)", "Top AE listing", "Real US-stock listings", "Best US-stock listing(s)", "Delivery assumption"],
      [[i, r["name"], r["ae_cost"], AE.format(r["ae_top_id"]) if r["ae_top_id"] else "", r["us_proven"],
        "; ".join(f'{AE.format(b[0])} ${b[2]} ({b[3]} sold)' for b in (r["us_best"] or [])), "China 7-13 days unless US stock confirmed"]
       for i, r in enumerate(top10, 1)], [5, 28, 10, 48, 10, 90, 34])
wb.save(ROOT / "SUPPLIER_DATABASE.xlsx")

# ---------------- PROFITABILITY_ANALYSIS.xlsx ----------------
wb = Workbook()
ws = wb.active; ws.title = "Calculator"
labels = ["Selling price", "Product cost", "Shipping to customer", "Payment % (Shopify Payments)", "Payment fixed $",
          "Platform/app fee per order", "Refund allowance %", "Ad spend per order (CAC)",
          "= Payment fees", "= Refund cost", "= Gross profit", "= Net profit", "Gross margin", "Net margin",
          "Break-even price (no ads)", "Break-even CAC (max ad $/order)", "Break-even ROAS"]
prods = [("Fountain bundle (fountain + 4 filters)", 27.99, 10.49, 0), ("Pet Hair Roller", 14.99, 1.33, 0),
         ("Shed Kit (roller + glove)", 24.99, 4.17, 0), ("Fountain solo", 24.99, 8.49, 0)]
ws.append(["Input (yellow) / Output"] + [p[0] for p in prods])
for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = HDR
for lab in labels: ws.append([lab])
for j, (name, price, cost, ship) in enumerate(prods, 2):
    L = get_column_letter(j)
    vals = {2: price, 3: cost, 4: ship, 5: 0.029, 6: 0.30, 7: 0, 8: 0.05, 9: 0}
    for r, v in vals.items():
        ws[f"{L}{r}"] = v; ws[f"{L}{r}"].fill = EST
    ws[f"{L}10"] = f"={L}2*{L}5+{L}6"
    ws[f"{L}11"] = f"={L}2*{L}8"
    ws[f"{L}12"] = f"={L}2-{L}3-{L}4"
    ws[f"{L}13"] = f"={L}12-{L}10-{L}11-{L}7-{L}9"
    ws[f"{L}14"] = f"={L}12/{L}2"
    ws[f"{L}15"] = f"={L}13/{L}2"
    ws[f"{L}16"] = f"=({L}3+{L}4+{L}6+{L}7)/(1-{L}5-{L}8)"
    ws[f"{L}17"] = f"={L}13+{L}9"
    ws[f"{L}18"] = f'=IF({L}17>0,{L}2/{L}17,"n/a")'
    for r in (14, 15): ws[f"{L}{r}"].number_format = "0.0%"
ws.column_dimensions["A"].width = 34
for j in range(2, 6): ws.column_dimensions[get_column_letter(j)].width = 22
ws.append([]); ws.append(["Cost for fountain bundle = $8.49 fountain (observed) + $2.00 for 4 filters (ESTIMATE, not yet sourced). Glove $2.84 observed, roller $1.33 observed."])

ws = wb.create_sheet("Scenarios")
ws.append(["Fountain bundle, per month", "Conservative", "Moderate", "Optimistic", "Notes"])
for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = HDR
rows = [("Orders / month", 3, 15, 60, "Organic only; ESTIMATE"),
        ("Selling price", 24.99, 27.99, 29.99, ""),
        ("Product cost incl. filters", 14.45, 10.49, 9.49, "Conservative uses $12.45 listed price seen in search"),
        ("Refund rate", 0.12, 0.06, 0.04, "Electrical item; China shipping"),
        ("Shopify plan / month", 39, 1, 1, "Conservative = after the 3-month $1 promo"),
        ("Apps / month", 0, 0, 0, "DSers free plan")]
for r in rows: ws.append(list(r))
ws.append(["Net per order", *[f"={L}3-{L}4-({L}3*0.029+0.3)-{L}3*{L}5" for L in "BCD"]])
ws.append(["Monthly net profit", *[f"={L}2*{L}8-{L}6-{L}7" for L in "BCD"]])
ws.append(["Orders to cover $39 Basic plan", *[f"=ROUNDUP(39/{L}8,0)" for L in "BCD"]])
for L in "BCD":
    ws[f"{L}5"].number_format = "0%"
ws.column_dimensions["A"].width = 32; ws.column_dimensions["E"].width = 50

ws = wb.create_sheet("Cash Flow")
ws.append(["$50 budget plan", "Amount $", "Status", "Notes"])
for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = HDR
for r in [("WV business registration (Form WV/BUS-APP)", 30, "Needs approval", "Required before doing business per WV Tax Division"),
          ("Shopify Basic, 3 months at $1", 3, "Needs approval", "Then $39/mo; cancel or upgrade decision by month 3"),
          ("Sample order: fountain + roller (+ glove)", 13, "Needs approval", "Quality check before selling; skip only if budget forces"),
          ("Domain", 0, "Deferred", "Use free myshopify.com domain until first 10 orders"),
          ("Ads", 0, "Not planned", "Organic only")]:
    ws.append(list(r))
ws.append(["Total committed", "=SUM(B2:B6)"])
ws.append(["Cash reserve left of $50", "=50-B7"])
ws.append([])
ws.append(["Float risk: you pay the supplier at order time; Shopify Payments pays out a few business days later (new accounts can be held longer). Each fountain order ties up about $10.50 until payout. With ~$4 reserve, at most 0-1 open orders before profit comes back. Keep 2+ fountain costs of buffer before promoting."])
ws.column_dimensions["A"].width = 44; ws.column_dimensions["D"].width = 70
wb.save(ROOT / "PROFITABILITY_ANALYSIS.xlsx")

# ---------------- BUSINESS_FINANCES.xlsx ----------------
wb = Workbook()
ws = wb.active; ws.title = "Ledger"
ws.append(["Date", "Type", "Description", "Order #", "Revenue $", "Product cost $", "Shipping $", "Processing fee $", "Platform/app $", "Refund $", "Ads $", "Other expense $", "Supplier paid? (Y/N)", "Net $"])
for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = HDR
for r in range(2, 502):
    ws[f"N{r}"] = f'=IF(A{r}="","",E{r}-F{r}-G{r}-H{r}-I{r}-J{r}-K{r}-L{r})'
for i, w in enumerate([11, 12, 36, 9, 10, 11, 10, 11, 11, 9, 8, 11, 12, 10], 1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = "A2"
ws = wb.create_sheet("Dashboard")
ws.append(["Metric", "Value"])
for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = HDR
L = "Ledger!"
for m, f in [("Starting capital", 50),
             ("Total revenue", f"=SUM({L}E:E)"),
             ("Orders", f'=COUNTIF({L}B:B,"order")'),
             ("Average order value", '=IFERROR(B3/B4,0)'),
             ("Product + shipping cost", f"=SUM({L}F:F)+SUM({L}G:G)"),
             ("Fees (processing + platform)", f"=SUM({L}H:H)+SUM({L}I:I)"),
             ("Refunds", f"=SUM({L}J:J)"),
             ("Refund rate", '=IFERROR(B8/B3,0)'),
             ("Ads", f"=SUM({L}K:K)"),
             ("Other expenses", f"=SUM({L}L:L)"),
             ("Gross profit", "=B3-B6"),
             ("Net profit", f"=SUM({L}N:N)"),
             ("Cash available (capital + net)", "=B2+B13"),
             ("Unpaid supplier orders", f'=COUNTIFS({L}B:B,"order",{L}M:M,"N")'),
             ("CASH ALERT", '=IF(B14<25,"LOW CASH: under $25, pause promotion","OK")')]:
    ws.append([m, f])
ws.column_dimensions["A"].width = 34; ws.column_dimensions["B"].width = 40
ws.append([]); ws.append(["Ledger Type values: order, refund, expense, payout. Daily/weekly/monthly reports: python data/dropship/company/company.py report --period day|week|month"])
wb.save(ROOT / "BUSINESS_FINANCES.xlsx")
print("built 4 workbooks")
