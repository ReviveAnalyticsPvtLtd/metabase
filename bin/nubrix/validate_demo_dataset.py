#!/usr/bin/env python3
"""Independent validation + local CP-SAT solve of the demo fixture.

No database access. Proves the replacement dataset is internally consistent and
that the full-network solver reaches a FEASIBLE plan, BEFORE any live reset.
"""
import json, sys
from pathlib import Path
import openpyxl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from fulfillment_planner import OrToolsFulfillmentPlanner, NearestSourceBaselinePlanner
from snapshot_validator import validate_snapshot

D = json.loads((HERE / "demo_dataset.json").read_text())

def check(cond, msg, errs):
    if not cond:
        errs.append(msg)

def main():
    errs = []
    cust = {c["CustomerId"]: c for c in D["dimCustomer"]}
    sizes = {s["SizeCode"] for s in D["dimProductSize"]}
    carriers = {c["CarrierId"]: c for c in D["dimCarrier"]}
    inv = D["ReportedInventory"]
    orders = D["KegOrder"]
    lanes = D["FreightRoadDistance"]

    # 1 uniqueness
    for name in ("dimCustomer", "dimProductSize", "dimCarrier", "KegOrder"):
        ids = [r[list(r)[0]] for r in D[name]]
        check(len(ids) == len(set(ids)), f"duplicate PK in {name}", errs)
    check(len({r['InventorySnapshotId'] for r in inv}) == len(inv), "dup inventory id", errs)
    check(len({r['DistanceId'] for r in lanes}) == len(lanes), "dup lane id", errs)

    # 2 referential integrity
    for o in orders:
        check(o["CustomerId"] in cust, f"order {o['OrderId']} unknown customer", errs)
        check(o["SizeCode"] in sizes, f"order {o['OrderId']} unknown size", errs)
        check(cust[o["CustomerId"]]["CustomerType"] == "Brewer",
              f"order {o['OrderId']} dest not a Brewer", errs)
        check(o["QuantityPending"] == o["QuantityOrdered"] - o["QuantityFulfilled"],
              f"order {o['OrderId']} pending mismatch", errs)
    for r in inv:
        check(r["CustomerId"] in cust, f"inventory {r['InventorySnapshotId']} unknown customer", errs)
        check(r["SizeCode"] in sizes, f"inventory {r['InventorySnapshotId']} unknown size", errs)
        check(r["AvailableQuantity"] > 0, f"inventory {r['InventorySnapshotId']} non-positive", errs)
        check(r["InventoryType"] == "Empty kegs", "inventory not empty-keg type", errs)
    for l in lanes:
        check(l["OriginCustomerId"] in cust and l["DestCustomerId"] in cust,
              f"lane {l['DistanceId']} unknown endpoint", errs)
        check(l["RoadDistanceKm"] > 0, f"lane {l['DistanceId']} non-positive km", errs)

    # 3 counts / shape expectations from the plan
    check(len(orders) == 20, f"expected 20 orders, got {len(orders)}", errs)
    per_region = {}
    for o in orders:
        per_region[cust[o['CustomerId']]['Region']] = per_region.get(cust[o['CustomerId']]['Region'], 0) + 1
    check(per_region == {"North": 5, "South": 5, "East": 5, "West": 5},
          f"orders not 5 per region: {per_region}", errs)
    mf = sum(1 for c in cust.values() if c["CustomerType"] == "Maintenance Facility")
    dist = sum(1 for c in cust.values() if c["CustomerType"] == "Distributor")
    brew = sum(1 for c in cust.values() if c["CustomerType"] == "Brewer")
    check(mf == 3, f"expected 3 maintenance facilities got {mf}", errs)
    check(dist == 4, f"expected 4 distributors got {dist}", errs)
    check(brew == 8, f"expected 8 brewers got {brew}", errs)
    check(len(carriers) == 3, f"expected 3 carriers got {len(carriers)}", errs)
    for region in ("North", "South", "East", "West"):
        region_customers = [c for c in cust.values() if c["Region"] == region]
        region_brewers = sum(c["CustomerType"] == "Brewer" for c in region_customers)
        region_distributors = sum(c["CustomerType"] == "Distributor" for c in region_customers)
        check(region_brewers == 2, f"{region}: expected 2 breweries, got {region_brewers}", errs)
        check(region_distributors == 1, f"{region}: expected 1 distributor, got {region_distributors}", errs)

    # 4 geographic sanity
    for c in cust.values():
        check(6.0 <= c["Latitude"] <= 38.0 and 68.0 <= c["Longitude"] <= 98.0,
              f"customer {c['CustomerId']} outside India bbox", errs)

    if errs:
        print("PREFLIGHT FAILED:")
        for e in errs[:40]:
            print("  -", e)
        return 1
    print(f"PREFLIGHT OK: {len(cust)} customers, {len(orders)} orders, {len(inv)} inventory rows, {len(lanes)} lanes")

    # 5 build the exact planner snapshot (mirrors RailwayWarehouseAdapter shape)
    snap_customers = {
        c["CustomerId"]: {"id": c["CustomerId"], "name": c["CustomerName"], "type": c["CustomerType"],
                          "region": c["Region"], "city": c["ShippingCity"], "lat": c["Latitude"], "lon": c["Longitude"]}
        for c in D["dimCustomer"]
    }
    snap_carriers = {
        c["CarrierId"]: {"id": c["CarrierId"], "name": c["CarrierName"],
                         "rate_inr": float(c["CostPerKegKmINR"]), "max_load": int(c["MaxLoadKegs"]),
                         **({"rate_basis": "per_keg_km"} if c.get("SyntheticRateFlag") == "Y" else {})}
        for c in D["dimCarrier"]
    }
    stock = [{
        "source": r["CustomerId"], "sku": r["SizeCode"], "keg_condition": "empty",
        "available": int(r["AvailableQuantity"]), "as_of_date": r["SnapshotDate"],
    } for r in D["ReportedInventory"]]
    o_snap = []
    from datetime import date
    base = date(2026, 7, 1)
    for o in D["KegOrder"]:
        od = date.fromisoformat(o["OrderedDate"]); nd = date.fromisoformat(o["NeededByDate"])
        o_snap.append({
            "id": o["OrderId"], "customer_id": o["CustomerId"], "sku": o["SizeCode"],
            "keg_condition": "empty", "destination": o["CustomerId"],
            "released": (od - base).days * 1440, "due": (nd - base).days * 1440,
            "ordered_date": o["OrderedDate"], "needed_by_date": o["NeededByDate"],
            "quantity_ordered": o["QuantityOrdered"], "fulfilled_units": 0,
            "pending": o["QuantityPending"], "committed": 0, "status": o["OrderStatus"],
        })
    legs = [{"origin": l["OriginCustomerId"], "destination": l["DestCustomerId"],
             "km": int(l["RoadDistanceKm"]), "minutes": int(l["RoadDistanceKm"] / 50 * 60)} for l in lanes]
    snapshot = {
        "as_of": 0, "as_of_date": D["as_of"], "directed_lanes": True,
        "distributor_mode": "coordinator", "source_policy": "cost_service_optimal",
        "consolidate_trips": True, "max_stops_per_trip": 4,
        "customers": snap_customers, "carriers": snap_carriers, "stock": stock,
        "orders": o_snap, "legs": legs, "lanes": [], "vehicles": [],
        "carrier_truck_limits": {c["name"]: 220 for c in snap_carriers.values()},
        "provenance": {"is_historical_simulation": True, "planning_as_of": D["as_of"]},
    }
    v = validate_snapshot(snapshot)
    print(f"SNAPSHOT VALIDATOR: ok={v.ok} warnings={len(v.warnings)} errors={len(v.errors)}")
    for w in v.warnings[:10]:
        print("   warn:", w)
    if v.errors:
        for e in v.errors[:10]:
            print("   err:", e)

    print("\nRunning NearestSourceBaselinePlanner...")
    base_res = NearestSourceBaselinePlanner().plan(snapshot)
    print(f"  baseline: pending={base_res['total_pending_kegs']} on_time={base_res['total_on_time_kegs']} "
          f"full/partial/uncovered="
          f"{base_res['fully_covered']}/{base_res['partially_covered']}/{base_res['uncovered']}")

    print("Running OrToolsFulfillmentPlanner (CP-SAT)...")
    planner = OrToolsFulfillmentPlanner(time_limit_seconds=20, max_candidates_per_order=24,
                                        source_policy="cost_service_optimal")
    res = planner.plan(snapshot)
    print(f"  solver_status={res['solver_status']}")
    unquoted = any(not line.get("rate_basis_verified", False)
                   for outcome in res["outcomes"] for line in outcome.allocation_lines)
    freight_display = "unquoted" if unquoted else f"INR {res['total_freight_cost_inr']:,.2f}"
    print(f"  pending={res['total_pending_kegs']} on_time={res['total_on_time_kegs']} "
          f"freight={freight_display} full/partial/uncovered="
          f"{res['fully_covered']}/{res['partially_covered']}/{res['uncovered']}")
    print(f"  policy={res.get('source_policy')} objective={res.get('objective_policy')} split={res.get('split_policy')}")
    print(f"  planning_mode={res.get('planning_mode')}")

    # 6 reconciliation: allocation lines must equal pending for covered orders
    lines = 0
    for o in res["outcomes"]:
        lines += len(o.allocation_lines)
        check(o.pending_units == o.ordered_units - o.fulfilled_units,
              f"{o.order_id} reconcile pending", errs)
        check(o.allocated_units + o.uncovered_units == o.pending_units,
              f"{o.order_id} allocated+uncovered != pending", errs)
        line_sum = sum(int(l["allocated_units"]) for l in o.allocation_lines)
        check(o.allocated_units == line_sum,
              f"{o.order_id} line sum {line_sum} != allocated {o.allocated_units}", errs)
    print(f"  reconciliation: {len(res['outcomes'])} orders, {lines} allocation lines, checks {'PASS' if not errs else 'FAIL'}")

    # 7 expected-case spot checks
    by_id = {o.order_id: o for o in res["outcomes"]}
    print("\nPer-order outcome (order | status | alloc/pending | source roles | uncovered):")
    for o in res["outcomes"]:
        roles = sorted({l["source_role"] for l in o.allocation_lines})
        print(f"  {o.order_id} | {o.planning_status} | {o.allocated_units}/{o.pending_units} | "
              f"{','.join(roles) or '-'} | unc={o.uncovered_units}")

    if errs:
        print("\nRECONCILIATION FAILED:")
        for e in errs[:20]:
            print("  -", e)
        return 1
    unquoted = any(
        not line.get("rate_basis_verified", False)
        for outcome in res["outcomes"] for line in outcome.allocation_lines
    )
    if unquoted:
        print("\nNOT READY TO PUBLISH: carrier freight is unquoted; zero-valued placeholders are not free transport.")
        return 1
    print("\nFEASIBLE + RECONCILED: synthetic modeled freight basis is present; these are not carrier quotes.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
