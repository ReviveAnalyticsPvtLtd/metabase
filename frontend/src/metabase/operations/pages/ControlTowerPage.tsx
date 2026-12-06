import { useEffect, useMemo, useState } from "react";
import { t } from "ttag";

import { useNavigate, useSearchParams } from "metabase/router";
import {
  Badge,
  Box,
  Button,
  Flex,
  Group,
  Stack,
  Text,
  Title,
} from "metabase/ui";

import styles from "../OperationsWorkspace.module.css";
import { fetchOperationsOrders, fetchOperationsOverview } from "../api";
import {
  FulfillmentMap,
  type MapLineSpec,
  type MapMarkerSpec,
} from "../components/FulfillmentMap";
import { SelectedOrderPanel } from "../components/SelectedOrderPanel";
import { SimulationBanner } from "../components/SimulationBanner";
import { StatusBadge } from "../components/StatusBadge";
import type { OrderQueueItem } from "../types";

const REGION_ORDER = ["North", "South", "East", "West"];

function statusColor(status: string): string {
  if (status === "Fully covered") {
    return "#16A34A";
  }
  if (status === "Partially covered") {
    return "#D97706";
  }
  return "#DC2626";
}

export function ControlTowerPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const runId = params.get("run_id") ?? undefined;

  const [result, setResult] =
    useState<Awaited<ReturnType<typeof fetchOperationsOverview>>>();
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  const [orders, setOrders] =
    useState<Awaited<ReturnType<typeof fetchOperationsOrders>> | null>(null);
  const [ordersError, setOrdersError] = useState(false);
  const [ordersAttempt, setOrdersAttempt] = useState(0);
  const [ordersLoading, setOrdersLoading] = useState(false);
  const [region, setRegion] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    setResult(undefined);
    setError(false);
    fetchOperationsOverview(runId).then(
      (overview) => {
        if (current) {
          setResult(overview);
        }
      },
      () => {
        if (current) {
          setError(true);
        }
      },
    );
    return () => {
      current = false;
    };
  }, [attempt, runId]);

  const pinnedRunId = result?.run.run_id;

  useEffect(() => {
    if (!pinnedRunId) {
      return;
    }
    let current = true;
    setOrdersLoading(true);
    setOrdersError(false);
    setOrders(null);
    fetchOperationsOrders({
      region: region || undefined,
      limit: 100,
      run_id: pinnedRunId,
    })
      .then((response) => {
        if (!current) {
          return;
        }
        setOrders(response);
        setSelectedId((previous) =>
          response.data.some((row) => row.order_id === previous)
            ? previous
            : (response.data[0]?.order_id ?? null),
        );
      })
      .catch(() => {
        if (current) {
          setOrders(null);
          setOrdersError(true);
        }
      })
      .finally(() => {
        if (current) {
          setOrdersLoading(false);
        }
      });
    return () => {
      current = false;
    };
  }, [pinnedRunId, region, ordersAttempt]);

  const kpis = result?.kpis;
  const pinned = result
    ? new URLSearchParams({ run_id: result.run.run_id }).toString()
    : "";
  const number = new Intl.NumberFormat("en-IN");
  const money = new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  });
  const modeledMoney = (value: number | null | undefined) =>
    value != null && value > 0 ? money.format(value) : t`Not quoted`;

  const regionCards = useMemo(() => {
    const byRegion = new Map(
      (result?.regions ?? []).map((entry) => [entry.region, entry]),
    );
    const names = [
      ...REGION_ORDER,
      ...(result?.regions ?? [])
        .map((entry) => entry.region)
        .filter((name) => !REGION_ORDER.includes(name)),
    ];
    return names.map(
      (name) =>
        byRegion.get(name) ?? {
          region: name,
          orders: 0,
          pending_units: 0,
          proposed_units: 0,
          uncovered_units: 0,
          attention_orders: 0,
          modeled_freight_inr: 0,
        },
    );
  }, [result?.regions]);

  const selectedOrder =
    orders?.data.find((row) => row.order_id === selectedId) ?? null;

  const { mapMarkers, mapLines } = useMemo(() => {
    const rows = orders?.data ?? [];
    const markers: MapMarkerSpec[] = [];
    const lines: MapLineSpec[] = [];

    for (const row of rows) {
      if (row.dest_lat == null || row.dest_lng == null) {
        continue;
      }
      markers.push({
        id: `order-${row.order_id}`,
        lat: Number(row.dest_lat),
        lng: Number(row.dest_lng),
        label: `${row.order_id} · ${row.destination_brewer}`,
        badgeText: row.status,
        sublabel: t`${row.region} · Pending ${row.pending_units} · Proposed ${row.allocated_units}`,
        color: statusColor(row.status),
        radius: row.order_id === selectedId ? 10 : 7,
        selected: row.order_id === selectedId,
        onClick: () => setSelectedId(row.order_id),
      });
    }

    if (
      selectedOrder &&
      selectedOrder.allocated_units > 0 &&
      selectedOrder.src_lat != null &&
      selectedOrder.src_lng != null &&
      selectedOrder.dest_lat != null &&
      selectedOrder.dest_lng != null
    ) {
      markers.push({
        id: `sel-src-${selectedOrder.order_id}`,
        lat: Number(selectedOrder.src_lat),
        lng: Number(selectedOrder.src_lng),
        label: `Source: ${selectedOrder.source_hub}`,
        badgeText: selectedOrder.src_role || "Source",
        sublabel: t`Proposes ${selectedOrder.allocated_units} ${selectedOrder.keg_size} kegs via ${selectedOrder.carrier}`,
        color: "#2563EB",
        radius: 10,
        selected: true,
      });

      lines.push({
        id: `line-${selectedOrder.order_id}`,
        fromLat: Number(selectedOrder.src_lat),
        fromLng: Number(selectedOrder.src_lng),
        toLat: Number(selectedOrder.dest_lat),
        toLng: Number(selectedOrder.dest_lng),
        color: "#2563EB",
        dashed: true,
        highlighted: true,
        label: `${selectedOrder.source_hub} → ${selectedOrder.destination_brewer} (${selectedOrder.distance_km} km modeled)`,
      });
    }

    return { mapMarkers: markers, mapLines: lines };
  }, [orders, selectedId, selectedOrder]);

  return (
    <Box className={styles.page}>
      <Stack gap="md">
        <section className={styles.masthead}>
          <div className={styles.mastheadContent}>
            <Text className={styles.kicker}>{t`Planning desk`}</Text>
            <Title order={1} className={styles.title}>
              {t`Four-region control tower`}
            </Title>
            <Text c="text-secondary" mt="xs" maw={680}>
              {t`Read the proposed plan by region, then inspect an order's proposed sources, split journeys and evaluated alternatives. These are proposals, not live shipments or fleet bookings.`}
            </Text>
          </div>
          <Group className={styles.mastheadActions} gap="xs">
            <Button
              variant="default"
              onClick={() => navigate(`/operations/orders?${pinned}`)}
            >
              {t`Review orders`}
            </Button>
            <Button
              onClick={() => navigate(`/operations/exceptions?${pinned}`)}
            >
              {t`Review exceptions`}
            </Button>
          </Group>
        </section>

        {error ? (
          <Box className={styles.surface} p="md" role="alert">
            <Group justify="space-between" wrap="wrap">
              <Text c="error" fw={600}>
                {t`Could not load the planning overview.`}
              </Text>
              <Button onClick={() => setAttempt((previous) => previous + 1)}>
                {t`Retry`}
              </Button>
            </Group>
          </Box>
        ) : !result || !kpis ? (
          <Box className={styles.surface} p="xl">
            <Text role="status" c="text-secondary">
              {t`Loading the current planning snapshot…`}
            </Text>
          </Box>
        ) : (
          <>
            <SimulationBanner
              run={result.run}
              disclosures={result.disclosures}
            />

            <div className={styles.contextStrip}>
              <Badge variant="light" color="brand">
                {t`Planning snapshot`}
              </Badge>
              <Text size="sm">
                {t`As of ${result.run.as_of_date} · proposed routes are not live shipment tracking.`}
              </Text>
            </div>

            <section aria-labelledby="coverage-heading">
              <div className={styles.sectionHeader}>
                <div>
                  <Title order={3} id="coverage-heading">
                    {t`Coverage, not dispatch status`}
                  </Title>
                  <Text c="text-secondary" size="sm">
                    {t`Use these quantities to decide where planners should investigate first.`}
                  </Text>
                </div>
                <Button
                  variant="subtle"
                  size="sm"
                  onClick={() => navigate(`/dashboard/23`)}
                >
                  {t`Open analytics dashboard`}
                </Button>
              </div>
              <div className={styles.metricGrid}>
                <div className={styles.metric}>
                  <Text size="sm" c="text-secondary">
                    {t`Pending kegs`}
                  </Text>
                  <Text className={styles.metricValue} fw={700}>
                    {number.format(kpis.pending_units)}
                  </Text>
                </div>
                <div className={`${styles.metric} ${styles.metricPositive}`}>
                  <Text size="sm" c="text-secondary">
                    {t`Proposed kegs`}
                  </Text>
                  <Text className={styles.metricValue} fw={700}>
                    {number.format(kpis.proposed_units)}
                  </Text>
                </div>
                <div className={styles.metric}>
                  <Text size="sm" c="text-secondary">
                    {t`Proposed on-time kegs`}
                  </Text>
                  <Text className={styles.metricValue} fw={700}>
                    {number.format(kpis.on_time_units)}
                  </Text>
                </div>
                <div className={`${styles.metric} ${styles.metricAttention}`}>
                  <Text size="sm" c="text-secondary">
                    {t`Uncovered kegs`}
                  </Text>
                  <Text className={styles.metricValue} fw={700}>
                    {number.format(kpis.uncovered_units)}
                  </Text>
                </div>
                <div className={styles.metric}>
                  <Text size="sm" c="text-secondary">
                    {t`Modeled freight`}
                  </Text>
                  <Text className={styles.metricValue} fw={700}>
                    {modeledMoney(kpis.estimated_freight_inr)}
                  </Text>
                </div>
              </div>
            </section>

            <section aria-labelledby="regions-heading">
              <div className={styles.sectionHeader}>
                <div>
                  <Title order={3} id="regions-heading">
                    {t`Four-region view`}
                  </Title>
                  <Text c="text-secondary" size="sm">
                    {t`Region totals cover the full pinned run. Select a region to narrow the order table and schematic map below.`}
                  </Text>
                </div>
                {region && (
                  <Button
                    variant="subtle"
                    size="sm"
                    onClick={() => setRegion("")}
                  >
                    {t`Show all regions`}
                  </Button>
                )}
              </div>
              <div className={styles.regionGrid}>
                {regionCards.map((entry) => {
                  const active = region === entry.region;
                  return (
                    <button
                      key={entry.region}
                      type="button"
                      aria-pressed={active}
                      className={`${styles.regionCard} ${active ? styles.regionCardActive : ""}`}
                      onClick={() =>
                        setRegion((previous) =>
                          previous === entry.region ? "" : entry.region,
                        )
                      }
                    >
                      <Flex justify="space-between" align="center" gap="xs">
                        <Text fw={700}>{entry.region}</Text>
                        <Badge variant="light" color={active ? "brand" : "neutral"}>
                          {t`${number.format(entry.orders)} orders`}
                        </Badge>
                      </Flex>
                      <Text size="xs" c="text-secondary" mt={6}>
                        {t`Pending ${number.format(entry.pending_units)} · Proposed ${number.format(entry.proposed_units)}`}
                      </Text>
                      <Text size="sm" fw={600} mt={6}>
                        {t`${number.format(entry.uncovered_units)} uncovered`}
                        <Text span size="xs" c="text-secondary" fw={400}>
                          {t` · ${number.format(entry.attention_orders)} need attention`}
                        </Text>
                      </Text>
                      <Text size="xs" c="text-secondary" mt={6}>
                        {t`Modeled freight ${modeledMoney(entry.modeled_freight_inr)}`}
                      </Text>
                    </button>
                  );
                })}
              </div>
            </section>

            <section
              className={styles.surface}
              aria-labelledby="orders-map-heading"
            >
              <Box p="lg">
                <div className={styles.sectionHeader}>
                  <div>
                    <Title order={3} id="orders-map-heading">
                      {t`Orders and proposed journeys`}
                    </Title>
                    <Text c="text-secondary" size="sm">
                      {t`Select a row or map pin to inspect the proposed source, split lines and evaluated alternatives. Lines are schematic connections, not road routes or live GPS.`}
                    </Text>
                  </div>
                  <Badge variant="light">{region || t`All regions`}</Badge>
                </div>

                {ordersError ? (
                  <Flex justify="space-between" align="center" gap="sm" wrap="wrap">
                    <Text size="sm" c="error" fw={600}>
                      {t`Could not load the regional order table.`}
                    </Text>
                    <Button
                      size="xs"
                      variant="default"
                      onClick={() => setOrdersAttempt((value) => value + 1)}
                    >
                      {t`Retry`}
                    </Button>
                  </Flex>
                ) : ordersLoading && !orders ? (
                  <Text size="sm" c="text-secondary" role="status">
                    {t`Loading regional orders and the schematic map…`}
                  </Text>
                ) : !orders || orders.data.length === 0 ? (
                  <Flex justify="space-between" align="center" gap="sm" wrap="wrap">
                    <Text size="sm" c="text-secondary">
                      {t`No orders in this region for the pinned plan.`}
                    </Text>
                    {region && (
                      <Button
                        size="xs"
                        variant="default"
                        onClick={() => setRegion("")}
                      >
                        {t`Show all regions`}
                      </Button>
                    )}
                  </Flex>
                ) : (
                  <>
                    <FulfillmentMap
                      markers={mapMarkers}
                      lines={mapLines}
                      height={360}
                      fitKey={selectedOrder?.order_id || `tower-${region || "all"}`}
                      title={t`Four-region proposed network`}
                      subtitle={t`Pins show orders in this view. Select an order to inspect its schematic connection; lines are not road GPS routes.`}
                      legendItems={[
                        { label: t`Selected Source Hub`, color: "#2563EB" },
                        { label: t`Fully covered`, color: "#16A34A" },
                        { label: t`Partially covered`, color: "#D97706" },
                        { label: t`Needs attention`, color: "#DC2626" },
                      ]}
                    />

                    <Box className={styles.tableSurface} mt="md">
                      <table className={styles.dataTable}>
                        <thead>
                          <tr>
                            <th>{t`Order ID`}</th>
                            <th>{t`Brewer`}</th>
                            <th>{t`Region`}</th>
                            <th>{t`Needed by`}</th>
                            <th style={{ textAlign: "right" }}>{t`Pending`}</th>
                            <th style={{ textAlign: "right" }}>{t`Proposed`}</th>
                            <th style={{ textAlign: "right" }}>{t`Uncovered`}</th>
                            <th>{t`Proposed source`}</th>
                            <th>{t`Status`}</th>
                            <th style={{ textAlign: "right" }}>{t`Modeled freight`}</th>
                            <th>{t`Action`}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {orders.data.map((row: OrderQueueItem) => {
                            const selected = row.order_id === selectedId;
                            return (
                              <tr
                                key={row.allocation_id}
                                onClick={() => setSelectedId(row.order_id)}
                                className={`${styles.selectableRow} ${selected ? styles.selectedRow : ""}`}
                              >
                                <td style={{ fontWeight: 600 }}>
                                  {row.order_id}
                                </td>
                                <td>{row.destination_brewer}</td>
                                <td>{row.region}</td>
                                <td>{String(row.needed_by).slice(0, 10)}</td>
                                <td style={{ textAlign: "right" }}>
                                  {number.format(row.pending_units)}
                                </td>
                                <td style={{ textAlign: "right" }}>
                                  {number.format(row.allocated_units)}
                                </td>
                                <td
                                  style={{
                                    textAlign: "right",
                                    color:
                                      row.uncovered_units > 0
                                        ? "#B45309"
                                        : undefined,
                                    fontWeight:
                                      row.uncovered_units > 0 ? 600 : undefined,
                                  }}
                                >
                                  {number.format(row.uncovered_units)}
                                </td>
                                <td>
                                  {row.allocated_units > 0
                                    ? row.source_hub
                                    : t`—`}
                                </td>
                                <td>
                                  <StatusBadge status={row.status} />
                                </td>
                                <td style={{ textAlign: "right" }}>
                                  {row.allocated_units > 0
                                    ? modeledMoney(row.freight_cost_inr)
                                    : t`—`}
                                </td>
                                <td>
                                  <Button
                                    size="xs"
                                    variant="subtle"
                                    onClick={(event) => {
                                      event.stopPropagation();
                                      setSelectedId(row.order_id);
                                    }}
                                  >
                                    {t`Inspect`}
                                  </Button>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </Box>

                    {orders.data.length >= 100 && (
                      <Text size="xs" c="text-secondary" mt="xs">
                        {t`Showing the first 100 orders in this view. Region totals above cover the full pinned run.`}
                      </Text>
                    )}

                    {selectedOrder && (
                      <Box mt="md">
                        <SelectedOrderPanel
                          order={selectedOrder}
                          runId={result.run.run_id}
                          onOpenOrder={() =>
                            navigate(
                              `/operations/orders/${encodeURIComponent(selectedOrder.order_id)}?${pinned}`,
                            )
                          }
                        />
                      </Box>
                    )}
                  </>
                )}
              </Box>
            </section>

            <section
              className={styles.surface}
              aria-labelledby="decision-heading"
            >
              <Box p="lg">
                <div className={styles.sectionHeader}>
                  <div>
                    <Title order={3} id="decision-heading">
                      {t`Planner's next decisions`}
                    </Title>
                    <Text c="text-secondary" size="sm">
                      {t`Start with the orders that have the largest proposed shortfall. Pending = Proposed + Uncovered.`}
                    </Text>
                  </div>
                  <Button
                    variant="default"
                    onClick={() => navigate(`/operations/exceptions?${pinned}`)}
                  >
                    {t`Open exception queue`}
                  </Button>
                </div>
                {result.top_exceptions.length === 0 ? (
                  <Text c="text-secondary">
                    {t`No exceptions in this plan.`}
                  </Text>
                ) : (
                  <Stack gap={0}>
                    {result.top_exceptions.map((order) => (
                      <Group
                        key={order.order_id}
                        justify="space-between"
                        py="sm"
                        style={{
                          borderTop:
                            "1px solid var(--mb-color-border-neutral-subtle)",
                        }}
                      >
                        <Button
                          variant="subtle"
                          px={0}
                          onClick={() =>
                            navigate(
                              `/operations/orders/${encodeURIComponent(order.order_id)}?${pinned}`,
                            )
                          }
                        >
                          {`${order.order_id} · ${order.destination_brewer}`}
                        </Button>
                        <Badge color="warning" variant="light">
                          {t`${number.format(order.uncovered_units)} uncovered kegs`}
                        </Badge>
                      </Group>
                    ))}
                  </Stack>
                )}
              </Box>
            </section>

            {result.modeled_savings_inr != null && (
              <Box className={styles.contextStrip}>
                <Text fw={700}>{t`Modeled freight comparison`}</Text>
                <Text size="sm">
                  {t`Freight savings versus the source-role preference plan: ${money.format(result.modeled_savings_inr)}. Both plans propose the same on-time quantity for each order.`}
                </Text>
              </Box>
            )}
          </>
        )}
      </Stack>
    </Box>
  );
}
