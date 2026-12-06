import { useCallback, useEffect, useState } from "react";
import { t } from "ttag";

import { useNavigate, useSearchParams } from "metabase/router";
import {
  Box,
  Button,
  Flex,
  Group,
  Select,
  Text,
  TextInput,
  Title,
} from "metabase/ui";

import styles from "../OperationsWorkspace.module.css";
import { fetchOperationsExceptions } from "../api";
import { SimulationBanner } from "../components/SimulationBanner";
import { StatusBadge } from "../components/StatusBadge";
import type { OrdersListResponse } from "../types";

function ordersUrl(runId?: string): string {
  const base = "/operations/orders";
  return runId ? `${base}?run_id=${encodeURIComponent(runId)}` : base;
}

function orderDetailUrl(orderId: string, runId?: string): string {
  const base = `/operations/orders/${encodeURIComponent(orderId)}`;
  return runId ? `${base}?run_id=${encodeURIComponent(runId)}` : base;
}

export function ExceptionsPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const q = searchParams.get("q") || "";
  const region = searchParams.get("region") || "";
  const sort = searchParams.get("sort") || "severity";
  const runId = searchParams.get("run_id") || undefined;
  const offset = Math.max(0, Number(searchParams.get("offset") || "0") || 0);
  const limit = 50;

  const [searchInput, setSearchInput] = useState(q);
  const [data, setData] = useState<OrdersListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    setSearchInput(q);
  }, [q]);

  useEffect(() => {
    const resolvedRunId = data?.run.run_id;
    if (runId || !resolvedRunId) {
      return;
    }

    const next = new URLSearchParams(searchParams);
    next.set("run_id", resolvedRunId);
    setSearchParams(next, { replace: true });
  }, [data?.run.run_id, runId, searchParams, setSearchParams]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchOperationsExceptions({
      limit,
      offset,
      region: region || undefined,
      q: q || undefined,
      sort: sort || undefined,
      runId,
    })
      .then((res) => {
        if (!cancelled) {
          setData(res);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : t`Unable to load exceptions.`,
          );
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [q, region, sort, offset, reloadTick, runId]);

  const updateParam = useCallback(
    (key: string, val: string) => {
      const next = new URLSearchParams(searchParams);
      if (!val) {
        next.delete(key);
      } else {
        next.set(key, val);
      }
      if (key !== "offset") {
        next.delete("offset");
      }
      setSearchParams(next);
    },
    [searchParams, setSearchParams],
  );

  const pinnedRunId = runId || data?.run.run_id;

  const clearFilters = useCallback(() => {
    setSearchInput("");
    const next = new URLSearchParams();
    if (pinnedRunId) {
      next.set("run_id", pinnedRunId);
    }
    setSearchParams(next);
  }, [pinnedRunId, setSearchParams]);

  return (
    <Box className={styles.page}>
      <section className={styles.masthead}>
        <div className={styles.mastheadContent}>
          <Text className={styles.kicker}>{t`Decision queue`}</Text>
          <Title
            order={1}
            className={styles.title}
          >{t`Exceptions and shortfalls`}</Title>
          <Text size="sm" c="text-secondary" mt="xs">
            {t`Work the highest-consequence uncovered demand and deadline risk first. Each row opens the evidence behind the proposed plan.`}
          </Text>
        </div>
        <Button
          className={styles.mastheadActions}
          variant="default"
          onClick={() => navigate(ordersUrl(pinnedRunId))}
        >
          {t`Back to all orders`}
        </Button>
      </section>

      <Box mt="md">
        <SimulationBanner run={data?.run} disclosures={data?.disclosures} />
      </Box>

      {data && (
        <Box className={styles.surfaceSecondary} p="md" mb="md">
          <Text size="sm" fw={600} mb={4}>{t`How to read this queue`}</Text>
          <Text size="xs" c="text-secondary">
            {t`Uncovered is the portion of pending kegs not assigned by this plan: Pending = Proposed + Uncovered. An order can still appear with 0 uncovered kegs when its modeled route misses the needed-by date.`}
          </Text>
          <Text size="xs" c="text-secondary" mt={4}>
            {t`Plan reason is the explanation saved with this planning run. It is not confirmation of live stock, reservation, carrier capacity, or booking; open an order to review its modeled source and evidence.`}
          </Text>
          <Text size="xs" c="text-secondary" mt={4}>
            {t`Search matches order ID, destination brewer, or the saved plan reason in this queue. It does not search source, carrier, or alternative-evidence details.`}
          </Text>
          {data.run.horizon_truncated &&
            (data.run.orders_outside_horizon ?? 0) > 0 && (
              <Text size="xs" c="text-secondary" mt={4}>
                {t`${(data.run.orders_outside_horizon ?? 0).toLocaleString()} open orders fall outside this plan's horizon and are not included in this queue.`}
              </Text>
            )}
          <Text size="xs" c="text-secondary" mt={4}>
            {t`This queue is pinned to the plan snapshot as of ${data.run.as_of_date}; filtering, paging, and opening an order keep that snapshot.`}
          </Text>
        </Box>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          updateParam("q", searchInput.trim());
        }}
      >
        <Flex className={styles.filterBar} mb="md" wrap="wrap">
          <TextInput
            label={t`Search order, destination brewer, or plan reason`}
            placeholder={t`e.g. ORD-000663 or unavailable lane`}
            value={searchInput}
            onChange={(e) => setSearchInput(e.currentTarget.value)}
            style={{ minWidth: 230 }}
          />
          <Button type="submit" variant="filled">
            {t`Search`}
          </Button>
          <Select
            label={t`Region`}
            placeholder={t`All regions`}
            clearable
            value={region || null}
            onChange={(val) => updateParam("region", val || "")}
            data={["North", "South", "East", "West"]}
          />
          <Select
            label={t`Sort by`}
            value={sort}
            onChange={(val) => updateParam("sort", val || "severity")}
            data={[
              { value: "severity", label: t`Severity (Uncovered first)` },
              { value: "due_asc", label: t`Due date (Earliest first)` },
              {
                value: "uncovered_desc",
                label: t`Uncovered kegs (High to low)`,
              },
            ]}
          />
        </Flex>
      </form>

      {error && (
        <Box
          p="md"
          mb="md"
          style={{ border: "1px solid var(--mb-color-error)", borderRadius: 8 }}
        >
          <Flex justify="space-between" align="center" gap="sm" wrap="wrap">
            <Text c="error" fw={600}>
              {error}
            </Text>
            <Button
              size="xs"
              variant="default"
              onClick={() => setReloadTick((v) => v + 1)}
            >
              {t`Retry`}
            </Button>
          </Flex>
        </Box>
      )}

      {loading ? (
        <Text size="sm" c="text-secondary">{t`Loading exceptions...`}</Text>
      ) : !data || data.data.length === 0 ? (
        <Box
          p="xl"
          style={{
            border: "1px dashed var(--mb-color-border)",
            borderRadius: 8,
          }}
        >
          <Flex justify="space-between" align="center" gap="sm" wrap="wrap">
            <Text
              size="sm"
              c="text-secondary"
            >{t`No exceptions match the selected filters.`}</Text>
            <Group gap="xs">
              <Button size="xs" variant="default" onClick={clearFilters}>
                {t`Clear filters`}
              </Button>
              <Button
                size="xs"
                variant="subtle"
                onClick={() => navigate(ordersUrl(pinnedRunId))}
              >
                {t`Return to Orders`}
              </Button>
            </Group>
          </Flex>
        </Box>
      ) : (
        <>
          <div className={styles.queueHeader}>
            <Text size="xs" c="text-secondary">
              {t`Showing ${offset + 1}–${offset + data.data.length} of ${data.total_matching.toLocaleString()} exception orders`}
            </Text>
            <Text size="xs" c="text-secondary">
              {sort === "severity"
                ? t`Sorted by severity`
                : t`Sorted by your selected priority`}
            </Text>
          </div>
          <Box className={styles.tableSurface}>
            <table className={styles.dataTable}>
              <thead>
                <tr
                  style={{
                    borderBottom: "1px solid var(--mb-color-border)",
                    textAlign: "left",
                  }}
                >
                  <th style={{ padding: "8px 10px" }}>{t`Order ID`}</th>
                  <th style={{ padding: "8px 10px" }}>{t`Brewer`}</th>
                  <th style={{ padding: "8px 10px" }}>{t`Region`}</th>
                  <th style={{ padding: "8px 10px" }}>{t`Size`}</th>
                  <th style={{ padding: "8px 10px" }}>{t`Needed by`}</th>
                  <th
                    style={{ padding: "8px 10px", textAlign: "right" }}
                  >{t`Pending`}</th>
                  <th
                    style={{ padding: "8px 10px", textAlign: "right" }}
                  >{t`Proposed`}</th>
                  <th style={{ padding: "8px 10px", textAlign: "right" }}>
                    {t`Uncovered (Pending − Proposed)`}
                  </th>
                  <th style={{ padding: "8px 10px" }}>{t`Status`}</th>
                  <th style={{ padding: "8px 10px" }}>{t`Plan reason`}</th>
                  <th style={{ padding: "8px 10px" }}>{t`Action`}</th>
                </tr>
              </thead>
              <tbody>
                {data.data.map((row) => (
                  <tr
                    key={row.allocation_id}
                    style={{ borderBottom: "1px solid var(--mb-color-border)" }}
                  >
                    <td style={{ padding: "8px 10px", fontWeight: 600 }}>
                      {row.order_id}
                    </td>
                    <td style={{ padding: "8px 10px" }}>
                      {row.destination_brewer}
                    </td>
                    <td style={{ padding: "8px 10px" }}>{row.region}</td>
                    <td style={{ padding: "8px 10px" }}>{row.keg_size}</td>
                    <td style={{ padding: "8px 10px" }}>
                      {String(row.needed_by).slice(0, 10)}
                    </td>
                    <td style={{ padding: "8px 10px", textAlign: "right" }}>
                      {row.pending_units.toLocaleString()}
                    </td>
                    <td style={{ padding: "8px 10px", textAlign: "right" }}>
                      {row.allocated_units.toLocaleString()}
                    </td>
                    <td
                      style={{
                        padding: "8px 10px",
                        textAlign: "right",
                        fontWeight: 700,
                      }}
                    >
                      {row.uncovered_units.toLocaleString()}
                    </td>
                    <td style={{ padding: "8px 10px" }}>
                      <StatusBadge status={row.status} />
                    </td>
                    <td style={{ padding: "8px 10px" }}>{row.explanation}</td>
                    <td style={{ padding: "8px 10px" }}>
                      <Button
                        size="xs"
                        variant="default"
                        onClick={() =>
                          navigate(orderDetailUrl(row.order_id, pinnedRunId))
                        }
                      >
                        {t`Open order`}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Box>
          <Flex justify="space-between" align="center" mt="md">
            <Button
              variant="default"
              disabled={offset === 0}
              onClick={() =>
                updateParam("offset", String(Math.max(0, offset - limit)))
              }
            >
              {t`Previous`}
            </Button>
            <Button
              variant="default"
              disabled={offset + data.data.length >= data.total_matching}
              onClick={() => updateParam("offset", String(offset + limit))}
            >
              {t`Next`}
            </Button>
          </Flex>
        </>
      )}
    </Box>
  );
}
