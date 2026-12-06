"""Explainable Keg Demand & Fulfillment Optimization Engine for MicroStar Logistics.

Provides:
1. OrToolsFulfillmentPlanner: Multi-objective CP-SAT solver prioritizing earliest due
   deadlines, maximizing on-time covered kegs, and minimizing total freight.
2. NearestSourceBaselinePlanner: Deterministic greedy benchmark comparing against CP-SAT.
3. Independent Post-Solve Invariant Validator: Verifies conservation laws and fails closed.
4. Structured Candidate Evidence & Explanation Engine: Generates human-readable and audit-proof
   explanations for every allocated, partially covered, or rejected order.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import math
from typing import Any, Dict, List, Optional, Set, Tuple

from ortools.sat.python import cp_model

from domain_contract import (
    PAISE_PER_INR,
    SPEED_KM_PER_DAY,
    calculate_freight_cost_inr,
    compute_transit_days,
    evaluate_deadline_feasibility,
)
from trip_consolidator import consolidate_trips_cpsat, validate_consolidated_trips


@dataclass
class CandidateOption:
    candidate_id: int
    order_id: str
    source_customer_id: str
    source_name: str
    distributor_id: str
    distributor_name: str
    destination_customer_id: str
    destination_name: str
    sku: str
    keg_condition: str
    quantity: int
    distance_km: int
    transit_days: int
    carrier_id: str
    carrier_name: str
    cost_per_keg_km: float
    freight_cost_inr: float
    freight_paise: int
    is_feasible: bool
    slack_days: int
    rejection_reason: Optional[str] = None
    vehicle_id: Optional[str] = None
    trip_start: int = 0
    trip_end: int = 0
    distributor_mode: str = "coordinator"
    selected_candidate_id: Optional[int] = None
    decision_stage: str = "UNALLOCATED"
    omitted_candidates_count: int = 0
    omitted_reason: Optional[str] = None
    trip_id: Optional[str] = None
    stop_sequence: Optional[int] = None
    allocation_lines: List[Dict[str, Any]] = field(default_factory=list)
    route_legs: List[Tuple[str, str, int]] = field(default_factory=list)
    trip_capacity: int = 0
    per_trip_capacity_verified: bool = False
    rate_basis_verified: bool = False


@dataclass
class PlannerOutcome:
    order_id: str
    destination_customer_id: str
    destination_brewer: str
    region: str
    customer_type: str
    keg_size: str
    ordered_date: str
    needed_by: str
    ordered_units: int
    fulfilled_units: int
    pending_units: int
    allocated_units: int
    proposed_on_time_units: int
    uncovered_units: int
    source_hub: str
    source_customer_id: Optional[str]
    distributor: str
    distributor_customer_id: Optional[str]
    carrier: str
    distance_km: int
    freight_cost_inr: float
    transit_days: int
    on_time_feasible: str
    planning_status: str
    explanation: str
    evidence: List[Dict[str, Any]] = field(default_factory=list)
    vehicle_id: Optional[str] = None
    trip_start: int = 0
    trip_end: int = 0
    distributor_mode: str = "coordinator"
    selected_candidate_id: Optional[int] = None
    decision_stage: str = "UNALLOCATED"
    omitted_candidates_count: int = 0
    omitted_reason: Optional[str] = None
    trip_id: Optional[str] = None
    stop_sequence: Optional[int] = None
    allocation_lines: List[Dict[str, Any]] = field(default_factory=list)
    transport_disclosure: Optional[str] = None


class InvariantValidationError(Exception):
    """Raised when post-solve validation fails."""
    pass


def _parse_date(val: Any) -> Optional[date]:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, str) and val.strip():
        return datetime.strptime(val.strip()[:10], "%Y-%m-%d").date()
    return None


def _resolve_lane_km(
    distance_map: Dict[Tuple[str, str], int],
    orig: str,
    dest: str,
    directed_lanes: bool = False,
) -> Optional[int]:
    if orig == dest:
        return 0
    if (orig, dest) in distance_map:
        return distance_map[(orig, dest)]
    if not directed_lanes and (dest, orig) in distance_map:
        return distance_map[(dest, orig)]
    return None


def _resolve_route_legs(
    distance_map: Dict[Tuple[str, str], int],
    src_id: str,
    coord_dist_id: str,
    dest_id: str,
    distributor_mode: str = "coordinator",
    directed_lanes: bool = False,
) -> Optional[Tuple[int, List[Tuple[str, str, int]]]]:
    if distributor_mode == "physical_stop" and coord_dist_id not in (src_id, dest_id):
        km1 = _resolve_lane_km(distance_map, src_id, coord_dist_id, directed_lanes=directed_lanes)
        km2 = _resolve_lane_km(distance_map, coord_dist_id, dest_id, directed_lanes=directed_lanes)
        if km1 is None or km2 is None:
            return None
        return km1 + km2, [(src_id, coord_dist_id, km1), (coord_dist_id, dest_id, km2)]
    km = _resolve_lane_km(distance_map, src_id, dest_id, directed_lanes=directed_lanes)
    if km is None:
        return None
    return km, [(src_id, dest_id, km)]


CARRIER_ARRANGED_ID = "CARRIER-ARRANGED"
CARRIER_ARRANGED_NAME = "Carrier-arranged transport"


def _basis_is(value: Any, *expected: str) -> bool:
    normalized = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return normalized in expected


def _has_verified_per_trip_capacity(carrier: Dict[str, Any]) -> bool:
    """A load number is usable only when its per-trip meaning is explicit."""
    try:
        max_load = int(carrier.get("max_load", 0) or 0)
    except (TypeError, ValueError):
        return False
    return max_load > 0 and (
        bool(carrier.get("per_trip_capacity_verified"))
        or _basis_is(carrier.get("capacity_basis"), "per_trip", "per_vehicle_trip")
    )


def _has_verified_per_keg_km_rate(carrier: Dict[str, Any]) -> bool:
    """A rate participates in freight minimisation only with an explicit unit basis."""
    try:
        rate = float(carrier.get("rate_inr", 0) or 0)
    except (TypeError, ValueError):
        return False
    return rate >= 0 and (
        bool(carrier.get("per_keg_km_rate_verified"))
        or _basis_is(carrier.get("rate_basis"), "per_keg_km", "inr_per_keg_km")
    )


def _verified_rate_value(rate_record: Any) -> Optional[float]:
    """Return an explicitly unit-verified regional rate, never a bare number.

    A carrier-wide quote does not verify the unit or applicability of an override
    for one region. Regional quotes must therefore carry their own per-keg-km
    attestation. Older scalar regional-rate maps are intentionally ignored.
    """
    if not isinstance(rate_record, dict):
        return None
    try:
        rate = float(rate_record.get("rate_inr", 0) or 0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(rate) or rate < 0:
        return None
    if (
        bool(rate_record.get("per_keg_km_rate_verified"))
        or _basis_is(rate_record.get("rate_basis"), "per_keg_km", "inr_per_keg_km")
    ):
        return rate
    return None


def _verified_regional_rate_inr(
    carrier: Dict[str, Any],
    region: str,
    snapshot: Dict[str, Any],
) -> Optional[float]:
    """Resolve only a self-describing, verified regional carrier quote.

    Supports carrier-local maps (``rate_by_region[region]``) and the legacy
    snapshot-wide map (``carrier_rates_by_region[region][carrier name/id]``),
    but rejects a scalar value from either shape because it has no rate basis.
    """
    carrier_rates = carrier.get("rate_by_region")
    if isinstance(carrier_rates, dict):
        rate = _verified_rate_value(carrier_rates.get(region))
        if rate is not None:
            return rate

    all_regional_rates = snapshot.get("carrier_rates_by_region")
    if isinstance(all_regional_rates, dict):
        by_carrier = all_regional_rates.get(region)
        if isinstance(by_carrier, dict):
            for key in (carrier.get("id"), carrier.get("name")):
                if key in by_carrier:
                    rate = _verified_rate_value(by_carrier[key])
                    if rate is not None:
                        return rate
    return None


def _carrier_transport_disclosure(capacity_verified: bool, rate_verified: bool) -> Optional[str]:
    missing = []
    if not capacity_verified:
        missing.append("per-trip capacity")
    if not rate_verified:
        missing.append("INR-per-keg-km rate basis")
    if not missing:
        return None
    return "Carrier arranges transport; " + " and ".join(missing) + " is unverified."


class OrToolsFulfillmentPlanner:
    """Enterprise-grade, order-driven CP-SAT fulfillment optimizer."""

    def __init__(
        self,
        time_limit_seconds: int = 15,
        max_candidates_per_order: int = 20,
        source_policy: str = "cost_service_optimal",
        default_truck_capacity: Optional[int] = None,
    ):
        self.time_limit_seconds = time_limit_seconds
        self.max_candidates_per_order = max_candidates_per_order
        self.source_policy = source_policy
        # Kept only for caller compatibility. Capacity must come from an explicit,
        # carrier-confirmed per-trip basis; this legacy value is never used to plan.
        self.default_truck_capacity = default_truck_capacity

    def plan(self, snapshot: Dict[str, Any]) -> Dict[str, Any]:
        """Execute complete optimization workflow with candidate generation, CP-SAT solve, and validation."""
        orders = snapshot["orders"]
        stock_list = snapshot["stock"]
        customers = snapshot.get("customers", {})
        carriers = snapshot.get("carriers", {})
        distances = snapshot.get("legs", []) or snapshot.get("distances", [])

        # Build lookup tables
        stock_by_source_sku = defaultdict(int)
        stock_condition_by_source_sku = defaultdict(set)
        stock_by_source_sku_condition = defaultdict(int)
        for s in stock_list:
            condition = str(s.get("keg_condition", s.get("condition", "empty"))).strip().lower() or "empty"
            stock_by_source_sku[(s["source"], s["sku"])] += int(s["available"])
            stock_condition_by_source_sku[(s["source"], s["sku"])].add(condition)
            stock_by_source_sku_condition[(s["source"], s["sku"], condition)] += int(s["available"])

        # Build distance map (orig, dest) -> km
        distance_map = {}
        for leg in distances:
            orig = leg.get("origin") or leg.get("OriginCustomerId")
            dest = leg.get("destination") or leg.get("DestCustomerId")
            km = leg.get("km") if "km" in leg else leg.get("RoadDistanceKm", 0)
            if orig and dest:
                distance_map[(orig, dest)] = int(km)

        # Planning policy flags
        as_of_d = _parse_date(snapshot.get("as_of_date"))
        directed_lanes = bool(snapshot.get("directed_lanes", False))
        distributor_mode = str(snapshot.get("distributor_mode", "coordinator"))
        handling_days = int(snapshot.get("distributor_handling_days", 0) or 0)
        source_policy = str(snapshot.get("source_policy", self.source_policy) or "cost_service_optimal")
        vehicles = list(snapshot.get("vehicles") or [])
        # Fulfillment is mandatory, so partial allocation across eligible sources is the default
        # and stays enabled when a dedicated fleet is modelled: a vehicle interval is optional on
        # the candidate's boolean, so a partial quantity does not break non-overlap. It is off only
        # for the `unrestricted_nearest` benchmark, which is defined as nearest-single-source so its
        # numbers stay comparable to earlier runs. Previously a greedy post-solve pass covered the
        # remainder, which silently overrode the solver objective.
        split_default = source_policy != "unrestricted_nearest"
        allow_order_splits = bool(snapshot.get("allow_order_splits", split_default))
        consolidate_trips = bool(snapshot.get("consolidate_trips", False))
        carrier_truck_limits = dict(snapshot.get("carrier_truck_limits") or {})
        # A per-line trip ceiling is not a valid bound when consolidation is enabled:
        # two partial lines can share one dispatch. In that mode phase 1 applies only
        # the necessary carrier-wide keg ceiling; the trip set-partitioning model owns
        # the exact dispatch count. If it cannot construct a capped trip plan, it fails
        # closed rather than publishing the unconsolidated allocation.
        dispatch_caps_deferred_to_consolidation = bool(consolidate_trips and carrier_truck_limits)
        phase1_truck_limits = carrier_truck_limits
        base_date = date(2026, 7, 1)

        # Build distributor list by region
        distributors_by_region = defaultdict(list)
        for cid, cust in customers.items():
            if cust.get("type") == "Distributor":
                distributors_by_region[cust.get("region", "West")].append(cid)

        # 1. Candidate Generation
        all_candidates: List[CandidateOption] = []
        candidates_by_order: Dict[str, List[CandidateOption]] = defaultdict(list)
        evidence_by_order: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        order_urgency: Dict[str, int] = {}
        candidates_truncated = False
        omitted_by_order: Dict[str, int] = {}

        # Compute earliest valid needed_by date for true due-date prioritization
        valid_needed_dates = []
        for order in orders:
            nb = _parse_date(order.get("needed_by_date"))
            if nb:
                valid_needed_dates.append(nb)
        min_needed_by = min(valid_needed_dates) if valid_needed_dates else date(2026, 7, 1)

        candidate_counter = 0
        for order in orders:
            oid = order["id"]
            dest_id = order["customer_id"]
            sku = order["sku"]
            keg_condition = str(order.get("keg_condition", order.get("condition", "empty"))).strip().lower() or "empty"
            pending_qty = order["pending"]
            needed_by_str = order.get("needed_by_date")
            ordered_str = order.get("ordered_date")

            if not needed_by_str or not ordered_str or pending_qty <= 0:
                continue

            needed_by_d = _parse_date(needed_by_str)
            ordered_d = _parse_date(ordered_str)
            if not needed_by_d or not ordered_d:
                continue
            dispatch_start = max(ordered_d, as_of_d) if as_of_d else ordered_d

            days_out = max(0, (needed_by_d - min_needed_by).days)
            order_urgency[oid] = max(1, 1000 - min(days_out, 999))
            dest_cust = customers.get(dest_id, {})
            dest_region = dest_cust.get("region", "West")
            dest_name = dest_cust.get("name", dest_id)

            if needed_by_d < dispatch_start:
                evidence_by_order[oid].append({
                    "reason": "overdue",
                    "details": f"Needed-by date {needed_by_d} is earlier than dispatch start {dispatch_start}",
                })
                continue

            # Identify candidate sources holding this SKU and enforce source eligibility policy
            all_stock_sources = [
                (src_id, stock_by_source_sku_condition[(src_id, s_sku, keg_condition)])
                for (src_id, s_sku), avail in stock_by_source_sku.items()
                if s_sku == sku
                and keg_condition in stock_condition_by_source_sku[(src_id, s_sku)]
                and stock_by_source_sku_condition[(src_id, s_sku, keg_condition)] > 0
                and src_id != dest_id
            ]

            if not all_stock_sources:
                evidence_by_order[oid].append({
                    "reason": "no_stock_for_sku",
                    "details": f"No facility currently holds available inventory for {sku}",
                })
                continue

            if source_policy == "depot_first":
                eligible_roles = {"Maintenance Facility", "Distributor"}
                eligible_sources = [
                    (src_id, avail)
                    for src_id, avail in all_stock_sources
                    if customers.get(src_id, {}).get("type") in eligible_roles
                ]
                excluded_peers = [
                    (src_id, avail)
                    for src_id, avail in all_stock_sources
                    if customers.get(src_id, {}).get("type") == "Brewer"
                ]
                # Record up to 2 nearest excluded peer Brewers in evidence for transparency
                peer_with_km = []
                for p_id, p_avail in excluded_peers:
                    p_km = _resolve_lane_km(distance_map, p_id, dest_id, directed_lanes=directed_lanes)
                    if p_km is not None:
                        peer_with_km.append((p_id, p_avail, p_km))
                peer_with_km.sort(key=lambda x: x[2])
                for p_id, p_avail, p_km in peer_with_km[:2]:
                    p_name = customers.get(p_id, {}).get("name", p_id)
                    evidence_by_order[oid].append({
                        "reason": "Not eligible under the Depot-First policy. Available only in the approved peer-transfer scenario.",
                        "reason_code": "POLICY_EXCLUDED_PEER_BREWER",
                        "source_customer_id": p_id,
                        "source": p_name,
                        "source_name": p_name,
                        "carrier_id": "CAR-NONE",
                        "carrier": "Unassigned",
                        "carrier_name": "Unassigned",
                        "distance_km": p_km,
                        "candidate_quantity": min(pending_qty, p_avail),
                        "stock_available_kegs": p_avail,
                        "is_feasible": False,
                        "details": "Peer Brewer excluded by Depot-First source eligibility constraint.",
                    })
                if not eligible_sources:
                    evidence_by_order[oid].append({
                        "reason": "policy_no_eligible_depot",
                        "details": f"No approved Maintenance Facility or Distributor holds available {sku} inventory under Depot-First policy",
                    })
                    continue
            else:
                eligible_sources = all_stock_sources

            # Find matching distributor
            dist_list = distributors_by_region.get(dest_region, [])
            coord_dist_id = dist_list[0] if dist_list else eligible_sources[0][0]
            coord_dist_name = customers.get(coord_dist_id, {}).get("name", coord_dist_id)

            sources_with_dist: List[Tuple[str, int, int, List[Tuple[str, str, int]]]] = []
            for src_id, avail_qty in eligible_sources:
                resolved = _resolve_route_legs(
                    distance_map,
                    src_id,
                    coord_dist_id,
                    dest_id,
                    distributor_mode=distributor_mode,
                    directed_lanes=directed_lanes,
                )
                if resolved is None:
                    src_name = customers.get(src_id, {}).get("name", src_id)
                    evidence_by_order[oid].append({
                        "reason": "missing_lane",
                        "reason_code": "MISSING_LANE",
                        "source_customer_id": src_id,
                        "source": src_name,
                        "source_name": src_name,
                        "distributor_customer_id": coord_dist_id,
                        "distributor_name": coord_dist_name,
                        "carrier_id": "CAR-NONE",
                        "carrier": "Unassigned",
                        "carrier_name": "Unassigned",
                        "candidate_quantity": pending_qty,
                        "stock_available_kegs": avail_qty,
                        "is_feasible": False,
                        "details": f"No verified {'directed ' if directed_lanes else ''}road distance lane for {src_id} -> {dest_id} (mode={distributor_mode})",
                    })
                else:
                    km, r_legs = resolved
                    sources_with_dist.append((src_id, avail_qty, km, r_legs))

            if not sources_with_dist:
                continue

            def _source_sort_key(item: Tuple[str, int, int, List[Tuple[str, str, int]]]) -> Tuple[int, int]:
                s_id, _, s_km, _ = item
                s_type = customers.get(s_id, {}).get("type", "")
                tier = 0 if s_type == "Maintenance Facility" else (1 if s_type == "Distributor" else 2)
                if source_policy in ("depot_first", "approved_peer_brewer", "service_first_fallback"):
                    return (tier, s_km)
                return (s_km, tier)

            sources_with_dist.sort(key=_source_sort_key)
            if source_policy == "service_first_fallback":
                per_tier = max(8, self.max_candidates_per_order // 3)
                selected_sources_for_order: List[Tuple[str, int, int, List[Tuple[str, str, int]]]] = []
                tier_counts = {0: 0, 1: 0, 2: 0}
                for item in sources_with_dist:
                    t = _source_sort_key(item)[0]
                    if tier_counts[t] < per_tier:
                        selected_sources_for_order.append(item)
                        tier_counts[t] += 1
                omitted_count = max(0, len(sources_with_dist) - len(selected_sources_for_order))
            elif source_policy == "cost_service_optimal":
                # Keep nearest sources regardless of role + ensure nearest Maint & Dist options are included
                nearest_all = sources_with_dist[:max(16, self.max_candidates_per_order - 6)]
                chosen_ids = {item[0] for item in nearest_all}
                selected_sources_for_order = list(nearest_all)
                for target_type in ("Maintenance Facility", "Distributor"):
                    added = 0
                    for item in sources_with_dist:
                        if added >= 3:
                            break
                        if customers.get(item[0], {}).get("type") == target_type and item[0] not in chosen_ids:
                            selected_sources_for_order.append(item)
                            chosen_ids.add(item[0])
                            added += 1
                omitted_count = max(0, len(sources_with_dist) - len(selected_sources_for_order))
            else:
                selected_sources_for_order = sources_with_dist[:self.max_candidates_per_order]
                omitted_count = max(0, len(sources_with_dist) - len(selected_sources_for_order))

            if omitted_count > 0:
                candidates_truncated = True
            omitted_by_order[oid] = omitted_count

            # Carrier names may be reported, but the carrier arranges transport.  Never
            # invent a truck size or a price basis when the carrier did not confirm one.
            raw_carriers = list(carriers.values()) or [{
                "id": CARRIER_ARRANGED_ID,
                "name": CARRIER_ARRANGED_NAME,
            }]

            for src_id, avail_qty, km, r_legs in selected_sources_for_order:
                src_cust = customers.get(src_id, {})
                src_name = src_cust.get("name", src_id)
                transit_days = compute_transit_days(km) + (handling_days if distributor_mode == "physical_stop" and coord_dist_id not in (src_id, dest_id) else 0)
                is_feasible, slack = evaluate_deadline_feasibility(ordered_d, needed_by_d, transit_days, as_of_date=as_of_d)
                trip_start_min = (dispatch_start - base_date).days * 1440
                trip_end_min = trip_start_min + max(1, transit_days) * 1440

                for car in raw_carriers:
                    car_id = str(car.get("id", CARRIER_ARRANGED_ID))
                    car_name = str(car.get("name", CARRIER_ARRANGED_NAME))
                    capacity_verified = _has_verified_per_trip_capacity(car)
                    rate_verified = _has_verified_per_keg_km_rate(car)
                    max_load = int(car.get("max_load", 0) or 0) if capacity_verified else 0
                    rate_inr = float(car.get("rate_inr", 0) or 0) if rate_verified else 0.0
                    transport_disclosure = _carrier_transport_disclosure(capacity_verified, rate_verified)

                    # A carrier-wide rate attestation does not automatically certify a
                    # regional override. Use a regional quote only when that entry itself
                    # records the INR-per-keg-km basis; otherwise retain the verified base
                    # quote rather than silently treating an unlabelled number as a quote.
                    if rate_verified:
                        regional_rate = _verified_regional_rate_inr(car, dest_region, snapshot)
                        if regional_rate is not None:
                            rate_inr = regional_rate

                    # With actual fleet records, vehicle windows and vehicle capacity remain
                    # valid constraints. They are distinct from an assumed carrier truck size.
                    matching_vehicles = [
                        v for v in vehicles
                        if v.get("carrier") == car_name
                        and (not snapshot.get("strict_vehicle_origin", False) or v.get("origin") in (None, src_id))
                    ] if vehicles else [None]

                    if vehicles and not matching_vehicles:
                        evidence_by_order[oid].append({
                            "reason": "vehicle_unavailable",
                            "source": src_name,
                            "carrier": car_name,
                            "details": f"No vehicle assigned to carrier {car_name} for source {src_id}",
                        })
                        continue

                    for veh in matching_vehicles:
                        veh_id = veh["id"] if veh else None
                        veh_cap = int(veh.get("capacity", 0) or 0) if veh else 0
                        if veh:
                            if veh_cap <= 0:
                                evidence_by_order[oid].append({
                                    "reason": "vehicle_capacity_unverified",
                                    "source": src_name,
                                    "carrier": car_name,
                                    "vehicle": veh_id,
                                    "details": f"Vehicle {veh_id} has no positive verified capacity",
                                })
                                continue
                            if trip_start_min < int(veh.get("free_from", 0)) or trip_end_min > int(veh.get("free_until", 10**9)):
                                evidence_by_order[oid].append({
                                    "reason": "vehicle_window_conflict",
                                    "source": src_name,
                                    "carrier": car_name,
                                    "vehicle": veh_id,
                                    "details": f"Trip [{trip_start_min}, {trip_end_min}] outside vehicle {veh_id} window",
                                })
                                continue

                        alloc_qty = min(pending_qty, avail_qty)
                        if veh is not None:
                            alloc_qty = min(alloc_qty, veh_cap)
                        elif not allow_order_splits and capacity_verified:
                            alloc_qty = min(alloc_qty, max_load)
                        if alloc_qty <= 0:
                            continue

                        freight_inr = calculate_freight_cost_inr(alloc_qty, km, rate_inr) if rate_verified else 0.0
                        freight_paise = int(round(freight_inr * PAISE_PER_INR))

                        candidate = CandidateOption(
                            candidate_id=candidate_counter,
                            order_id=oid,
                            source_customer_id=src_id,
                            source_name=src_name,
                            distributor_id=coord_dist_id,
                            distributor_name=coord_dist_name,
                            destination_customer_id=dest_id,
                            destination_name=dest_name,
                            sku=sku,
                            keg_condition=keg_condition,
                            quantity=alloc_qty,
                            distance_km=km,
                            transit_days=transit_days,
                            carrier_id=car_id,
                            carrier_name=car_name,
                            cost_per_keg_km=rate_inr,
                            freight_cost_inr=freight_inr,
                            freight_paise=freight_paise,
                            is_feasible=is_feasible,
                            slack_days=slack,
                            rejection_reason=None if is_feasible else f"Transit time ({transit_days}d) exceeds deadline slack ({slack}d)",
                            vehicle_id=veh_id,
                            trip_start=trip_start_min,
                            trip_end=trip_end_min,
                            distributor_mode=distributor_mode,
                            route_legs=r_legs,
                            trip_capacity=max_load,
                            per_trip_capacity_verified=capacity_verified,
                            rate_basis_verified=rate_verified,
                        )
                        candidate_counter += 1
                        all_candidates.append(candidate)
                        candidates_by_order[oid].append(candidate)

                        evidence_by_order[oid].append({
                            "candidate_id": candidate.candidate_id,
                            "source_customer_id": src_id,
                            "source": src_name,
                            "source_name": src_name,
                            "distributor_customer_id": coord_dist_id,
                            "distributor_name": coord_dist_name,
                            "carrier_id": car_id,
                            "carrier": car_name,
                            "carrier_name": car_name,
                            "vehicle": veh_id,
                            "candidate_quantity": alloc_qty,
                            "stock_available_kegs": avail_qty,
                            "carrier_max_load_kegs": max_load if capacity_verified else None,
                            "per_trip_capacity_verified": capacity_verified,
                            "rate_basis_verified": rate_verified,
                            "transport_disclosure": transport_disclosure,
                            "distributor_mode": distributor_mode,
                            "cost_formula": (
                                f"{alloc_qty} kegs * {km} km * INR {rate_inr:.2f}/keg-km"
                                if rate_verified else "Freight quote required; INR-per-keg-km basis is unverified."
                            ),
                            "distance_km": km,
                            "transit_days": transit_days,
                            "is_feasible": is_feasible,
                            "slack_days": slack,
                            "freight_cost_inr": freight_inr,
                            "reason_code": None if is_feasible else "DEADLINE_EXCEEDED",
                            "reason": candidate.rejection_reason,
                            "route_legs": r_legs,
                        })

        # 2. CP-SAT Integer Programming Optimization
        feasible_candidates = [c for c in all_candidates if c.is_feasible]
        model = cp_model.CpModel()
        choice_vars = {}
        qty_vars = {}
        trip_count_vars = {}
        vehicle_intervals = defaultdict(list)
        for c in feasible_candidates:
            bvar = model.NewBoolVar(f"cand_{c.candidate_id}")
            choice_vars[c.candidate_id] = bvar
            if allow_order_splits:
                qvar = model.NewIntVar(0, c.quantity, f"qty_{c.candidate_id}")
                qty_vars[c.candidate_id] = qvar
                model.Add(qvar >= bvar)
                model.Add(qvar <= c.quantity * bvar)
                if c.per_trip_capacity_verified and c.trip_capacity > 0:
                    trips = model.NewIntVar(0, math.ceil(c.quantity / c.trip_capacity), f"trips_{c.candidate_id}")
                    model.AddDivisionEquality(trips, qvar + c.trip_capacity - 1, c.trip_capacity)
                    trip_count_vars[c.candidate_id] = trips
            if c.vehicle_id is not None and c.trip_end > c.trip_start:
                vehicle_intervals[c.vehicle_id].append(
                    model.NewOptionalFixedSizeIntervalVar(
                        c.trip_start, c.trip_end - c.trip_start, bvar, f"veh_{c.candidate_id}"
                    )
                )

        # Constraint 1: Order fulfillment bounds (single-source or bounded multi-source integer splits)
        forced_assignment = snapshot.get("forced_assignment") or {}
        pending_by_order = {o["id"]: int(o["pending"]) for o in orders}
        for oid, c_list in candidates_by_order.items():
            feas_list = [c for c in c_list if c.is_feasible]
            if oid in forced_assignment:
                fa = forced_assignment[oid]
                f_src = fa.get("source_customer_id")
                f_car = fa.get("carrier")
                matching = [
                    c for c in feas_list
                    if c.source_customer_id == f_src and (not f_car or c.carrier_name == f_car)
                ]
                if not matching:
                    raise InvariantValidationError(
                        f"Forced assignment for {oid} ({f_src} via {f_car}) has no feasible candidate under active constraints."
                    )
                model.Add(sum(choice_vars[c.candidate_id] for c in matching) == 1)
                for c in feas_list:
                    if c not in matching:
                        model.Add(choice_vars[c.candidate_id] == 0)
                    elif allow_order_splits:
                        f_qty = fa.get("quantity")
                        target_q = min(c.quantity, int(f_qty)) if f_qty is not None else c.quantity
                        model.Add(qty_vars[c.candidate_id] == target_q)
            elif feas_list:
                if allow_order_splits:
                    model.Add(sum(qty_vars[c.candidate_id] for c in feas_list) <= pending_by_order[oid])
                    model.Add(sum(choice_vars[c.candidate_id] for c in feas_list) <= 3)
                else:
                    model.Add(sum(choice_vars[c.candidate_id] for c in feas_list) <= 1)
        for oid, fa in forced_assignment.items():
            if not any(c.is_feasible for c in candidates_by_order.get(oid, [])):
                raise InvariantValidationError(
                    f"Forced assignment for {oid} ({fa.get('source_customer_id')} via {fa.get('carrier')}) is infeasible."
                )

        # Constraint 2: Source stock capacity conservation
        stock_consumption = defaultdict(list)
        for c in feasible_candidates:
            term = qty_vars[c.candidate_id] if allow_order_splits else (c.quantity * choice_vars[c.candidate_id])
            stock_consumption[(c.source_customer_id, c.sku)].append(term)

        for (src_id, sku), uses in stock_consumption.items():
            max_avail = stock_by_source_sku.get((src_id, sku), 0)
            model.Add(sum(uses) <= max_avail)

        # Constraint 3: Vehicle non-overlap when vehicles are modeled
        for intervals in vehicle_intervals.values():
            model.AddNoOverlap(intervals)

        # Constraint 4: Apply dispatch limits only where a carrier supplied a
        # verified per-trip capacity. With consolidation, individual-line trip
        # counts are too restrictive: use the necessary total-keg ceiling here
        # and let the trip model enforce the actual number of dispatches.
        unmodeled_dispatch_limits = []
        if phase1_truck_limits:
            if dispatch_caps_deferred_to_consolidation:
                carrier_volumes = defaultdict(list)
                carrier_capacities = defaultdict(list)
                for c in feasible_candidates:
                    if not c.per_trip_capacity_verified or c.trip_capacity <= 0:
                        continue
                    term = qty_vars[c.candidate_id] if allow_order_splits else (c.quantity * choice_vars[c.candidate_id])
                    carrier_volumes[c.carrier_name].append(term)
                    carrier_capacities[c.carrier_name].append(c.trip_capacity)
                for car_name, max_trucks in phase1_truck_limits.items():
                    if car_name in carrier_volumes and max_trucks is not None:
                        # This is an upper bound on possible cover, not a dispatch
                        # count. The consolidation solve below validates the exact
                        # trip packing before any plan is returned.
                        model.Add(
                            sum(carrier_volumes[car_name])
                            <= int(max_trucks) * max(carrier_capacities[car_name])
                        )
                    elif max_trucks is not None:
                        unmodeled_dispatch_limits.append(str(car_name))
            else:
                carrier_dispatches = defaultdict(list)
                for c in feasible_candidates:
                    if c.per_trip_capacity_verified and c.candidate_id in trip_count_vars:
                        carrier_dispatches[c.carrier_name].append(trip_count_vars[c.candidate_id])
                for car_name, max_trucks in phase1_truck_limits.items():
                    if car_name in carrier_dispatches and max_trucks is not None:
                        model.Add(sum(carrier_dispatches[car_name]) <= int(max_trucks))
                    elif max_trucks is not None:
                        unmodeled_dispatch_limits.append(str(car_name))

        # True Staged Optimization
        if allow_order_splits:
            volume_expr = sum(qty_vars[c.candidate_id] for c in feasible_candidates)
            urgency_expr = sum(order_urgency.get(c.order_id, 1) * qty_vars[c.candidate_id] for c in feasible_candidates)
            # Use freight only when every feasible carrier option declares the
            # INR-per-keg-km basis. Unknown quotes must not be treated as zero.
            cost_terms = []
            for c in feasible_candidates:
                unit_paise = int(round(c.distance_km * c.cost_per_keg_km * PAISE_PER_INR))
                cost_terms.append(unit_paise * qty_vars[c.candidate_id])
            freight_expr = sum(cost_terms)
            brewer_expr = sum(
                qty_vars[c.candidate_id]
                for c in feasible_candidates
                if customers.get(c.source_customer_id, {}).get("type") == "Brewer"
            )
            dist_expr = sum(
                qty_vars[c.candidate_id]
                for c in feasible_candidates
                if customers.get(c.source_customer_id, {}).get("type") == "Distributor"
            )
        else:
            volume_expr = sum(c.quantity * choice_vars[c.candidate_id] for c in feasible_candidates)
            urgency_expr = sum(order_urgency.get(c.order_id, 1) * choice_vars[c.candidate_id] for c in feasible_candidates)
            brewer_expr = sum(
                c.quantity * choice_vars[c.candidate_id]
                for c in feasible_candidates
                if customers.get(c.source_customer_id, {}).get("type") == "Brewer"
            )
            dist_expr = sum(
                c.quantity * choice_vars[c.candidate_id]
                for c in feasible_candidates
                if customers.get(c.source_customer_id, {}).get("type") == "Distributor"
            )
            freight_expr = sum(c.freight_paise * choice_vars[c.candidate_id] for c in feasible_candidates)

        freight_basis_complete = all(c.rate_basis_verified for c in feasible_candidates)
        transport_disclosures = []
        if not freight_basis_complete and feasible_candidates:
            transport_disclosures.append(
                "Freight minimisation was skipped because at least one feasible carrier lacks a verified INR-per-keg-km rate basis."
            )
        if unmodeled_dispatch_limits:
            transport_disclosures.append(
                "Dispatch limits were not modelled for " + ", ".join(sorted(set(unmodeled_dispatch_limits)))
                + " because no verified per-trip capacity was supplied."
            )
        if dispatch_caps_deferred_to_consolidation:
            transport_disclosures.append(
                "Dispatch limits are enforced by the trip-consolidation solve; allocation-stage uses only the "
                "carrier-wide capacity ceiling because per-line caps would understate coverable demand when lines share a dispatch."
            )

        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 4

        def _solve_stage(obj_expr, maximize: bool, budget_sec: float, prev_vals: Optional[Dict[str, Dict[int, int]]]) -> int:
            if prev_vals:
                model.ClearHints()
                for cid_var, val in prev_vals.get("b", {}).items():
                    model.AddHint(choice_vars[cid_var], val)
                for cid_var, val in prev_vals.get("q", {}).items():
                    model.AddHint(qty_vars[cid_var], val)
            if maximize:
                model.Maximize(obj_expr)
            else:
                model.Minimize(obj_expr)
            solver.parameters.max_time_in_seconds = max(1.0, budget_sec)
            return solver.Solve(model)

        def _capture_solution() -> Dict[str, Dict[int, int]]:
            out = {"b": {c.candidate_id: solver.Value(choice_vars[c.candidate_id]) for c in feasible_candidates}, "q": {}}
            if allow_order_splits:
                out["q"] = {c.candidate_id: solver.Value(qty_vars[c.candidate_id]) for c in feasible_candidates}
            return out

        prev_solution: Optional[Dict[str, Dict[int, int]]] = None
        total_budget = max(4.0, float(self.time_limit_seconds))
        status = cp_model.OPTIMAL
        all_stages_optimal = True
        use_prev_fallback = False
        # Tracks whether the freight stage reached optimality. When it did not, a cheaper
        # feasible candidate losing is a search limitation, not a business decision, and the
        # persisted evidence must say so.
        freight_stage_optimal = True

        if feasible_candidates:
            # Stage 1: Maximize on-time keg quantity. This is the primary objective for
            # every policy: coverage can never be traded for freight, urgency or source role.
            status = _solve_stage(volume_expr, True, total_budget * 0.25, prev_solution)
            if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                raise InvariantValidationError(
                    f"CP-SAT solver failed closed at Stage 1 with status {solver.StatusName(status)} (status_code={status})"
                )
            if status != cp_model.OPTIMAL:
                all_stages_optimal = False
            opt_vol = int(round(solver.ObjectiveValue()))
            prev_solution = _capture_solution()
            model.Add(volume_expr >= opt_vol)

            if source_policy == "cost_service_optimal":
                # Stage 2: Minimize modeled freight over the fixed on-time quantity.
                # The default contract is coverage first, then the cheapest qualifying
                # modeled journey. There is deliberately no source-role tier and no
                # urgency term before freight.
                if freight_basis_complete:
                    status_freight = _solve_stage(
                        freight_expr,
                        False,
                        total_budget * 0.65 if allow_order_splits else total_budget * 0.50,
                        prev_solution,
                    )
                    if status_freight in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                        status = status_freight
                        if status_freight != cp_model.OPTIMAL:
                            all_stages_optimal = False
                            freight_stage_optimal = False
                    else:
                        status = cp_model.FEASIBLE
                        all_stages_optimal = False
                        freight_stage_optimal = False
                        use_prev_fallback = True
                else:
                    # No common verified rate basis: keep a deterministic service
                    # tie-break, but never rank an unquoted carrier as if it cost zero.
                    status_urg = _solve_stage(urgency_expr, True, total_budget * 0.25, prev_solution)
                    if status_urg not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                        raise InvariantValidationError(
                            f"CP-SAT solver failed closed at the service tie-break with status "
                            f"{solver.StatusName(status_urg)} (status_code={status_urg})."
                        )
                    if status_urg != cp_model.OPTIMAL:
                        all_stages_optimal = False
                    prev_solution = _capture_solution()
                    model.Add(urgency_expr >= int(round(solver.ObjectiveValue())))
                    status = cp_model.FEASIBLE
                    all_stages_optimal = False
                    freight_stage_optimal = False
            else:
                # Legacy comparison policies retain the earlier urgency and source-role
                # stages. They are not used for the default demo plan.
                status2 = _solve_stage(urgency_expr, True, total_budget * 0.15, prev_solution)
                if status2 not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                    raise InvariantValidationError(
                        f"CP-SAT solver failed closed at Stage 2 with status {solver.StatusName(status2)} "
                        f"(status_code={status2}). Freight minimization cannot proceed without a valid "
                        "on-time priority solution."
                    )
                if status2 != cp_model.OPTIMAL:
                    all_stages_optimal = False
                opt_urg = int(round(solver.ObjectiveValue()))
                prev_solution = _capture_solution()
                model.Add(urgency_expr >= opt_urg)

                if source_policy in ("service_first_fallback", "approved_peer_brewer"):
                    max_total_kegs = sum(int(o["pending"]) for o in orders) + 1
                    role_expr = (brewer_expr * max_total_kegs) + dist_expr
                    status3 = _solve_stage(role_expr, False, total_budget * 0.25, prev_solution)
                    if status3 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                        if status3 != cp_model.OPTIMAL:
                            all_stages_optimal = False
                        opt_role = int(round(solver.ObjectiveValue()))
                        prev_solution = _capture_solution()
                        model.Add(role_expr <= opt_role)
                    else:
                        all_stages_optimal = False

                if freight_basis_complete:
                    status5 = _solve_stage(freight_expr, False, total_budget * 0.50 if allow_order_splits else total_budget * 0.35, prev_solution)
                    if status5 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                        status = status5
                        if status5 != cp_model.OPTIMAL:
                            all_stages_optimal = False
                            freight_stage_optimal = False
                    else:
                        status = cp_model.FEASIBLE
                        all_stages_optimal = False
                        freight_stage_optimal = False
                        use_prev_fallback = True
                else:
                    status = cp_model.FEASIBLE
                    all_stages_optimal = False
                    freight_stage_optimal = False

        raw_solver_status = solver.StatusName(status) if feasible_candidates else "OPTIMAL"

        # 3. Build Outcomes & Residual Partial-Allocation Pass
        selected_splits: Dict[str, List[Tuple[CandidateOption, int]]] = defaultdict(list)
        selected_stage_by_order: Dict[str, str] = {}
        allocations_by_source_sku: Dict[Tuple[str, str], List[Tuple[str, int]]] = defaultdict(list)
        remaining_stock = dict(stock_by_source_sku)
        used_vehicle_intervals: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for c in feasible_candidates:
                if allow_order_splits:
                    q_val = (
                        prev_solution["q"].get(c.candidate_id, 0)
                        if use_prev_fallback and prev_solution is not None
                        else solver.Value(qty_vars[c.candidate_id])
                    )
                else:
                    b_val = (
                        prev_solution["b"].get(c.candidate_id, 0)
                        if use_prev_fallback and prev_solution is not None
                        else solver.Value(choice_vars[c.candidate_id])
                    )
                    q_val = c.quantity if b_val == 1 else 0
                if q_val > 0:
                    selected_splits[c.order_id].append((c, int(q_val)))
                    selected_stage_by_order[c.order_id] = "STAGE_1_CPSAT"
                    allocations_by_source_sku[(c.source_customer_id, c.sku)].append((c.order_id, int(q_val)))
                    remaining_stock[(c.source_customer_id, c.sku)] = (
                        remaining_stock.get((c.source_customer_id, c.sku), 0) - int(q_val)
                    )
                    if c.vehicle_id is not None:
                        used_vehicle_intervals[c.vehicle_id].append((c.trip_start, c.trip_end))

        # Residual allocation is intentionally disabled for publishable runs.
        # A greedy pass after CP-SAT changes the solution outside the objective
        # and can make the persisted explanation differ from the selected plan.
        # Callers may explicitly enable it for a labelled exploratory run.
        stage2_modified = False
        if bool(snapshot.get("allow_residual_allocation", False)):
          for order in orders:
                oid = order["id"]
                if oid in selected_splits:
                    continue
                feas_cands = [c for c in candidates_by_order.get(oid, []) if c.is_feasible]
                if not feas_cands:
                    continue
                feas_cands.sort(key=lambda c: (c.distance_km, c.cost_per_keg_km))
                for c in feas_cands:
                    rem = remaining_stock.get((c.source_customer_id, c.sku), 0)
                    if rem <= 0:
                        continue
                    if c.vehicle_id is not None:
                        conflict = any(
                            not (c.trip_end <= s or e <= c.trip_start)
                            for s, e in used_vehicle_intervals.get(c.vehicle_id, [])
                        )
                        if conflict:
                            continue
                    alloc_qty = min(c.quantity, rem)
                    if alloc_qty > 0:
                        selected_splits[oid].append((c, alloc_qty))
                        selected_stage_by_order[oid] = "EXPLORATORY_RESIDUAL"
                        allocations_by_source_sku[(c.source_customer_id, c.sku)].append((oid, alloc_qty))
                        remaining_stock[(c.source_customer_id, c.sku)] = rem - alloc_qty
                        if c.vehicle_id is not None:
                            used_vehicle_intervals[c.vehicle_id].append((c.trip_start, c.trip_end))
                        stage2_modified = True
                        break

        selected_candidates = {
            oid: max(sp, key=lambda x: x[1])
            for oid, sp in selected_splits.items()
            if sp
        }
        has_any_split = any(
            len(sp) > 1 or any(
                candidate.per_trip_capacity_verified and quantity > candidate.trip_capacity
                for candidate, quantity in sp
            )
            for sp in selected_splits.values()
        )
        planning_mode = "MODE_B_TRIP_LEVEL" if vehicles else "MODE_A_ORDER_LEVEL"
        objective_policy = (
            "on_time_then_modeled_freight_v5"
            if freight_basis_complete and source_policy == "cost_service_optimal"
            else (
                "lexicographic_staged_service_role_freight_v3"
                if freight_basis_complete else "on_time_service_only_unquoted_carrier_transport"
            )
        )
        split_policy = (
            "multi_source_cpsat_splits"
            if allow_order_splits and has_any_split
            else ("multi_source_permitted_none_needed" if allow_order_splits else "single_source_per_order")
        )
        omitted_total = sum(omitted_by_order.values())

        # Annotate every candidate evidence record with exact post-solve selection, remaining stock, competing orders, and reason code
        for order in orders:
            oid = order["id"]
            sku = order["sku"]
            chosen_pair = selected_candidates.get(oid)
            chosen_cand = chosen_pair[0] if chosen_pair else None
            chosen_qty = chosen_pair[1] if chosen_pair else 0
            chosen_freight = (
                calculate_freight_cost_inr(chosen_qty, chosen_cand.distance_km, chosen_cand.cost_per_keg_km)
                if chosen_cand and chosen_qty > 0 and chosen_cand.rate_basis_verified
                else None
            )
            order_stage = selected_stage_by_order.get(oid, "UNALLOCATED")

            for ev in evidence_by_order.get(oid, []):
                if "candidate_id" not in ev:
                    ev.setdefault("decision_stage", order_stage)
                    ev.setdefault("is_selected", False)
                    continue
                cid_ev = ev["candidate_id"]
                src_cid = ev.get("source_customer_id", "")
                cand_qty = int(ev.get("candidate_quantity", 0) or 0)
                avail_qty = int(ev.get("stock_available_kegs", 0) or 0)
                rem_qty = int(remaining_stock.get((src_cid, sku), 0))
                competing = [o2 for o2, _ in allocations_by_source_sku.get((src_cid, sku), []) if o2 != oid]
                is_sel = bool(chosen_cand and chosen_qty > 0 and cid_ev == chosen_cand.candidate_id)

                ev["is_selected"] = is_sel
                ev["decision_stage"] = order_stage
                ev["stock_remaining_kegs"] = rem_qty
                ev["competing_order_ids"] = competing[:5]

                if is_sel:
                    if chosen_qty != cand_qty:
                        ev["candidate_quantity"] = chosen_qty
                        ev["freight_cost_inr"] = chosen_freight or 0.0
                        ev["cost_formula"] = (
                            f"{chosen_qty} kegs * {ev['distance_km']} km * INR {chosen_cand.cost_per_keg_km:.2f}/keg-km (exploratory residual)"
                            if chosen_cand.rate_basis_verified
                            else "Freight quote required; INR-per-keg-km basis is unverified."
                        )
                    ev["reason_code"] = "SELECTED_RESIDUAL" if order_stage == "STAGE_2_RESIDUAL" else "SELECTED_PRIMARY"
                    ev["reason"] = f"Selected ({chosen_qty} kegs from {ev.get('source_name') or src_cid} via {ev.get('carrier_name')})."
                elif ev.get("is_feasible") is False:
                    ev["reason_code"] = ev.get("reason_code") or "DEADLINE_EXCEEDED"
                elif rem_qty < cand_qty and competing:
                    ev["reason_code"] = "STOCK_COMMITTED_COMPETING_ORDERS"
                    used_by_others = max(0, avail_qty - rem_qty)
                    sample_comp = ", ".join(competing[:3])
                    suffix = f" (+{len(competing) - 3} more)" if len(competing) > 3 else ""
                    ev["reason"] = (
                        f"Source {src_cid} had {avail_qty} {sku} kegs; {used_by_others} committed to "
                        f"{sample_comp}{suffix}, leaving {rem_qty} kegs (needed {cand_qty})."
                    )
                elif chosen_cand and cand_qty < chosen_qty:
                    # Coverage is the first objective: a smaller feasible option loses on service
                    # before freight is ever compared, so this must be reported as coverage, not cost.
                    ev["reason_code"] = "LOWER_COVERAGE_QUANTITY"
                    ev["reason"] = (
                        f"Feasible for {cand_qty} kegs, but the selected source covers more of this order "
                        f"({chosen_qty} kegs); service coverage is prioritized before freight cost."
                    )
                elif (
                    chosen_cand and chosen_freight is not None and ev.get("rate_basis_verified")
                    and float(ev.get("freight_cost_inr", 0)) > chosen_freight
                ):
                    ev["reason_code"] = "HIGHER_MODELED_FREIGHT"
                    ev["reason"] = (
                        f"Feasible, but modeled freight (INR {float(ev['freight_cost_inr']):,.2f} for {cand_qty} kegs) "
                        f"exceeds selected option (INR {chosen_freight:,.2f} for {chosen_qty} kegs)."
                    )
                elif chosen_cand and not freight_stage_optimal:
                    # The freight objective never reached optimality, so a cheaper feasible
                    # candidate losing to a dearer one is a search limitation, not a
                    # business trade-off. Say so instead of implying a considered decision.
                    # A missing rate is rendered as zero for display only; it is not a
                    # comparable quote and must never be described as a cheaper alternative.
                    cheaper = (
                        chosen_freight is not None
                        and ev.get("rate_basis_verified") is True
                        and float(ev.get("freight_cost_inr", 0)) < float(chosen_freight)
                    )
                    if cheaper:
                        ev["reason_code"] = "SEARCH_INCOMPLETE_CHEAPER_OPTION_UNAVAILABLE"
                        ev["reason"] = (
                            f"Feasible and cheaper under the model (INR {float(ev['freight_cost_inr']):,.2f} "
                            f"vs INR {float(chosen_freight):,.2f} selected), but the freight optimisation did "
                            f"not complete within the solver time budget, so this alternative was never chosen. "
                            f"Re-plan with a longer budget to confirm."
                        )
                    else:
                        ev["reason_code"] = "GLOBAL_OBJECTIVE_TRADEOFF"
                        ev["reason"] = (
                            f"Not selected in an incomplete search ({len(competing)} competing orders on "
                            f"{ev.get('source_name') or src_cid}, {rem_qty} {sku} kegs remaining)."
                        )
                elif chosen_cand:
                    ev["reason_code"] = "GLOBAL_OBJECTIVE_TRADEOFF"
                    ev["reason"] = (
                        f"Not selected under service-first priority and freight cost trade-off "
                        f"({len(competing)} competing orders on {ev.get('source_name') or src_cid}, {rem_qty} {sku} kegs remaining)."
                    )
                else:
                    ev["reason_code"] = "SOLVER_UNALLOCATED"
                    ev["reason"] = "Order unallocated under CP-SAT and Stage 2 residual constraints."

        horizon_truncated = bool(snapshot.get("provenance", {}).get("horizon_truncated", False))
        if status == cp_model.OPTIMAL and all_stages_optimal:
            if not candidates_truncated and not stage2_modified and not horizon_truncated:
                solver_status_name = "OPTIMAL_OVER_CANDIDATES"
            else:
                solver_status_name = "FEASIBLE (bounded_candidates_and_residual)"
        elif status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            solver_status_name = "FEASIBLE (time_limit_or_bounded)"
        elif status == cp_model.INFEASIBLE:
            solver_status_name = "INFEASIBLE"
        else:
            solver_status_name = raw_solver_status

        outcomes: List[PlannerOutcome] = []
        used_stock_counter = Counter()

        for order in orders:
            oid = order["id"]
            dest_id = order["customer_id"]
            sku = order["sku"]
            pending = order["pending"]
            ordered = order["quantity_ordered"]
            fulfilled = order.get("fulfilled_units", 0)
            needed_by_str = order.get("needed_by_date", "")
            ordered_str = order.get("ordered_date", "")
            dest_cust = customers.get(dest_id, {})
            region = dest_cust.get("region", "West")
            cust_type = dest_cust.get("type", "Brewer")
            dest_name = dest_cust.get("name", dest_id)

            splits = selected_splits.get(oid) or []
            if splits:
                # Primary split (largest keg slice) drives header summary while allocation_lines captures every slice
                chosen, _ = max(splits, key=lambda x: x[1])
                sel_qty = sum(q for _, q in splits)
                alloc_lines = []
                actual_freight_inr = 0.0
                trip_splits = []
                for sc_cand, total_qty in sorted(
                    splits, key=lambda x: (-x[1], x[0].distance_km, x[0].source_customer_id)
                ):
                    # A shipment is split into dispatches only when this carrier
                    # explicitly verified its per-trip capacity. Otherwise the carrier
                    # arranges transport and this remains one allocation line.
                    if sc_cand.per_trip_capacity_verified and sc_cand.trip_capacity > 0:
                        remaining = total_qty
                        while remaining > 0:
                            trip_qty = min(remaining, sc_cand.trip_capacity)
                            trip_splits.append((sc_cand, trip_qty))
                            remaining -= trip_qty
                    else:
                        trip_splits.append((sc_cand, total_qty))
                for idx_l, (sc_cand, sq_qty) in enumerate(trip_splits, start=1):
                    used_stock_counter[(sc_cand.source_customer_id, sc_cand.sku)] += sq_qty
                    lf = (
                        calculate_freight_cost_inr(sq_qty, sc_cand.distance_km, sc_cand.cost_per_keg_km)
                        if sc_cand.rate_basis_verified else 0.0
                    )
                    actual_freight_inr = round(actual_freight_inr + lf, 2)
                    alloc_lines.append({
                        "line_id": f"{oid}#S{idx_l}",
                        "line_seq": idx_l,
                        "source_customer_id": sc_cand.source_customer_id,
                        "source_name": sc_cand.source_name,
                        "source_role": customers.get(sc_cand.source_customer_id, {}).get("type", "Unknown"),
                        "carrier_id": sc_cand.carrier_id,
                        "carrier": sc_cand.carrier_name,
                        "allocated_units": sq_qty,
                        "distance_km": sc_cand.distance_km,
                        "freight_cost_inr": lf,
                        "rate_basis_verified": sc_cand.rate_basis_verified,
                        "per_trip_capacity_verified": sc_cand.per_trip_capacity_verified,
                        "transport_disclosure": _carrier_transport_disclosure(
                            sc_cand.per_trip_capacity_verified, sc_cand.rate_basis_verified
                        ),
                        "transit_days": sc_cand.transit_days,
                        "on_time_feasible": "Y" if sc_cand.is_feasible else "N",
                        "trip_code": None,
                        "stop_sequence": None,
                    })

                uncovered = max(0, pending - sel_qty)
                is_on_time = all(c.is_feasible for c, _ in splits)
                planning_status = (
                    "Fully covered"
                    if sel_qty >= pending and is_on_time
                    else ("Partially covered" if sel_qty > 0 else "No allocation")
                )
                if len(alloc_lines) > 1:
                    split_desc = ", ".join(f"{ln['allocated_units']} from {ln['source_name']} ({ln['distance_km']} km)" for ln in alloc_lines)
                    source_names = list(dict.fromkeys(line["source_name"] for line in alloc_lines))
                    src_hub_display = source_names[0] if len(source_names) == 1 else f"{len(source_names)} sources ({source_names[0]} + {len(source_names) - 1} more)"
                    lines_have_unquoted_transport = any(not ln["rate_basis_verified"] for ln in alloc_lines)
                    line_label = "shipment allocations" if lines_have_unquoted_transport else "shipment trips"
                    freight_phrase = (
                        "Freight quote required; no total transport cost is asserted."
                        if lines_have_unquoted_transport else f"Combined freight ₹{actual_freight_inr:,.2f}."
                    )
                    explanation = (
                        f"Split {sel_qty} {sku} kegs across {len(alloc_lines)} {line_label}: {split_desc}. "
                        + freight_phrase
                    )
                else:
                    src_hub_display = chosen.source_name
                    explanation = (
                        f"Proposed {sel_qty} kegs ({sku}) from {chosen.source_name} via {chosen.distributor_name}. "
                        f"Carrier {chosen.carrier_name} over {chosen.distance_km} km ({chosen.transit_days}d transit). "
                        f"Within deadline window with {chosen.slack_days}d slack."
                        + (" Freight quote required; carrier arranges transport." if not chosen.rate_basis_verified else "")
                        if is_on_time
                        else f"Source {chosen.source_name} allocated {sel_qty} kegs, but transit time ({chosen.transit_days}d) "
                        f"exceeds deadline slack by {-chosen.slack_days}d."
                    )

                outcomes.append(
                    PlannerOutcome(
                        order_id=oid,
                        destination_customer_id=dest_id,
                        destination_brewer=dest_name,
                        region=region,
                        customer_type=cust_type,
                        keg_size=sku,
                        ordered_date=ordered_str,
                        needed_by=needed_by_str,
                        ordered_units=ordered,
                        fulfilled_units=fulfilled,
                        pending_units=pending,
                        allocated_units=sel_qty,
                        proposed_on_time_units=sel_qty if is_on_time else 0,
                        uncovered_units=uncovered,
                        source_hub=src_hub_display,
                        source_customer_id=chosen.source_customer_id,
                        distributor=chosen.distributor_name,
                        distributor_customer_id=chosen.distributor_id,
                        carrier=chosen.carrier_name,
                        distance_km=chosen.distance_km,
                        freight_cost_inr=actual_freight_inr,
                        transit_days=chosen.transit_days,
                        on_time_feasible="Y" if is_on_time else "N",
                        planning_status=planning_status,
                        explanation=explanation,
                        evidence=evidence_by_order.get(oid, []),
                        vehicle_id=chosen.vehicle_id,
                        trip_start=chosen.trip_start,
                        trip_end=chosen.trip_end,
                        distributor_mode=chosen.distributor_mode,
                        selected_candidate_id=chosen.candidate_id,
                        decision_stage=selected_stage_by_order.get(oid, "STAGE_1_CPSAT"),
                        omitted_candidates_count=omitted_by_order.get(oid, 0),
                        omitted_reason=(
                            f"Evaluated top {self.max_candidates_per_order} nearest sources; {omitted_by_order.get(oid, 0)} farther sources omitted."
                            if omitted_by_order.get(oid, 0) > 0
                            else None
                        ),
                        allocation_lines=alloc_lines,
                        transport_disclosure=_carrier_transport_disclosure(
                            chosen.per_trip_capacity_verified, chosen.rate_basis_verified
                        ),
                    )
                )
            else:
                # Analyze why order was not allocated
                reason = "shared_capacity_or_stock_allocated_to_other_orders"
                ev_list = evidence_by_order.get(oid, [])
                if any(e.get("reason") == "overdue" for e in ev_list):
                    reason = "Order is overdue (NeededByDate is earlier than OrderedDate)"
                elif any(e.get("reason") == "no_stock_for_sku" for e in ev_list):
                    reason = f"No available warehouse stock for SKU {sku}"
                elif any(e.get("reason") == "missing_lane" for e in ev_list) and not candidates_by_order.get(oid):
                    reason = "No verified road distance lane from available stock sources"
                elif not candidates_by_order.get(oid):
                    reason = "No candidate route met transit deadline and vehicle constraints"
                else:
                    feasible_cands = [c for c in candidates_by_order.get(oid, []) if c.is_feasible]
                    if not feasible_cands:
                        reason = "Transit distance from all available sources exceeds NeededByDate"
                    else:
                        reason = "Eligible sources exhausted by higher-priority earlier deadline orders"

                outcomes.append(
                    PlannerOutcome(
                        order_id=oid,
                        destination_customer_id=dest_id,
                        destination_brewer=dest_name,
                        region=region,
                        customer_type=cust_type,
                        keg_size=sku,
                        ordered_date=ordered_str,
                        needed_by=needed_by_str,
                        ordered_units=ordered,
                        fulfilled_units=fulfilled,
                        pending_units=pending,
                        allocated_units=0,
                        proposed_on_time_units=0,
                        uncovered_units=pending,
                        source_hub="Unallocated",
                        source_customer_id=None,
                        distributor="Unassigned",
                        distributor_customer_id=None,
                        carrier="Unassigned",
                        distance_km=0,
                        freight_cost_inr=0.0,
                        transit_days=0,
                        on_time_feasible="N",
                        planning_status="No allocation",
                        explanation=f"Shortfall: {reason}.",
                        evidence=evidence_by_order.get(oid, []),
                        selected_candidate_id=None,
                        decision_stage="UNALLOCATED",
                        omitted_candidates_count=omitted_by_order.get(oid, 0),
                        omitted_reason=(
                            f"Evaluated top {self.max_candidates_per_order} nearest sources; {omitted_by_order.get(oid, 0)} farther sources omitted."
                            if omitted_by_order.get(oid, 0) > 0
                            else None
                        ),
                    )
                )

        # 4. Independent Invariant Validation (fail closed)
        # Invariants validate only carrier terms that were explicitly confirmed.
        carrier_max_load = {
            car.get("name", ""): int(car["max_load"])
            for car in carriers.values()
            if _has_verified_per_trip_capacity(car)
        }
        carrier_rates = {
            car.get("name", ""): float(car["rate_inr"])
            for car in carriers.values()
            if _has_verified_per_keg_km_rate(car)
        }
        vehicles_by_id = {v["id"]: v for v in vehicles if "id" in v}
        self.validate_invariants(
            outcomes,
            stock_by_source_sku,
            used_stock_counter,
            carrier_max_load=carrier_max_load,
            carrier_rates=carrier_rates,
            as_of_date=as_of_d,
            handling_days=handling_days if distributor_mode == "physical_stop" else 0,
            distance_map=distance_map,
            directed_lanes=directed_lanes,
            vehicles_by_id=vehicles_by_id,
        )

        trips: List[Dict[str, Any]] = []
        shared_trips_count = 0
        all_allocation_lines = [
            line for out in outcomes for line in (getattr(out, "allocation_lines", None) or [])
        ]
        regional_rate_configuration_present = bool(snapshot.get("carrier_rates_by_region")) or any(
            bool(car.get("rate_by_region")) for car in carriers.values()
        )
        consolidation_terms_verified = bool(all_allocation_lines) and all(
            line.get("per_trip_capacity_verified") and line.get("rate_basis_verified")
            for line in all_allocation_lines
        ) and not regional_rate_configuration_present
        if consolidate_trips and not consolidation_terms_verified:
            if regional_rate_configuration_present:
                transport_disclosures.append(
                    "Trip consolidation was skipped: destination-specific carrier rates cannot be costed exactly by the shared-trip model."
                )
            else:
                transport_disclosures.append(
                    "Trip consolidation was skipped: carrier-arranged transport lacks a verified per-trip capacity and INR-per-keg-km rate basis for every allocation."
                )
            if dispatch_caps_deferred_to_consolidation:
                transport_disclosures.append(
                    "Dispatch limits were not modelled because consolidation was skipped for unverified or region-specific carrier terms."
                )
        if consolidate_trips and consolidation_terms_verified:
            trips, line_trip_updates = consolidate_trips_cpsat(
                outcomes=outcomes,
                snapshot=snapshot,
                distance_map=distance_map,
                directed_lanes=directed_lanes,
                as_of_d=as_of_d,
                carrier_truck_limits=carrier_truck_limits or None,
                time_limit_seconds=max(15.0, float(self.time_limit_seconds) * 0.25),
                max_stops_per_trip=int(snapshot.get("max_stops_per_trip", 4) or 4),
            )
            validate_consolidated_trips(
                trips=trips,
                outcomes=outcomes,
                distance_map=distance_map,
                directed_lanes=directed_lanes,
                as_of_d=as_of_d,
                carrier_max_load=carrier_max_load,
                carrier_truck_limits=carrier_truck_limits or None,
            )
            shared_trips_count = sum(1 for t in trips if t["stop_count"] > 1)
            if shared_trips_count > 0:
                planning_mode = "MODE_B_CONSOLIDATED_TRIPS"
            for out in outcomes:
                lines = getattr(out, "allocation_lines", None) or []
                if not lines:
                    continue
                total_line_freight = 0.0
                max_line_transit = 0
                for ln in lines:
                    upd = line_trip_updates.get(ln["line_id"])
                    if upd:
                        ln["trip_code"] = upd["trip_code"]
                        ln["stop_sequence"] = upd["stop_sequence"]
                        ln["carrier"] = upd["carrier"]
                        ln["carrier_id"] = upd["carrier_id"]
                        ln["distance_km"] = upd["distance_km"]
                        ln["transit_days"] = upd["transit_days"]
                        ln["freight_cost_inr"] = upd["freight_cost_inr"]
                    total_line_freight = round(total_line_freight + float(ln["freight_cost_inr"]), 2)
                    max_line_transit = max(max_line_transit, int(ln["transit_days"]))

                primary_ln = max(lines, key=lambda l: l["allocated_units"])
                out.trip_id = primary_ln.get("trip_code")
                out.stop_sequence = primary_ln.get("stop_sequence")
                out.carrier = primary_ln["carrier"]
                out.distance_km = primary_ln["distance_km"]
                out.transit_days = max_line_transit
                out.freight_cost_inr = total_line_freight
                if len(lines) == 1:
                    upd = line_trip_updates.get(primary_ln["line_id"])
                    if upd and upd["stop_count"] > 1:
                        out.explanation = (
                            f"Assigned {out.allocated_units} {out.keg_size} kegs from {out.source_hub} "
                            f"(Stop {upd['stop_sequence']} of {upd['stop_count']} on shared trip {upd['trip_code']} "
                            f"via {upd['carrier']}, {upd['trip_total_kegs']}/{upd['carrier_max_load_kegs']} keg truck load, "
                            f"{upd['distance_km']} km cumulative / {upd['transit_days']}d transit)."
                        )
                else:
                    split_desc = ", ".join(
                        f"{l['allocated_units']} from {l['source_name']} ({l.get('trip_code') or 'direct'})"
                        for l in lines
                    )
                    out.explanation = (
                        f"Split {out.allocated_units} {out.keg_size} kegs across {len(lines)} shipment trips: {split_desc}. "
                        f"Combined freight ₹{total_line_freight:,.2f}."
                    )
                for ev in out.evidence:
                    if ev.get("is_selected"):
                        ev["carrier_id"] = primary_ln.get("carrier_id")
                        ev["carrier"] = primary_ln["carrier"]
                        ev["carrier_name"] = primary_ln["carrier"]
                        ev["freight_cost_inr"] = primary_ln["freight_cost_inr"]
                        ev["distance_km"] = primary_ln["distance_km"]
                        ev["transit_days"] = primary_ln["transit_days"]

        return {
            "solver_status": solver_status_name,
            "planning_mode": planning_mode,
            "source_policy": source_policy,
            "objective_policy": objective_policy,
            "split_policy": split_policy,
            "transport_disclosures": transport_disclosures,
            "freight_basis_complete": freight_basis_complete,
            "trip_consolidation_terms_verified": consolidation_terms_verified,
            "max_candidates_per_order": self.max_candidates_per_order,
            "omitted_candidates_total": omitted_total,
            "stage2_modified": stage2_modified,
            "vehicle_mode": "multi_order_consolidated_trips" if shared_trips_count > 0 else ("interval_no_overlap" if vehicles else "carrier_max_load_only (no_truck_table)"),
            "distributor_mode": distributor_mode,
            "directed_lanes": directed_lanes,
            "provenance": snapshot.get("provenance", {}),
            "orders_total": len(outcomes),
            "fully_covered": sum(1 for o in outcomes if o.planning_status == "Fully covered"),
            "partially_covered": sum(1 for o in outcomes if o.planning_status == "Partially covered"),
            "uncovered": sum(1 for o in outcomes if o.planning_status == "No allocation"),
            "total_ordered_kegs": sum(o.ordered_units for o in outcomes),
            "total_pending_kegs": sum(o.pending_units for o in outcomes),
            "total_allocated_kegs": sum(o.allocated_units for o in outcomes),
            "total_on_time_kegs": sum(o.proposed_on_time_units for o in outcomes),
            "total_freight_cost_inr": sum(o.freight_cost_inr for o in outcomes),
            "outcomes": outcomes,
            "trips": trips,
            "trips_total": len(trips),
            "shared_trips_count": shared_trips_count,
            "selected_candidates_count": len(selected_candidates),
        }

    def validate_invariants(
        self,
        outcomes: List[PlannerOutcome],
        initial_stock: Dict[Tuple[str, str], int],
        used_stock: Counter,
        carrier_max_load: Optional[Dict[str, int]] = None,
        carrier_rates: Optional[Dict[str, float]] = None,
        as_of_date: Optional[date] = None,
        handling_days: int = 0,
        distance_map: Optional[Dict[Tuple[str, str], int]] = None,
        directed_lanes: bool = False,
        vehicles_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        """Fail closed if any conservation law, capacity, leg distance, vehicle window/non-overlap, timing, or cost invariant is violated."""
        seen_orders: Set[str] = set()
        vehicle_schedules: Dict[str, List[Tuple[int, int, str]]] = defaultdict(list)
        recomputed_stock: Counter = Counter()

        for o in outcomes:
            if o.order_id in seen_orders:
                raise InvariantValidationError(f"Duplicate order outcome for {o.order_id}")
            seen_orders.add(o.order_id)

            if o.allocated_units < 0:
                raise InvariantValidationError(f"Negative allocation on order {o.order_id}")
            if o.allocated_units > o.pending_units:
                raise InvariantValidationError(
                    f"Allocation {o.allocated_units} exceeds pending {o.pending_units} for {o.order_id}"
                )
            if o.proposed_on_time_units > o.allocated_units:
                raise InvariantValidationError(
                    f"On-time units {o.proposed_on_time_units} exceeds allocated {o.allocated_units}"
                )
            if o.uncovered_units != o.pending_units - o.allocated_units:
                raise InvariantValidationError(
                    f"Uncovered mismatch on {o.order_id}: {o.uncovered_units} != {o.pending_units} - {o.allocated_units}"
                )
            if o.distance_km < 0 or o.freight_cost_inr < 0:
                raise InvariantValidationError(f"Negative distance or freight on {o.order_id}")
            if o.allocated_units > 0:
                lines = getattr(o, "allocation_lines", None) or []
                if len(lines) > 1:
                    if sum(int(ln["allocated_units"]) for ln in lines) != o.allocated_units:
                        raise InvariantValidationError(f"Split line quantities do not sum to allocated_units on {o.order_id}")
                    if abs(sum(float(ln["freight_cost_inr"]) for ln in lines) - o.freight_cost_inr) > 0.05:
                        raise InvariantValidationError(f"Split line freight does not sum to freight_cost_inr on {o.order_id}")
                    for ln in lines:
                        l_src = ln["source_customer_id"]
                        l_qty = int(ln["allocated_units"])
                        recomputed_stock[(l_src, o.keg_size)] += l_qty
                        if distance_map is not None:
                            resolved = _resolve_route_legs(
                                distance_map, l_src, o.distributor_customer_id or o.destination_customer_id,
                                o.destination_customer_id, distributor_mode=o.distributor_mode, directed_lanes=directed_lanes,
                            )
                            if resolved is None or resolved[0] != int(ln["distance_km"]):
                                raise InvariantValidationError(f"Split line distance mismatch on {o.order_id}")
                        if carrier_max_load and ln["carrier"] in carrier_max_load:
                            cap = carrier_max_load[ln["carrier"]]
                            if cap > 0 and l_qty > cap:
                                raise InvariantValidationError(f"Carrier capacity exceeded on split line of {o.order_id}")
                    continue

                if o.source_customer_id:
                    recomputed_stock[(o.source_customer_id, o.keg_size)] += o.allocated_units

                if distance_map is not None and o.source_customer_id:
                    resolved = _resolve_route_legs(
                        distance_map,
                        o.source_customer_id,
                        o.distributor_customer_id or o.destination_customer_id,
                        o.destination_customer_id,
                        distributor_mode=o.distributor_mode,
                        directed_lanes=directed_lanes,
                    )
                    if resolved is None:
                        raise InvariantValidationError(
                            f"Missing physical route leg(s) for {o.order_id} (mode={o.distributor_mode})"
                        )
                    expected_km, _ = resolved
                    if o.distance_km != expected_km:
                        raise InvariantValidationError(
                            f"Route distance mismatch on {o.order_id}: {o.distance_km} != {expected_km}"
                        )

                expected_transit = compute_transit_days(o.distance_km) + (
                    handling_days if o.distributor_mode == "physical_stop" and o.distributor_customer_id not in (o.source_customer_id, o.destination_customer_id) else 0
                )
                if o.transit_days != expected_transit:
                    raise InvariantValidationError(
                        f"Transit days mismatch on {o.order_id}: {o.transit_days} != {expected_transit}"
                    )
                if carrier_max_load and o.carrier in carrier_max_load:
                    cap = carrier_max_load[o.carrier]
                    if cap > 0 and o.allocated_units > cap:
                        raise InvariantValidationError(
                            f"Carrier capacity exceeded on {o.order_id}: {o.allocated_units} > {cap}"
                        )
                if carrier_rates and o.carrier in carrier_rates:
                    expected_cost = calculate_freight_cost_inr(o.allocated_units, o.distance_km, carrier_rates[o.carrier])
                    if abs(o.freight_cost_inr - expected_cost) > 0.02:
                        raise InvariantValidationError(
                            f"Freight cost mismatch on {o.order_id}: {o.freight_cost_inr} != {expected_cost}"
                        )
                ord_d = _parse_date(o.ordered_date)
                nb_d = _parse_date(o.needed_by)
                if ord_d and nb_d:
                    feas, _ = evaluate_deadline_feasibility(ord_d, nb_d, o.transit_days, as_of_date=as_of_date)
                    expected_flag = "Y" if feas else "N"
                    if o.on_time_feasible != expected_flag:
                        raise InvariantValidationError(
                            f"Feasibility flag mismatch on {o.order_id}: {o.on_time_feasible} != {expected_flag}"
                        )
                if vehicles_by_id and o.vehicle_id is not None:
                    veh = vehicles_by_id.get(o.vehicle_id)
                    if not veh:
                        raise InvariantValidationError(f"Unknown vehicle {o.vehicle_id} on {o.order_id}")
                    veh_cap = int(veh.get("capacity", 0) or 0)
                    if veh_cap > 0 and o.allocated_units > veh_cap:
                        raise InvariantValidationError(
                            f"Vehicle {o.vehicle_id} capacity exceeded on {o.order_id}: {o.allocated_units} > {veh_cap}"
                        )
                    if o.trip_start < int(veh.get("free_from", 0)) or o.trip_end > int(veh.get("free_until", 10**9)):
                        raise InvariantValidationError(
                            f"Vehicle {o.vehicle_id} window violated on {o.order_id}: [{o.trip_start},{o.trip_end}]"
                        )
                if o.vehicle_id is not None and o.trip_end > o.trip_start:
                    for s, e, prev_oid in vehicle_schedules[o.vehicle_id]:
                        if not (o.trip_end <= s or e <= o.trip_start):
                            raise InvariantValidationError(
                                f"Vehicle {o.vehicle_id} overlap between {prev_oid} [{s},{e}] and {o.order_id} [{o.trip_start},{o.trip_end}]"
                            )
                    vehicle_schedules[o.vehicle_id].append((o.trip_start, o.trip_end, o.order_id))

        # Stock conservation: check both caller counter and independently recomputed stock usage
        for stock_map in (used_stock, recomputed_stock):
            for (src_id, sku), used in stock_map.items():
                avail = initial_stock.get((src_id, sku), 0)
                if used > avail:
                    raise InvariantValidationError(
                        f"Stock overallocated for source {src_id}, SKU {sku}: used {used} > available {avail}"
                    )


class NearestSourceBaselinePlanner:
    """Nearest-source diagnostic heuristic, not an implicit CP-SAT comparator.

    The result declares whether its simplified one-source greedy policy is
    comparable with the active optimization configuration. Consumers must not
    present freight or coverage deltas as an optimization benefit when that flag
    is false.
    """

    def plan(self, snapshot: Dict[str, Any]) -> Dict[str, Any]:
        orders = sorted(snapshot["orders"], key=lambda o: (o.get("needed_by_date", ""), o["id"]))
        comparison_blockers = []
        if bool(snapshot.get("consolidate_trips", False)):
            comparison_blockers.append("shared-trip consolidation is enabled")
        if snapshot.get("carrier_truck_limits"):
            comparison_blockers.append("carrier dispatch caps are enabled")
        if snapshot.get("vehicles"):
            comparison_blockers.append("vehicle availability intervals are enabled")
        if bool(snapshot.get("allow_order_splits", False)):
            comparison_blockers.append("multi-source order splitting is enabled")
        if str(snapshot.get("source_policy", "cost_service_optimal")) != "unrestricted_nearest":
            comparison_blockers.append("the optimized source policy is not unrestricted_nearest")
        as_of_d = _parse_date(snapshot.get("as_of_date"))
        directed_lanes = bool(snapshot.get("directed_lanes", False))
        distributor_mode = str(snapshot.get("distributor_mode", "coordinator"))
        handling_days = int(snapshot.get("distributor_handling_days", 0) or 0)
        vehicles = list(snapshot.get("vehicles") or [])
        base_date = date(2026, 7, 1)

        stock_remaining = defaultdict(int)
        for s in snapshot["stock"]:
            stock_remaining[(s["source"], s["sku"])] = s["available"]

        distances = {}
        for leg in (snapshot.get("legs") or snapshot.get("distances") or []):
            orig = leg.get("origin") or leg.get("OriginCustomerId")
            dest = leg.get("destination") or leg.get("DestCustomerId")
            km = leg.get("km") if "km" in leg else leg.get("RoadDistanceKm", 0)
            if orig and dest:
                distances[(orig, dest)] = int(km)

        customers = snapshot.get("customers", {})
        distributors_by_region = defaultdict(list)
        for cid, cust in customers.items():
            if cust.get("type") == "Distributor":
                distributors_by_region[cust.get("region", "West")].append(cid)

        # Match the primary planner: no default truck or freight quote is created
        # when transport is carrier-arranged and its terms are not confirmed.
        carriers = list((snapshot.get("carriers", {}) or {}).values()) or [{
            "id": CARRIER_ARRANGED_ID,
            "name": CARRIER_ARRANGED_NAME,
        }]
        carriers.sort(key=lambda c: (not _has_verified_per_keg_km_rate(c), str(c.get("name", ""))))
        transport_disclosures = []
        if not all(_has_verified_per_keg_km_rate(c) for c in carriers):
            comparison_blockers.append("at least one carrier freight basis is unverified")
            transport_disclosures.append(
                "Baseline freight is unquoted for carriers without a verified INR-per-keg-km rate basis."
            )
        if bool(snapshot.get("carrier_rates_by_region")) or any(bool(c.get("rate_by_region")) for c in carriers):
            comparison_blockers.append("destination-specific carrier rates are configured")

        used_vehicle_intervals: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
        outcomes = []
        fully_covered = 0
        partially_covered = 0
        uncovered = 0
        total_ordered_kegs = 0
        total_pending_kegs = 0

        for o in orders:
            oid = o["id"]
            dest_id = o["customer_id"]
            sku = o["sku"]
            ordered = int(o.get("quantity_ordered", o["pending"]))
            pending = int(o["pending"])
            total_ordered_kegs += ordered
            total_pending_kegs += pending
            needed_by_d = _parse_date(o.get("needed_by_date"))
            ordered_d = _parse_date(o.get("ordered_date"))
            if not needed_by_d or not ordered_d or pending <= 0:
                uncovered += 1
                outcomes.append({"order_id": oid, "allocated_units": 0, "distance_km": 0, "freight_cost_inr": 0.0, "is_on_time": False, "transit_days": 0})
                continue

            dispatch_start = max(ordered_d, as_of_d) if as_of_d else ordered_d
            dest_region = customers.get(dest_id, {}).get("region", "West")
            dist_list = distributors_by_region.get(dest_region, [])
            coord_dist_id = dist_list[0] if dist_list else dest_id

            # Find nearest source with remaining stock and verified route legs
            eligible = []
            for (src_id, s_sku), avail in stock_remaining.items():
                if s_sku == sku and avail > 0 and src_id != dest_id:
                    resolved = _resolve_route_legs(
                        distances, src_id, coord_dist_id, dest_id,
                        distributor_mode=distributor_mode, directed_lanes=directed_lanes,
                    )
                    if resolved is not None:
                        km, _ = resolved
                        eligible.append((src_id, avail, km))
            eligible.sort(key=lambda s: s[2])

            allocated_this_order = False
            for src_id, avail, km in eligible:
                t_days = compute_transit_days(km) + (
                    handling_days if distributor_mode == "physical_stop" and coord_dist_id not in (src_id, dest_id) else 0
                )
                is_feasible, _ = evaluate_deadline_feasibility(ordered_d, needed_by_d, t_days, as_of_date=as_of_d)
                if not is_feasible:
                    continue
                trip_start_min = (dispatch_start - base_date).days * 1440
                trip_end_min = trip_start_min + max(1, t_days) * 1440

                for car in carriers:
                    car_name = car.get("name", CARRIER_ARRANGED_NAME)
                    capacity_verified = _has_verified_per_trip_capacity(car)
                    max_load = int(car.get("max_load", 0) or 0) if capacity_verified else 0
                    rate_verified = _has_verified_per_keg_km_rate(car)
                    rate_inr = float(car.get("rate_inr", 0) or 0) if rate_verified else 0.0
                    if rate_verified:
                        regional_rate = _verified_regional_rate_inr(car, dest_region, snapshot)
                        if regional_rate is not None:
                            rate_inr = regional_rate
                    veh_cap = 0
                    chosen_veh_id = None
                    if vehicles:
                        matching_vehs = [
                            v for v in vehicles
                            if v.get("carrier") == car_name
                            and (not snapshot.get("strict_vehicle_origin", False) or v.get("origin") in (None, src_id))
                            and trip_start_min >= int(v.get("free_from", 0))
                            and trip_end_min <= int(v.get("free_until", 10**9))
                            and not any(
                                not (trip_end_min <= s or e <= trip_start_min)
                                for s, e in used_vehicle_intervals.get(v["id"], [])
                            )
                        ]
                        if not matching_vehs:
                            continue
                        chosen_veh_id = matching_vehs[0]["id"]
                        veh_cap = int(matching_vehs[0].get("capacity", 0) or 0)
                        if veh_cap <= 0:
                            continue

                    alloc_qty = min(pending, avail)
                    if capacity_verified:
                        alloc_qty = min(alloc_qty, max_load)
                    if chosen_veh_id is not None:
                        alloc_qty = min(alloc_qty, veh_cap)
                    if alloc_qty <= 0:
                        continue
                    stock_remaining[(src_id, sku)] -= alloc_qty
                    if chosen_veh_id is not None:
                        used_vehicle_intervals[chosen_veh_id].append((trip_start_min, trip_end_min))
                    freight = calculate_freight_cost_inr(alloc_qty, km, rate_inr) if rate_verified else 0.0
                    if alloc_qty >= pending:
                        fully_covered += 1
                    else:
                        partially_covered += 1
                    outcomes.append({
                        "order_id": oid,
                        "allocated_units": alloc_qty,
                        "distance_km": km,
                        "freight_cost_inr": freight,
                        "is_on_time": True,
                        "transit_days": t_days,
                    })
                    allocated_this_order = True
                    break
                if allocated_this_order:
                    break

            if not allocated_this_order:
                uncovered += 1
                outcomes.append({
                    "order_id": oid,
                    "allocated_units": 0,
                    "distance_km": 0,
                    "freight_cost_inr": 0.0,
                    "is_on_time": False,
                    "transit_days": 0,
                })

        return {
            "name": "NearestSourceBaseline",
            "orders_total": len(outcomes),
            "fully_covered": fully_covered,
            "partially_covered": partially_covered,
            "uncovered": uncovered,
            "total_ordered_kegs": total_ordered_kegs,
            "total_pending_kegs": total_pending_kegs,
            "allocated_kegs": sum(o["allocated_units"] for o in outcomes),
            "total_allocated_kegs": sum(o["allocated_units"] for o in outcomes),
            "on_time_orders": sum(1 for o in outcomes if o["is_on_time"]),
            "total_on_time_kegs": sum(o["allocated_units"] for o in outcomes if o["is_on_time"]),
            "total_freight_inr": sum(o["freight_cost_inr"] for o in outcomes),
            "total_freight_cost_inr": sum(o["freight_cost_inr"] for o in outcomes),
            "transport_disclosures": transport_disclosures,
            "comparison_eligible": not comparison_blockers,
            "comparison_blockers": comparison_blockers,
            "outcomes": outcomes,
        }
