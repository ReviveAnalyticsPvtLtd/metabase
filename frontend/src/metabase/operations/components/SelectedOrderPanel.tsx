import { useEffect, useState } from "react";
import { t } from "ttag";

import { Box, Button, Flex, Group, Text, Title } from "metabase/ui";

import { fetchOrderAlternatives, fetchOrderDetail } from "../api";
import type {
  OrderAlternativesResponse,
  OrderDetailResponse,
  OrderQueueItem,
} from "../types";
import { StatusBadge } from "./StatusBadge";

interface SelectedOrderPanelProps {
  order: OrderQueueItem;
  runId?: string;
  onOpenOrder: () => void;
}

function formatFreight(value: number | null | undefined): string {
  if (value == null || value <= 0) {
    return t`Not quoted`;
  }
  return `₹${value.toLocaleString()}`;
}

export function SelectedOrderPanel({
  order,
  runId,
  onOpenOrder,
}: SelectedOrderPanelProps) {
  const [detail, setDetail] = useState<OrderDetailResponse | null>(null);
  const [alternatives, setAlternatives] =
    useState<OrderAlternativesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setDetail(null);
    setAlternatives(null);
    setError(null);

    Promise.all([
      fetchOrderDetail(order.order_id, runId),
      fetchOrderAlternatives(order.order_id, runId),
    ])
      .then(([nextDetail, nextAlternatives]) => {
        if (!cancelled) {
          setDetail(nextDetail);
          setAlternatives(nextAlternatives);
        }
      })
      .catch((requestError: unknown) => {
        if (!cancelled) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : t`Unable to load selected order details.`,
          );
        }
      });

    return () => {
      cancelled = true;
    };
  }, [order.order_id, runId]);

  const recommendedOption = alternatives?.alternatives.find(
    (alternative) => alternative.selected,
  );
  const otherOptions = alternatives?.alternatives
    .filter((alternative) => !alternative.selected)
    .slice(0, 2);

  return (
    <Box
      p="md"
      data-testid="selected-order-panel"
      style={{
        border: "1px solid var(--mb-color-border)",
        borderRadius: 8,
        backgroundColor: "var(--mb-color-background-secondary)",
      }}
    >
      <Flex justify="space-between" align="flex-start" gap="sm" wrap="wrap">
        <div>
          <Group gap="xs" mb={4}>
            <Title order={4}>{order.order_id}</Title>
            <StatusBadge status={order.status} />
          </Group>
          <Text size="sm" c="text-secondary">
            {t`${order.region} · ${order.destination_brewer} · ${order.keg_size} · needed by ${String(order.needed_by).slice(0, 10)}`}
          </Text>
        </div>
        <Button size="xs" variant="default" onClick={onOpenOrder}>
          {t`Open full order`}
        </Button>
      </Flex>

      <Flex gap="lg" mt="md" wrap="wrap">
        <div>
          <Text size="xs" c="text-secondary">
            {t`Proposed`}
          </Text>
          <Text fw={700}>{order.allocated_units.toLocaleString()}</Text>
        </div>
        <div>
          <Text size="xs" c="text-secondary">
            {t`Uncovered`}
          </Text>
          <Text fw={700} c={order.uncovered_units > 0 ? "error" : undefined}>
            {order.uncovered_units.toLocaleString()}
          </Text>
        </div>
        <div>
          <Text size="xs" c="text-secondary">
            {t`Estimated freight`}
          </Text>
          <Text fw={700}>
            {order.allocated_units > 0
              ? formatFreight(order.freight_cost_inr)
              : t`—`}
          </Text>
        </div>
      </Flex>

      {error ? (
        <Text size="sm" c="error" mt="md">
          {error}
        </Text>
      ) : !detail || !alternatives ? (
        <Text size="sm" c="text-secondary" mt="md">
          {t`Loading selected order details and alternatives…`}
        </Text>
      ) : (
        <>
          <Text size="sm" mt="md">
            {detail.order.why_this_plan}
          </Text>
          {detail.allocation_lines && detail.allocation_lines.length > 1 && (
            <Box mt="md">
              <Text size="sm" fw={700} mb="xs">
                {t`Proposed split across ${detail.allocation_lines.length} sources`}
              </Text>
              {detail.allocation_lines.map((line) => (
                <Flex
                  key={line.line_id}
                  justify="space-between"
                  align="flex-start"
                  gap="sm"
                  py="xs"
                  wrap="wrap"
                  style={{ borderTop: "1px solid var(--mb-color-border)" }}
                >
                  <div>
                    <Text size="sm" fw={600}>
                      {line.source_name}
                    </Text>
                    <Text size="xs" c="text-secondary">
                      {line.source_role} · {line.carrier}
                    </Text>
                  </div>
                  <Text size="xs" c="text-secondary">
                    {t`${line.allocated_units} kegs · ${line.distance_km} km · ${formatFreight(line.freight_cost_inr)}`}
                  </Text>
                </Flex>
              ))}
            </Box>
          )}
          <Box mt="md">
            <Text size="sm" fw={700} mb="xs">
              {t`Fulfillment options`}
            </Text>
            {recommendedOption && (
              <OptionSummary
                label={t`Recommended`}
                sourceName={recommendedOption.source_name}
                carrierName={recommendedOption.carrier_name}
                distanceKm={recommendedOption.distance_km}
                freightCostInr={recommendedOption.freight_cost_inr}
                detail={t`Selected in this plan`}
              />
            )}
            {otherOptions?.map((option) => (
              <OptionSummary
                key={option.evidence_id}
                label={t`Alternative`}
                sourceName={option.source_name}
                carrierName={option.carrier_name}
                distanceKm={option.distance_km}
                freightCostInr={option.freight_cost_inr}
                detail={option.rejection_reason || t`Not selected`}
              />
            ))}
            {alternatives.alternatives.length === 0 && (
              <Text size="sm" c="text-secondary">
                {t`No evaluated alternatives are available for this order.`}
              </Text>
            )}
          </Box>
        </>
      )}
    </Box>
  );
}

interface OptionSummaryProps {
  label: string;
  sourceName: string;
  carrierName: string;
  distanceKm: number;
  freightCostInr: number | null | undefined;
  detail: string;
}

function OptionSummary({
  label,
  sourceName,
  carrierName,
  distanceKm,
  freightCostInr,
  detail,
}: OptionSummaryProps) {
  return (
    <Flex
      justify="space-between"
      align="flex-start"
      gap="sm"
      py="xs"
      wrap="wrap"
      style={{ borderTop: "1px solid var(--mb-color-border)" }}
    >
      <div>
        <Text size="xs" c="text-secondary">
          {label}
        </Text>
        <Text size="sm" fw={600}>
          {sourceName}
        </Text>
        <Text size="xs" c="text-secondary">
          {detail}
        </Text>
      </div>
      <Text size="xs" c="text-secondary">
        {t`${carrierName} · ${distanceKm} km · ${formatFreight(freightCostInr)}`}
      </Text>
    </Flex>
  );
}
