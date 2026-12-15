"""Score 50 candidate products on the 100-point model.

Inputs: raw/aliexpress_*.json and raw/walmart_*.json (observed 2026-12-04).
Judgment inputs (competition, marketing, differentiation, weight, risk) are set
per product below and labeled ESTIMATE in the workbook.
Run: python scripts/dropship/score_products.py
"""
import json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "data" / "dropship"
RAW = ROOT / "raw"

# term: (display name, category, weight S/M/L, competition 0-15, marketing 0-10,
#        differentiation 0-10, reject reason or "", risk note)
J = {
 "dog lick mat": ("Silicone Lick Mat", "Pet", "S", 7, 9, 6, "", "Food-contact silicone; ask supplier for food-grade/LFGB test"),
 "cat water fountain": ("Cat Water Fountain", "Pet", "M", 8, 8, 7, "", "Pump is electrical (USB); filter refills = repeat purchase; Petlibro dominates"),
 "reusable pet hair remover roller": ("Reusable Pet Hair Roller", "Pet", "S", 7, 10, 5, "", "ChomChom design is patented: only sell visibly different designs"),
 "dog paw cleaner cup": ("Dog Paw Washer Cup", "Pet", "S", 10, 9, 6, "", "Thin US stock"),
 "cat window perch": ("Cat Window Perch", "Pet", "L", 8, 8, 6, "", "Bulky; suction-cup failure = returns + injury complaints"),
 "dog car seat cover hammock": ("Dog Car Seat Hammock", "Pet/Auto", "L", 7, 6, 5, "", "Bulky, heavy shipping"),
 "pet grooming glove": ("Pet Grooming Glove", "Pet", "S", 6, 8, 4, "", "Very cheap, low AOV"),
 "automatic cat laser toy": ("Automatic Cat Laser Toy", "Pet", "S", 8, 9, 6, "REJECT: laser product (FDA/CDRH rules) + eye-safety claims", ""),
 "slow feeder dog bowl": ("Slow Feeder Dog Bowl", "Pet", "M", 6, 7, 4, "", "Food contact"),
 "dog poop bag holder": ("Poop Bag Holder", "Pet", "S", 5, 4, 3, "", "Commodity, low AOV"),
 "vegetable chopper": ("Vegetable Chopper", "Kitchen", "M", 4, 8, 3, "", "Blade injury complaints; OXO and saturated"),
 "reusable silicone food storage bag": ("Silicone Food Bags", "Kitchen", "S", 6, 6, 5, "", "Food-contact testing needed"),
 "drawer organizer divider": ("Drawer Dividers", "Home Org", "M", 8, 8, 6, "", "Size-fit returns"),
 "magnetic spice rack refrigerator": ("Magnetic Fridge Spice Rack", "Kitchen", "M", 9, 7, 6, "", "Low AE seller depth"),
 "electric spin scrubber": ("Electric Spin Scrubber", "Home", "M", 5, 9, 4, "", "Li-ion battery shipping + thin margin vs Walmart $24"),
 "sink caddy sponge holder": ("Sink Sponge Caddy", "Kitchen", "S", 6, 6, 4, "", "Low AOV"),
 "motion sensor led cabinet light": ("Motion-Sensor Cabinet Lights", "Home", "S", 6, 9, 5, "", "Rechargeable battery; FCC marking"),
 "sunset lamp projector": ("Sunset Lamp", "Lifestyle", "S", 3, 8, 2, "", "Saturated since 2021"),
 "galaxy star projector": ("Galaxy Projector", "Lifestyle", "M", 3, 8, 3, "", "Saturated; electrical; Kids-room marketing triggers children's-product rules"),
 "magnetic car phone mount": ("Magnetic Car Phone Mount", "Tech/Auto", "S", 4, 7, 3, "", "Saturated; MagSafe trademark"),
 "magnetic power bank": ("Magnetic Power Bank", "Tech", "S", 4, 7, 3, "REJECT: lithium battery (fire risk, hazmat shipping, UL claims)", ""),
 "cable organizer box": ("Cable Management Box", "Home Org", "M", 10, 7, 6, "", "Low Walmart demand signal"),
 "adjustable phone stand desk": ("Desk Phone Stand", "Tech", "S", 5, 5, 3, "", "Commodity"),
 "foldable laptop stand": ("Foldable Laptop Stand", "Tech", "M", 5, 6, 4, "", "onn/Walmart brand at $14"),
 "neck fan portable": ("Portable Neck Fan", "Lifestyle", "S", 6, 7, 4, "REJECT: lithium battery + hair-entanglement injuries; seasonal (summer)", ""),
 "key finder tracker": ("Bluetooth Key Tracker", "Tech", "S", 4, 6, 3, "REJECT: Apple/Google network trademark claims; FCC; stalking-safety rules", ""),
 "screen cleaner brush": ("Screen Cleaner Brush", "Tech", "S", 6, 5, 4, "", "Search results mixed; weak data"),
 "resistance bands set": ("Resistance Bands Set", "Fitness", "S", 4, 7, 3, "", "Saturated; snap-injury claims"),
 "mini massage gun": ("Mini Massage Gun", "Fitness", "M", 4, 8, 3, "REJECT: lithium battery + health/therapeutic claim risk", ""),
 "foam roller": ("Foam Roller", "Fitness", "L", 6, 6, 3, "", "Bulky, thin US stock"),
 "posture corrector": ("Posture Corrector", "Fitness", "S", 4, 7, 3, "REJECT: medical-device style claims; high return rate", ""),
 "weighted jump rope counter": ("Smart Jump Rope", "Fitness", "S", 8, 7, 5, "", "No US stock found"),
 "ab roller wheel": ("Ab Roller Wheel", "Fitness", "M", 5, 6, 3, "", "Commodity"),
 "grip strength trainer": ("Grip Strength Trainer", "Fitness", "S", 6, 6, 4, "", "Low AOV"),
 "packing cubes": ("Packing Cubes Set", "Travel", "M", 6, 7, 5, "", "Walmart $13 anchors price low"),
 "memory foam travel neck pillow": ("Travel Neck Pillow", "Travel", "M", 5, 6, 4, "", "Bulky-ish"),
 "jewelry travel case": ("Travel Jewelry Case", "Travel", "S", 6, 7, 6, "", "Gift-friendly"),
 "silicone travel bottles": ("Silicone Travel Bottles", "Travel", "S", 6, 6, 4, "", "Leak complaints common"),
 "digital luggage scale": ("Digital Luggage Scale", "Travel", "S", 6, 6, 4, "", "Coin battery; accuracy complaints"),
 "car trunk organizer": ("Car Trunk Organizer", "Auto", "L", 6, 8, 5, "", "Bulky; US stock thin"),
 "car seat gap filler": ("Car Seat Gap Filler", "Auto", "S", 3, 8, 3, "REJECT: Drop Stop holds a patent and enforces it", ""),
 "cable clips desk": ("Adhesive Cable Clips", "Home Org", "S", 6, 6, 3, "", "Low AOV"),
 "acrylic makeup organizer": ("Acrylic Makeup Organizer", "Home Org", "M", 7, 8, 5, "", "Breakage in transit"),
 "scalp massager shampoo brush": ("Scalp Massager Brush", "Beauty", "S", 5, 8, 4, "", "Avoid 'hair growth' claims"),
 "heatless curling rod": ("Heatless Curling Rod", "Beauty", "S", 6, 10, 6, "", "Kitsch is the known brand; show real results only"),
 "electric callus remover": ("Electric Callus Remover", "Beauty", "S", 5, 9, 4, "REJECT: skin injury risk + battery; Dr. Scholl's owns the shelf", ""),
 "vitamin c shower filter": ("Vitamin C Shower Filter", "Home", "S", 5, 7, 4, "REJECT: water-filtration and health claims need certification (NSF)", ""),
 "portable blender": ("Portable Blender", "Kitchen", "M", 4, 8, 3, "REJECT: lithium battery + blade; recalls in category", ""),
 "self watering plant globe": ("Self-Watering Plant Globes", "Home", "M", 8, 6, 5, "", "No AE data returned; glass breakage"),
 "wooden desk organizer": ("Wooden Desk Organizer", "Home Org", "L", 8, 5, 6, "", "No AE data returned"),
}

SHIP_EST = {"S": 0.0, "M": 2.5, "L": 7.0}   # ESTIMATE: extra shipping beyond AE listed price
PAY = lambda p: p * 0.029 + 0.30             # Shopify Payments Basic, US cards
REFUND = 0.05                                # ESTIMATE: 5% of revenue lost to refunds


def load():
    ae = {r[0]: r for r in json.loads((RAW / "aliexpress_2026-12-04.json").read_text())["rows"]}
    wm = {r[0]: r for r in json.loads((RAW / "walmart_2026-12-04.json").read_text())["rows"]}
    m = json.loads((RAW / "aliexpress_us_matched_2026-12-04.json").read_text())["rows"]
    return ae, wm, m


def score_row(term, ae, wm, m):
    name, cat, wt, comp, mkt, diff, reject, risk = J[term]
    a, w = ae.get(term), wm.get(term)
    mm = m.get(term) or [0, 0, None, None, 0, []]
    # Cost: median of title-matched proven listings; fall back to unmatched median
    cost = mm[3] or (a[1] if a and a[1] else None)
    us_n, us_proven, us_price = mm[0], mm[1], mm[2]
    ae_sold = a[3] if a else 0
    wm_rev = w[4] if w else 0
    wm_price = (w[2] or w[1]) if w else None
    # Retail: 1.3x Walmart established median (brand premium cap), rounded to .99 (ESTIMATE).
    # No cost-plus floor: if cost is too high for the market price, the margin should show it.
    retail = math.floor(wm_price * 1.3) + 0.99 if wm_price else None
    ship = SHIP_EST[wt]
    net = gm = nm = None
    if cost and retail:
        gross = retail - cost - ship
        net = gross - PAY(retail) - retail * REFUND
        gm, nm = gross / retail, net / retail
    # Demand 20: log-scaled Walmart reviews (10) + AE units sold top20 (10)
    d = min(10, 10 * math.log10(max(wm_rev, 1)) / math.log10(20000)) + \
        min(10, 10 * math.log10(max(ae_sold, 1)) / math.log10(100000))
    # Profit 20: margin % (10) + net dollars per order (10)
    p = 0 if net is None else max(0, min(10, 10 * nm / 0.5)) + max(0, min(10, 10 * net / 12))
    # Supplier reliability 15: proven AE listings + rating
    sup = 0 if not a else min(10, 1.2 * a[2]) + (5 if (a[10] or 0) >= 4.7 else 2)
    # Shipping 10: US-warehouse depth
    # China-direct (about 7-13 days observed) earns 4; real US stock earns more
    shp = 10 if us_proven >= 3 else 7 if us_proven >= 1 else 4
    if wt == "L": shp = max(0, shp - 2)
    total = round(d + p + comp + sup + shp + mkt + diff, 1)
    if reject: total = 0
    return dict(term=term, name=name, category=cat, weight=wt, ae_cost=cost, ae_sold_top20=ae_sold,
                ae_top_id=a[7] if a else None, us_listings=us_n, us_proven=us_proven, us_price=us_price,
                us_best=mm[5], wm_price=wm_price, wm_reviews=wm_rev,
                wm_example=w[5] if w else None, retail=retail, ship_est=ship,
                gross_margin=gm, net_margin=nm, net_per_order=net,
                s_demand=round(d, 1), s_profit=round(p, 1), s_comp=comp, s_supplier=round(sup, 1),
                s_shipping=shp, s_marketing=mkt, s_diff=diff, total=total, reject=reject, risk=risk)


def main():
    ae, wm, m = load()
    rows = [score_row(t, ae, wm, m) for t in J]
    rows.sort(key=lambda r: -r["total"])
    (ROOT / "raw" / "scored_2026-12-04.json").write_text(json.dumps(rows, indent=1))
    for i, r in enumerate(rows, 1):
        print(f'{i:2} {r["total"]:5} {r["name"][:28]:28} cost={r["ae_cost"]} retail={r["retail"]} net={r["net_per_order"] and round(r["net_per_order"],2)} us={r["us_proven"]} {r["reject"][:30]}')


if __name__ == "__main__":
    main()
