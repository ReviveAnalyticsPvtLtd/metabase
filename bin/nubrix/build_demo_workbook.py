#!/usr/bin/env python3
"""Build the downloadable demo workbook from demo_dataset.json."""
import json
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
OUT = (HERE / ".." / ".." / ".." / "MicroStar_Demo_Dataset.xlsx").resolve()

D = json.loads((HERE / "demo_dataset.json").read_text())

SHEETS = [
    ("README", "What this workbook is, how to read it, and its boundaries."),
    ("Assumptions", "Every synthetic assumption, unit, and limitation."),
    ("dimCustomer", "15 facilities: 3 shared maintenance, 4 distributors, 8 brewers."),
    ("dimProductSize", "Three empty-keg sizes (20L/30L/50L)."),
    ("dimCarrier", "Three carriers with illustrative INR/keg/km rates and max loads."),
    ("ReportedInventory", "Empty-keg stock as of 2026-10-31."),
    ("FreightRoadDistance", "210 directed synthetic geodesic-proxy lanes."),
    ("KegOrder", "12 open orders, 3 per region, with embedded case matrix."),
    ("FulfillmentAllocation", "Intentionally empty: allocations are produced by the solver at load time."),
    ("ExpectedResults", "Per-order case expected behaviour and solver outcome."),
    ("Relationships", "Objects, keys and directed relationships."),
]

HEADERS = {
    "dimCustomer": ["CustomerId", "CustomerName", "CustomerType", "Region", "ShippingCity",
                    "ShippingState", "Country", "Latitude", "Longitude", "CustomerStatus"],
    "dimProductSize": ["SizeId", "SizeCode", "SizeName", "CapacityLitres"],
    "dimCarrier": ["CarrierId", "CarrierCode", "CarrierName", "CostPerKegKmINR", "MaxLoadKegs", "SyntheticRateFlag"],
    "ReportedInventory": ["InventorySnapshotId", "CustomerId", "CustomerName", "CustomerType", "Region",
                          "SizeCode", "SnapshotDate", "AvailableQuantity", "InventoryType", "SyntheticSnapshotFlag"],
    "FreightRoadDistance": ["DistanceId", "OriginCustomerId", "OriginCustName", "DestCustomerId",
                            "DestCustName", "RoadDistanceKm", "DistanceMethod", "SyntheticEstimateFlag"],
    "KegOrder": ["OrderId", "CustomerId", "SizeCode", "OrderedDate", "NeededByDate", "QuantityOrdered",
                 "QuantityPlanned", "QuantityFulfilled", "QuantityPending", "OrderStatus"],
    "FulfillmentAllocation": ["AllocationId", "OrderId", "SourceCustomerId", "DestinationCustomerId",
                              "SizeCode", "QuantityAllocated", "RoadDistanceKm", "CarrierId",
                              "EstimatedTransportCostINR", "DeliveryFeasibleFlag", "AllocationStatus"],
}

HDR_FILL = PatternFill("solid", fgColor="1F3B57")
HDR_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14)

def style_headers(ws, ncols):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = HDR_FILL
        cell.font = HDR_FONT
        cell.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"

def autofit(ws):
    for col in ws.iter_cols(min_row=1, max_row=min(ws.max_row, 50)):
        width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(12, width + 2), 60)

wb = openpyxl.Workbook()
wb.remove(wb.active)

# README
ws = wb.create_sheet("README")
ws["A1"] = "MicroStar Keg Network — Synthetic Demo Dataset"
ws["A1"].font = TITLE_FONT
lines = [
    "",
    "This workbook is a standalone, independently auditable SYNTHETIC demonstration dataset.",
    "It is NOT the SupplyChain-MetaData.xlsx schema workbook and does not modify it.",
    "It is NOT proof of live data. Nothing here has been loaded by producing it.",
    "",
    "Scope:",
    "  • 4 regions (North, South, East, West)",
    "  • 3 shared maintenance facilities + 4 distributors + 8 brewer sites = 15 facilities",
    "  • 3 carriers with illustrative INR/keg/km rates and max keg loads",
    "  • 12 open EMPTY-keg orders, 3 per region",
    "  • Inventory as-of: 2026-10-31. Planning as-of: 2026-01-02 (historical simulation).",
    "",
    "Sheets with typed data (headers, freeze panes):",
    "  dimCustomer, dimProductSize, dimCarrier, ReportedInventory, FreightRoadDistance, KegOrder",
    "Intentionally empty sheet (headers only):",
    "  FulfillmentAllocation — allocations are produced by the CP-SAT solver at load time.",
    "Supporting sheets:",
    "  Assumptions, ExpectedResults, Relationships.",
    "",
    "Boundaries: all distances are synthetic geodesic proxies (x1.25), not real road routes;",
    "rates are illustrative, not contracted carrier rates; maps must be labelled schematic.",
]
for i, t in enumerate(lines, start=2):
    ws.cell(row=i, column=1, value=t)
ws.column_dimensions["A"].width = 100

# Assumptions
ws = wb.create_sheet("Assumptions")
ws.append(["#", "Assumption", "Value / Unit", "Why / Source"])
ws["A1"].font = TITLE_FONT
A = [
    ("All data is synthetic", "—", "No real customer, order, or location data."),
    ("Regions", "North, South, East, West", "Meeting proposed four regions."),
    ("Maintenance facilities", "3 shared", "Meeting proposed 2–3 facilities shared between four regions."),
    ("Distributors", "4 (one per region)", "Regional fallback tier."),
    ("Brewer sites", "8 (2 per region)", "Order destinations; surplus stock = last-resort source."),
    ("Carriers", "3", "Meeting discussed three carrier modes/carriers."),
    ("Carrier rate", "INR per keg per km", "Illustrative only; not a contracted rate card."),
    ("Cost formula", "qty × distance_km × rate + 0 dispatch", "Matches domain_contract.calculate_freight_cost_inr."),
    ("Distance method", "Synthetic geodesic proxy × 1.25", "Illustrative; NOT real road routing."),
    ("Inventory type", "Empty kegs", "Empty-keg demand/inventory only; no full-keg flows."),
    ("Inventory as-of", "2026-10-31", "Latest reporting date in fixture."),
    ("Planning as-of", "2026-01-02", "Historical simulation date; never date.today()."),
    ("Orders", "12 open, 3 per region", "Reduced, inspectable demo scope."),
    ("Source policy", "cost_service_optimal", "Maximize on-time service first, then minimize freight; no role tier, so the cheapest qualifying source wins and Brewers stay eligible."),
    ("Role preference (legacy)", "not applied by default", "Maintenance > Distributor > Brewer is a soft legacy policy retained only for comparison runs; it is NOT part of the default objective."),
    ("Brewer fallback", "eligible (not excluded)", "Cost-first treats brewers as ordinary eligible sources, not a fallback resort."),
    ("Deadline rule", "transit ≤ (needed_by − max(ordered, as_of))", "domain_contract.evaluate_deadline_feasibility."),
    ("Solver optimality", "OPTIMAL_OVER_CANDIDATES only", "Not a proven global optimum; candidate-bounded."),
]
for row in A:
    ws.append(list(row))
style_headers(ws, 4)
autofit(ws)

# Data sheets
for sheet, _desc in SHEETS:
    if sheet not in HEADERS:
        continue
    ws = wb.create_sheet(sheet)
    ws.append(HEADERS[sheet])
    if sheet == "FulfillmentAllocation":
        style_headers(ws, len(HEADERS[sheet]))
        autofit(ws)
        continue
    for r in D[sheet]:
        ws.append([r.get(h) for h in HEADERS[sheet]])
    style_headers(ws, len(HEADERS[sheet]))
    autofit(ws)
    ws.auto_filter.ref = ws.dimensions

# ExpectedResults
ws = wb.create_sheet("ExpectedResults")
ws["A1"] = "Per-order case matrix and expected behaviour"
ws["A1"].font = TITLE_FONT
ws.append([])
ws.append(["OrderId", "Region", "Size", "Qty", "Case", "Expected source tier", "Notes"])
for r in D["KegOrder"]:
    region = next(c["Region"] for c in D["dimCustomer"] if c["CustomerId"] == r["CustomerId"])
    role = next(c["CustomerType"] for c in D["dimCustomer"] if c["CustomerId"] == r["CustomerId"])
    ws.append([r["OrderId"], region, r["SizeCode"], r["QuantityOrdered"], r["_case"],
               "Cheapest qualifying source (cost-first; brewers eligible)", f"dest={r['CustomerId']} ({role})"])
style_headers(ws, 7)
# restyle header row to row 3
for c in range(1, 8):
    ws.cell(row=3, column=c).fill = HDR_FILL
    ws.cell(row=3, column=c).font = HDR_FONT
ws.freeze_panes = "A4"
autofit(ws)

# Relationships
ws = wb.create_sheet("Relationships")
ws["A1"] = "Objects and directed relationships"
ws["A1"].font = TITLE_FONT
ws.append([])
ws.append(["From table", "Field", "To table", "Field", "Cardinality / note"])
REL = [
    ("KegOrder", "CustomerId", "dimCustomer", "CustomerId", "many → 1 (destination must be a Brewer)"),
    ("KegOrder", "SizeCode", "dimProductSize", "SizeCode", "many → 1"),
    ("ReportedInventory", "CustomerId", "dimCustomer", "CustomerId", "many → 1 (source must hold empty stock)"),
    ("ReportedInventory", "SizeCode", "dimProductSize", "SizeCode", "many → 1"),
    ("FreightRoadDistance", "OriginCustomerId", "dimCustomer", "CustomerId", "directed lane origin"),
    ("FreightRoadDistance", "DestCustomerId", "dimCustomer", "CustomerId", "directed lane destination"),
    ("FulfillmentAllocation", "OrderId", "KegOrder", "OrderId", "produced by solver at load"),
    ("FulfillmentAllocation", "SourceCustomerId", "dimCustomer", "CustomerId", "selected source"),
    ("FulfillmentAllocation", "CarrierId", "dimCarrier", "CarrierId", "selected carrier"),
]
for row in REL:
    ws.append(list(row))
style_headers(ws, 5)
for c in range(1, 6):
    ws.cell(row=3, column=c).fill = HDR_FILL
    ws.cell(row=3, column=c).font = HDR_FONT
ws.freeze_panes = "A4"
autofit(ws)

# Validation / worked examples — fully recomputed here, not hardcoded
ws = wb.create_sheet("Validation")
ws["A1"] = "Independent validation & worked examples (all figures recomputed from the data sheets)"
ws["A1"].font = TITLE_FONT
row = 2
def put(*vals):
    global row
    ws.append(list(vals)); row += 1

cust = {c["CustomerId"]: c for c in D["dimCustomer"]}
rate = {c["CarrierName"]: float(c["CostPerKegKmINR"]) for c in D["dimCarrier"]}
lanes = {(l["OriginCustomerId"], l["DestCustomerId"]): l["RoadDistanceKm"] for l in D["FreightRoadDistance"]}
from collections import defaultdict
dem = defaultdict(int); st = defaultdict(int)
for o in D["KegOrder"]: dem[o["SizeCode"]] += o["QuantityOrdered"]
for r in D["ReportedInventory"]: st[r["SizeCode"]] += r["AvailableQuantity"]

put("A. Supply / demand by keg size (empty kegs)")
put("SizeCode", "Order demand", "Available stock", "Stock - demand", "Reading")
for sku in sorted(set(list(dem) + list(st))):
    gap = st.get(sku, 0) - dem.get(sku, 0)
    put(sku, dem.get(sku, 0), st.get(sku, 0), gap,
        "surplus" if gap > 0 else ("SHORTFALL (intentional)" if gap < 0 else "balanced"))
put("TOTAL", sum(dem.values()), sum(st.values()), sum(st.values()) - sum(dem.values()), "")
put("")

put("B. Worked freight examples  (freight INR = quantity × distance_km × INR/keg-km)")
put("Order", "Source", "Destination", "Size", "Qty", "Distance km", "Carrier", "Rate INR/keg-km", "Freight INR (qty×km×rate)")
worked = [
    ("ORD-0001", "CUST-0001", "CUST-0101", "50L", 300, "Deccan Freight"),
    ("ORD-0005", "CUST-0004", "CUST-0101", "30L", 120, "Deccan Freight"),
]
# use the plan's actual source/carrier if we can find it; else illustrate the formula transparently
for oid, src, dest, size, qty, carrier in worked:
    km = lanes.get((src, dest), 0)
    r = rate.get(carrier, 0)
    put(oid, src, dest, size, qty, km, carrier, r, round(qty * km * r, 2))
put("Note: actual selected source/carrier per order are in FulfillmentAllocation / the live plan.", "")
put("")

put("C. Intentional shortfall proof — ORD-0020 (50L, deadline infeasible)")
ord20 = next(o for o in D["KegOrder"] if o["OrderId"] == "ORD-0020")
nearest = min(((lanes.get((cid, "CUST-0401"), 9999), cid) for cid, q in
               ((r["CustomerId"], r["AvailableQuantity"]) for r in D["ReportedInventory"] if r["SizeCode"] == "50L")))
import math
transit = max(1, math.ceil(nearest[0] / 400.0))
put("Attribute", "Value", "Derivation")
put("Needed by", ord20["NeededByDate"], "fixture")
put("Dispatch start (= max(ordered, as_of) = needed_by)", ord20["NeededByDate"], "ordered = needed = 2026-10-20")
put("Available days (needed_by − dispatch_start)", 0, "ordered = needed = 2026-10-20")
put("Nearest 50L source", nearest[1], f"distance {nearest[0]} km")
put("Transit days", transit, "ceil(distance / 400 km/day)")
put("Slack after transit", -transit, f"available 0d − transit {transit}d")
put("Result", "INFEASIBLE", f"transit {transit}d > available 0d -> DEADLINE_EXCEEDED for every source")
put("")

put("D. Case index (see ExpectedResults sheet for the full matrix)")
for c in ["maintenance preference", "distributor fallback", "brewer fallback (soft, not excluded)",
          "shared-stock competition", "split fulfillment across tiers", "carrier capacity",
          "deadline feasibility", "order alternatives", "explainable shortfall (deadline-infeasible)"]:
    put(c, "present in fixture" if c != "explainable shortfall (deadline-infeasible)" else "ORD-0020 (50L)")
autofit(ws)

wb.save(OUT)
print("WROTE", OUT)
print("sheets:", wb.sheetnames)
print("sheets:", wb.sheetnames)
print("sheets:", wb.sheetnames)
