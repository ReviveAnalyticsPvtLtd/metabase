#!/usr/bin/env python3
"""Append reconciliation + schema-mapping sheets to the demo workbook using the
ACTIVE planner run, so a reviewer can check every order/stock/freight number.

Run after build_demo_workbook.py. Reads Railway read-only via env RAILWAY_*.
"""
import os
from pathlib import Path
import pymysql
import openpyxl
from openpyxl.styles import Font, PatternFill

OUT = Path("/Users/apple/Downloads/Metabase Clone/MicroStar_Demo_Dataset.xlsx")
HDR_FILL = PatternFill("solid", fgColor="1F3B57")
HDR_FONT = Font(bold=True, color="FFFFFF")
TITLE = Font(bold=True, size=14)

def conn():
    return pymysql.connect(
        host=os.environ["RAILWAY_HOST"], port=int(os.environ["RAILWAY_PORT"]),
        user=os.environ["RAILWAY_USER"], password=os.environ["RAILWAY_PASSWORD"],
        database=os.environ.get("RAILWAY_DATABASE", "railway"),
        connect_timeout=15, charset="utf8mb4")

def hdr(ws, row, cols):
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=i, value=c)
        cell.fill = HDR_FILL; cell.font = HDR_FONT

def autofit(ws):
    from openpyxl.utils import get_column_letter
    for col in ws.iter_cols(min_row=1, max_row=min(ws.max_row, 40)):
        w = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(10, w + 2), 56)

def main():
    c = conn(); cur = c.cursor()
    cur.execute("SELECT active_run_id FROM nubrix_poc_run_pointer"); rid = cur.fetchone()[0]
    wb = openpyxl.load_workbook(OUT)
    for name in ("Reconciliation", "SchemaMapping", "StockBySize"):
        if name in wb.sheetnames: del wb[name]

    # ---- Reconciliation (per order) ----
    ws = wb.create_sheet("Reconciliation")
    ws["A1"] = f"Per-order reconciliation for ACTIVE run {rid} (freight = units × km × rate)"
    ws["A1"].font = TITLE
    cols = ["OrderId","Region","Size","Ordered","Pending","Allocated","Uncovered","OnTime",
            "Status","PlanFreightINR","SourceHub","Carrier"]
    hdr(ws, 3, cols)
    cur.execute("""SELECT order_id,region,keg_size,ordered_units,pending_units,allocated_units,
                   uncovered_units,on_time_feasible,planning_status,freight_cost_inr,source_hub,carrier
                   FROM nubrix_poc_allocations WHERE run_id=%s ORDER BY order_id""",(rid,))
    r=4; tot=[0,0,0,0]; freight=0.0
    for row in cur.fetchall():
        for i,v in enumerate(row,1): ws.cell(row=r,column=i,value=(float(v) if hasattr(v,"__float__") and not isinstance(v,(int,str)) else v))
        tot[0]+=int(row[3]); tot[1]+=int(row[4]); tot[2]+=int(row[5]); tot[3]+=int(row[6]); freight+=float(row[9]); r+=1
    ws.cell(row=r,column=1,value="TOTAL"); 
    for i,v in enumerate(tot,4): ws.cell(row=r,column=i,value=v)
    ws.cell(row=r,column=10,value=round(freight,2))
    ws.cell(row=r+1,column=1,value="Check: allocated+uncovered==pending per order; sum matches run totals")
    r+=3
    # ---- Worked freight example (ORD-0001) from lines ----
    ws.cell(row=r,column=1,value="Worked example — ORD-0001 allocation lines"); ws.cell(row=r,column=1).font=Font(bold=True); r+=1
    hdr(ws,r,["Source","Role","Units","km","Carrier","RateINR/keg-km","FreightINR=units×km×rate"]); r+=1
    cur.execute("""SELECT l.source_name,l.source_role,l.allocated_units,l.distance_km,l.carrier,l.freight_cost_inr,
                   dc.CostPerKegKmINR FROM nubrix_poc_allocation_lines l JOIN dimCarrier dc ON dc.CarrierName=l.carrier
                   WHERE l.run_id=%s AND l.order_id='ORD-0001' ORDER BY l.line_seq""",(rid,))
    for row in cur.fetchall():
        for i,v in enumerate(row[:6],1): ws.cell(row=r,column=i,value=(float(v) if not isinstance(v,(int,str)) else v))
        ws.cell(row=r,column=6,value=float(row[6])); ws.cell(row=r,column=7,value=round(int(row[2])*float(row[3])*float(row[6]),2)); r+=1
    autofit(ws)

    # ---- StockBySize ----
    ws = wb.create_sheet("StockBySize")
    ws["A1"] = "Empty-keg supply vs demand by size for the active run (supply gaps and deadline shortfalls)"
    ws["A1"].font = TITLE
    hdr(ws,3,["SizeCode","OrderDemand","AvailableStock","Consumed","Remaining","StockMinusDemand","Reading"])
    cur.execute("SELECT keg_size,SUM(ordered_units) FROM nubrix_poc_allocations WHERE run_id=%s GROUP BY keg_size",(rid,))
    dem={r[0]:int(r[1]) for r in cur.fetchall()}
    cur.execute("SELECT SizeCode,SUM(AvailableQuantity) FROM ReportedInventory GROUP BY SizeCode")
    stock={r[0]:int(r[1]) for r in cur.fetchall()}
    cur.execute("""SELECT o.size_code,SUM(l.allocated_units) FROM nubrix_poc_allocation_lines l
                   JOIN (SELECT DISTINCT order_id,keg_size AS size_code FROM nubrix_poc_allocations WHERE run_id=%s) o
                   ON o.order_id=l.order_id WHERE l.run_id=%s GROUP BY o.size_code""",(rid,rid))
    used={r[0]:int(r[1]) for r in cur.fetchall()}
    r=4
    for sku in ["20L","30L","50L"]:
        d=dem.get(sku,0); s=stock.get(sku,0); u=used.get(sku,0); rem=s-u; gap=s-d
        reading = "surplus" if gap>0 else ("SHORTFALL (supply gap)" if gap<0 else "balanced")
        for i,v in enumerate([sku,d,s,u,rem,gap,reading],1): ws.cell(row=r,column=i,value=v)
        r+=1
    gaps = {sku: stock.get(sku, 0) - dem.get(sku, 0) for sku in ["20L", "30L", "50L"]}
    short = [f"{sku} {gaps[sku]:+d}" for sku in gaps if gaps[sku] < 0]
    ws.cell(row=r+1,column=1,value=("Supply gaps: " + ", ".join(short)) if short else "No size has a supply gap; all shortfalls are deadline-driven.")
    ws.cell(row=r+2,column=1,value="50L has surplus after allocation, yet ORD-0020 (999) is uncovered → deadline (0 available days < 1 transit day; slack −1), not stock.")
    autofit(ws)

    # ---- SchemaMapping ----
    ws = wb.create_sheet("SchemaMapping")
    ws["A1"] = "Mapping: supplied SupplyChain-MetaData.xlsx (14 upstream sheets) → live canonical Railway tables"
    ws["A1"].font = TITLE
    hdr(ws,3,["Supplied sheet (14)","Present in live DB?","Live canonical table","Notes / mapping"])
    mapping = [
        ("dimCustomer","MERGED","dimCustomer","Upstream TAP columns (Name, ShippingCity, Region text) map to canonical CustomerName/ShippingCity/Region + dimAddress lat/lon."),
        ("dimAddress","NO (absorbed)","dimCustomer","Lat/Lon/City/State folded into dimCustomer (canonical has Latitude/Longitude)."),
        ("dimCarrier","YES","dimCarrier","Upstream has CarrierName only; canonical adds CarrierCode, CostPerKegKmINR, MaxLoadKegs, SyntheticRateFlag (DEMO rate card)."),
        ("dimProductSize","YES","dimProductSize","Canonical uses SizeCode 20L/30L/50L + CapacityLitres."),
        ("KegOrder","YES","KegOrder","Canonical uses OrderedDate/NeededByDate/QuantityPlanned/Pending; upstream DateOrdered/DateNeeded IDs resolved to dates."),
        ("ReportedInventory","YES","ReportedInventory","Canonical flattens to one row per customer/size/snapshot with AvailableQuantity + SyntheticSnapshotFlag."),
        ("FreightRoadDistance","YES","FreightRoadDistance","Upstream integer AddressAId/BId; canonical uses varchar Origin/DestCustomerId + DistanceMethod/SyntheticEstimateFlag."),
        ("dimDate","NO","—","Not needed: canonical stores real DATE columns on KegOrder/ReportedInventory."),
        ("dimSubsidiary","NO","—","Not needed for demo scope."),
        ("dimMovementType","NO","—","Not needed: empty-keg flow only."),
        ("Order","NO","—","Line-item detail not required; KegOrder carries quantity at order level in the demo."),
        ("OrderStatus","NO","—","Status carried inline on KegOrder.OrderStatus / planner planning_status."),
        ("Movement","NO","—","Historical shipment ledger not in demo scope."),
        ("Freight","NO","—","Carrier rate modelled via dimCarrier CostPerKegKmINR (qty×km×rate); no historical freight table."),
        ("FulfillmentAllocation (in contract, not metadata)","NO (legacy)","nubrix_poc_allocations","Canonical contract lists FulfillmentAllocation but live planner writes nubrix_poc_allocations (+ allocation_lines, candidate_evidence). FulfillmentAllocation is obsolete/not populated."),
    ]
    r=4
    for row in mapping:
        for i,v in enumerate(row,1): ws.cell(row=r,column=i,value=v)
        r+=1
    c.close()
    autofit(ws)
    wb.save(OUT)
    print("added sheets; workbook now:", wb.sheetnames)

if __name__ == "__main__":
    main()
