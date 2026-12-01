#!/usr/bin/env python3
"""Generate a deterministic, fully synthetic MicroStar keg-network fixture.

Outputs (in this directory):
  demo_dataset.json              canonical rows for the 7 live source tables
  MicroStar_Demo_Dataset.xlsx    downloadable workbook (one sheet per table + assumptions)

Touches no database. loader: load_demo_dataset.py
"""
import json, math
from datetime import date
from pathlib import Path

OUT = Path(__file__).resolve().parent
AS_OF = date(2026, 1, 2)

REGIONS = {
    "North": (28.61, 77.21, "Delhi", "Delhi"),
    "South": (12.97, 77.59, "Bengaluru", "Karnataka"),
    "East":  (22.57, 88.36, "Kolkata", "West Bengal"),
    "West":  (19.07, 72.87, "Mumbai", "Maharashtra"),
}

def hav(a, b):
    r = 6371.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp = math.radians(b[0] - a[0]); dl = math.radians(b[1] - a[1])
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(x))

customers, coords = [], {}
def add_cust(cid, name, ctype, region, lat, lon, city=None):
    b = REGIONS[region]
    customers.append({
        "CustomerId": cid, "CustomerName": name, "CustomerType": ctype,
        "Region": region, "ShippingCity": city or b[2], "ShippingState": b[3],
        "Country": "IN", "Latitude": round(lat, 6), "Longitude": round(lon, 6),
        "CustomerStatus": "Active",
    })
    coords[cid] = (lat, lon)

# 3 shared maintenance facilities (deliberately span regions)
add_cust("CUST-0001", "Central Maintenance Hub", "Maintenance Facility", "North", 23.00, 78.00, "Bhopal")
add_cust("CUST-0002", "Deccan Maintenance Depot", "Maintenance Facility", "South", 15.30, 76.20, "Bellary")
add_cust("CUST-0003", "Eastern Maintenance Works", "Maintenance Facility", "East", 21.10, 85.60, "Angul")

# 4 distributors, one per region
add_cust("CUST-0004", "Northgate Distributor", "Distributor", "North", 28.70, 77.10)
add_cust("CUST-0005", "Southline Distributor", "Distributor", "South", 12.90, 77.70)
add_cust("CUST-0006", "Bay Distributor", "Distributor", "East", 22.50, 88.30)
add_cust("CUST-0007", "Westport Distributor", "Distributor", "West", 19.00, 72.90)

# 8 brewer sites, 2 per region (order destinations; surplus stock last-resort source)
BREWERS = [
    ("CUST-0101", "North Brewer Alpha", "North", 28.75, 77.40),
    ("CUST-0102", "North Brewer Beta", "North", 28.50, 76.95),
    ("CUST-0201", "South Brewer Alpha", "South", 12.95, 77.45),
    ("CUST-0202", "South Brewer Beta", "South", 13.10, 77.75),
    ("CUST-0301", "East Brewer Alpha", "East", 22.65, 88.45),
    ("CUST-0302", "East Brewer Beta", "East", 22.40, 88.20),
    ("CUST-0401", "West Brewer Alpha", "West", 19.15, 72.95),
    ("CUST-0402", "West Brewer Beta", "West", 18.90, 73.05),
]
for cid, name, region, lat, lon in BREWERS:
    add_cust(cid, name, "Brewer", region, lat, lon)

assert len(customers) == 15, len(customers)

sizes = [
    {"SizeId": "S20", "SizeCode": "20L", "SizeName": "20 Litre", "CapacityLitres": 20},
    {"SizeId": "S30", "SizeCode": "30L", "SizeName": "30 Litre", "CapacityLitres": 30},
    {"SizeId": "S50", "SizeCode": "50L", "SizeName": "50 Litre", "CapacityLitres": 50},
]

carriers = [
    {"CarrierId": "CAR-01", "CarrierCode": "SWF", "CarrierName": "SwiftHaul Logistics", "CostPerKegKmINR": 2.10, "MaxLoadKegs": 900, "SyntheticRateFlag": "Y"},
    {"CarrierId": "CAR-02", "CarrierCode": "DCF", "CarrierName": "Deccan Freight",      "CostPerKegKmINR": 1.85, "MaxLoadKegs": 280, "SyntheticRateFlag": "Y"},
    {"CarrierId": "CAR-03", "CarrierCode": "BRC", "CarrierName": "BlueRoute Carriers",   "CostPerKegKmINR": 2.35, "MaxLoadKegs": 1200, "SyntheticRateFlag": "Y"},
]

# ---- empty-keg inventory (as-of 2026-10-31, the latest reporting date) -------
# Deliberately shaped so the solver must exercise tier fallbacks and contention:
#   * Maintenance facilities hold centralised empty supply, but a few SKU/MF cells are
#     tightened so at least one order must fall back to a Distributor and one to a Brewer.
#   * Distributors hold regional empty stock.
#   * ONE brewer (CUST-0402) holds surplus empty stock -> brewer-fallback case.
#   * A shared-stock contention cell forces two orders to compete for one MF's 30L.
INV_AS_OF = "2026-10-31"
stock_plan = {
    # maintenance facilities: broad SKU coverage, with deliberate tight cells
    "CUST-0001": {"20L": 400, "30L": 180, "50L": 900},   # 30L tight -> contention with CUST-0002 holder
    "CUST-0002": {"20L": 380, "30L": 40,  "50L": 860},   # 30L nearly exhausted -> forces fallback
    "CUST-0003": {"20L": 300, "30L": 25,  "50L": 640},   # 30L tiny -> distributor/brewer fallback
    # distributors: modest regional stock
    "CUST-0004": {"20L": 120, "30L": 140, "50L": 180},
    "CUST-0005": {"20L": 110, "30L": 130, "50L": 170},
    "CUST-0006": {"20L": 90,  "30L": 100, "50L": 140},
    "CUST-0007": {"20L": 100, "30L": 120, "50L": 160},
    # brewer fallback: only West Brewer Beta holds surplus (30L + 50L)
    "CUST-0402": {"20L": 60,  "30L": 200, "50L": 120},
}
inventory = []
for cid, bysize in stock_plan.items():
    ctype = next(c["CustomerType"] for c in customers if c["CustomerId"] == cid)
    region = next(c["Region"] for c in customers if c["CustomerId"] == cid)
    name = next(c["CustomerName"] for c in customers if c["CustomerId"] == cid)
    for code, qty in bysize.items():
        if qty <= 0:
            continue
        inventory.append({
            "InventorySnapshotId": f"INV-{cid.split('-')[1]}-{code}",
            "CustomerId": cid, "CustomerName": name, "CustomerType": ctype,
            "Region": region, "SizeCode": code, "SnapshotDate": INV_AS_OF,
            "AvailableQuantity": qty, "InventoryType": "Empty kegs",
            "SyntheticSnapshotFlag": "Y",
        })

# ---- directed road-distance lanes (synthetic geodesic proxy, x1.25) ---------
lanes = []
for a in customers:
    for b in customers:
        if a["CustomerId"] == b["CustomerId"]:
            continue
        km = max(1, int(round(hav(coords[a["CustomerId"]], coords[b["CustomerId"]]) * 1.25)))
        lanes.append({
            "DistanceId": f"FRD-{a['CustomerId'].split('-')[1]}-{b['CustomerId'].split('-')[1]}",
            "OriginCustomerId": a["CustomerId"], "OriginCustName": a["CustomerName"],
            "DestCustomerId": b["CustomerId"], "DestCustName": b["CustomerName"],
            "RoadDistanceKm": km, "DistanceMethod": "Synthetic geodesic proxy",
            "SyntheticEstimateFlag": "Y",
        })

# ---- 20 open orders, 5 per region -------------------------------------------
# Case matrix embedded in the orders/stock so each scenario is auditable:
#   ORD-0001..5   North  : maintenance-preferred, distributor fallback, split, deadline, capacity
#   ORD-0006..10  South  : same shape
#   ORD-0011..15  East   : includes a quantity that must split across 2 sources
#   ORD-0016..20  West   : includes brewer-fallback (50L must use CUST-0402) and an infeasible-deadline
ORDER_PLAN = [
    # (order_id, dest brewer, size, qty, ordered, needed_by, note)
    ("ORD-0001", "CUST-0101", "50L", 300, "2026-09-01", "2026-11-15", "maintenance-preferred"),
    ("ORD-0002", "CUST-0102", "30L", 200, "2026-09-05", "2026-11-20", "maintenance-preferred"),
    ("ORD-0003", "CUST-0101", "20L", 150, "2026-09-10", "2026-11-25", "distributor-fallback-if-mf-short"),
    ("ORD-0004", "CUST-0102", "50L", 260, "2026-10-01", "2026-11-30", "split-across-sources"),
    ("ORD-0005", "CUST-0101", "30L", 120, "2026-10-15", "2026-12-05", "truck-capacity-case"),
    ("ORD-0006", "CUST-0201", "50L", 320, "2026-09-02", "2026-11-16", "maintenance-preferred"),
    ("ORD-0007", "CUST-0202", "30L", 210, "2026-09-07", "2026-11-21", "maintenance-preferred"),
    ("ORD-0008", "CUST-0201", "20L", 140, "2026-09-12", "2026-11-26", "distributor-fallback"),
    ("ORD-0009", "CUST-0202", "50L", 240, "2026-10-03", "2026-11-29", "split-across-sources"),
    ("ORD-0010", "CUST-0201", "30L", 100, "2026-10-16", "2026-12-06", "cheapest-same-tier"),
    ("ORD-0011", "CUST-0301", "50L", 280, "2026-09-03", "2026-11-17", "maintenance-preferred"),
    ("ORD-0012", "CUST-0302", "30L", 190, "2026-09-08", "2026-11-22", "maintenance-preferred"),
    ("ORD-0013", "CUST-0301", "20L", 160, "2026-09-13", "2026-11-27", "split-across-sources"),
    ("ORD-0014", "CUST-0302", "50L", 220, "2026-10-04", "2026-11-28", "stock-contention"),
    ("ORD-0015", "CUST-0301", "30L", 110, "2026-10-17", "2026-12-07", "cheapest-same-tier"),
    ("ORD-0016", "CUST-0401", "50L", 300, "2026-09-04", "2026-11-18", "maintenance-preferred"),
    ("ORD-0017", "CUST-0402", "30L", 180, "2026-09-09", "2026-11-23", "distributor-fallback"),
    ("ORD-0018", "CUST-0401", "20L", 130, "2026-09-14", "2026-11-24", "brewer-fallback-allowed"),
    ("ORD-0019", "CUST-0402", "50L", 240, "2026-10-05", "2026-11-27", "brewer-fallback-50L"),
    ("ORD-0020", "CUST-0401", "50L", 999, "2026-10-20", "2026-10-20", "infeasible-deadline-DEMO"),
]
orders = []
for oid, dest, size, qty, ordered, needed_by, note in ORDER_PLAN:
    orders.append({
        "OrderId": oid, "CustomerId": dest, "SizeCode": size,
        "OrderedDate": ordered, "NeededByDate": needed_by,
        "QuantityOrdered": qty, "QuantityPlanned": 0, "QuantityFulfilled": 0,
        "QuantityPending": qty, "OrderStatus": "Open",
        "_case": note,
    })

allocations = []  # filled after solve in load step; empty in fixture

data = {
    "as_of": "2026-01-02",
    "inventory_as_of": INV_AS_OF,
    "dimCustomer": customers,
    "dimProductSize": sizes,
    "dimCarrier": carriers,
    "ReportedInventory": inventory,
    "FreightRoadDistance": lanes,
    "KegOrder": orders,
    "FulfillmentAllocation": allocations,
}

if __name__ == "__main__":
    (OUT / "demo_dataset.json").write_text(json.dumps(data, indent=1))
    print("customers", len(customers), "sizes", len(sizes), "carriers", len(carriers),
          "inventory", len(inventory), "lanes", len(lanes), "orders", len(orders))

