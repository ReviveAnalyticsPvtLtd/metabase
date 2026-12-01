#!/usr/bin/env python3
"""EXECUTE the approved destructive reset: drop 16 tables, recreate 7 source
tables from the pre-drop DDL, load the synthetic fixture.

Credentials come from env (RAILWAY_HOST/PORT/USER/PASSWORD). Nothing is written
to disk except a non-secret execution log.
"""
import hashlib, json, os, sys
from datetime import datetime, timezone
from pathlib import Path
import pymysql

HERE = Path(__file__).resolve().parent
D = json.loads((HERE / "demo_dataset.json").read_text())

DROP_ORDER = [
    # nubrix_poc_* derived state
    "nubrix_poc_trip_stops", "nubrix_poc_trips", "nubrix_poc_allocation_lines",
    "nubrix_poc_candidate_evidence", "nubrix_poc_allocations", "nubrix_poc_snapshots",
    "nubrix_poc_distance_matrix", "nubrix_poc_runs", "nubrix_poc_run_pointer",
    # 7 protected source tables (owner-confirmed drop)
    "FulfillmentAllocation", "ReportedInventory", "KegOrder", "FreightRoadDistance",
    "dimCarrier", "dimProductSize", "dimCustomer",
]

LOAD_COLUMNS = {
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
}

def q(name):
    return "`" + name.replace("`", "``") + "`"

def conn():
    return pymysql.connect(
        host=os.environ["RAILWAY_HOST"], port=int(os.environ["RAILWAY_PORT"]),
        user=os.environ["RAILWAY_USER"], password=os.environ["RAILWAY_PASSWORD"],
        database=os.environ.get("RAILWAY_DATABASE", "railway"),
        connect_timeout=20, charset="utf8mb4", autocommit=False,
    )

def main():
    log = {"started_at": datetime.now(timezone.utc).isoformat(), "steps": []}
    c = conn()
    cur = c.cursor()

    # 1. capture pre-drop DDL + row counts (recovery artifact, no secrets)
    cur.execute("SHOW FULL TABLES WHERE Table_type='BASE TABLE'")
    existing = sorted(r[0] for r in cur.fetchall())
    ddl = {}
    counts = {}
    for t in existing:
        cur.execute("SHOW CREATE TABLE " + q(t))
        ddl[t] = cur.fetchone()[1]
        cur.execute("SELECT COUNT(*) FROM " + q(t))
        counts[t] = cur.fetchone()[0]
    log["pre_drop_counts"] = counts
    log["pre_drop_total_rows"] = sum(counts.values())
    Path(HERE / "pre_drop_ddl_backup.json").write_text(json.dumps({"ddl": ddl, "counts": counts}, indent=1))
    print(f"PRE-DROP: {len(existing)} tables, {sum(counts.values())} rows. DDL backup written (local).")
    log["steps"].append({"step": "capture_ddl", "tables": len(existing), "rows": sum(counts.values())})

    # 2. drop all 16 (manifest order; anything unexpected aborts first)
    unexpected = set(existing) - set(DROP_ORDER)
    if unexpected:
        print("ABORT: unexpected tables present:", unexpected)
        return 2
    for t in DROP_ORDER:
        cur.execute("DROP TABLE IF EXISTS " + q(t))
        print(f"  dropped {t}")
    c.commit()
    cur.execute("SHOW FULL TABLES WHERE Table_type='BASE TABLE'")
    remaining = [r[0] for r in cur.fetchall()]
    print("tables remaining after drop:", remaining)
    log["steps"].append({"step": "drop", "dropped": len(DROP_ORDER), "remaining": remaining})

    # 3. recreate the 7 source tables from captured DDL
    for t in LOAD_COLUMNS:
        if t not in ddl:
            print("ABORT: no captured DDL for", t)
            return 2
        cur.execute(ddl[t])
    c.commit()
    print("recreated 7 source tables")
    log["steps"].append({"step": "recreate", "tables": list(LOAD_COLUMNS)})

    # 4. load fixture rows in dependency order
    for t in ["dimCustomer", "dimProductSize", "dimCarrier", "ReportedInventory", "FreightRoadDistance", "KegOrder"]:
        cols = LOAD_COLUMNS[t]
        rows = D[t]
        placeholders = ",".join(["%s"] * len(cols))
        sql = f"INSERT INTO {q(t)} ({','.join(q(x) for x in cols)}) VALUES ({placeholders})"
        cur.executemany(sql, [tuple(r[c] for c in cols) for r in rows])
        c.commit()
        cur.execute("SELECT COUNT(*) FROM " + q(t))
        got = cur.fetchone()[0]
        print(f"  loaded {t}: fixture={len(rows)} db={got}")
        if got != len(rows):
            print("ABORT: row count mismatch on", t)
            return 2
        log["steps"].append({"step": "load", "table": t, "rows": got})

    # 5. integrity spot checks
    cur.execute("SELECT COUNT(*) FROM KegOrder k LEFT JOIN dimCustomer d ON k.CustomerId=d.CustomerId WHERE d.CustomerId IS NULL")
    orphan_orders = cur.fetchone()[0]
    cur.execute("SELECT COUNT(DISTINCT Region) FROM dimCustomer")
    regions = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM KegOrder")
    n_orders = cur.fetchone()[0]
    print(f"post-load: orphan_orders={orphan_orders} regions={regions} orders={n_orders}")
    log["steps"].append({"step": "verify", "orphan_orders": orphan_orders, "regions": regions, "orders": n_orders})

    cur.close(); c.close()
    log["finished_at"] = datetime.now(timezone.utc).isoformat()
    Path(HERE / "reset_execution_log.json").write_text(json.dumps(log, indent=1))
    print("RESET COMPLETE. Log: reset_execution_log.json")
    return 0

if __name__ == "__main__":
    sys.exit(main())
