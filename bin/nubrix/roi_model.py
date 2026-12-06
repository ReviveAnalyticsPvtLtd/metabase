"""Compare modeled freight for two solves over the same planning inputs."""

from decimal import Decimal


def compare_modeled_freight(baseline, optimized):
    """Require equal on-time service for each order before calculating savings."""
    baseline_service = {
        order.order_id: order.proposed_on_time_units for order in baseline["outcomes"]
    }
    optimized_service = {
        order.order_id: order.proposed_on_time_units for order in optimized["outcomes"]
    }
    baseline_cost = sum(
        (Decimal(str(order.freight_cost_inr)) for order in baseline["outcomes"]), Decimal(0)
    )
    optimized_cost = sum(
        (Decimal(str(order.freight_cost_inr)) for order in optimized["outcomes"]), Decimal(0)
    )
    comparable = baseline_service == optimized_service and sum(baseline_service.values()) > 0
    savings = baseline_cost - optimized_cost
    return {
        "baseline_policy": baseline["source_policy"],
        "baseline_freight_inr": float(baseline_cost),
        "optimized_freight_inr": float(optimized_cost),
        "baseline_on_time_kegs": sum(baseline_service.values()),
        "optimized_on_time_kegs": sum(optimized_service.values()),
        "equal_order_service": comparable,
        "modeled_savings_inr": float(savings) if comparable else None,
    }
