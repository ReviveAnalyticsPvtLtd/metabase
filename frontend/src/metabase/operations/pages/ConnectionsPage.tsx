import { type ReactNode, useCallback, useEffect, useState } from "react";
import { t } from "ttag";

import {
  Badge,
  Box,
  Button,
  Code,
  Flex,
  Group,
  Text,
  Textarea,
  Title,
} from "metabase/ui";

import { detectRestSchema, fetchConnections } from "../api";
import type {
  ConnectionsResponse,
  ConnectorStatus,
  ConnectorTypeId,
  DatabaseGateway,
  DetectSchemaResponse,
  McpServer,
  RestApiConnector,
} from "../types";

type TabId = ConnectorTypeId;

function tabLabel(id: TabId): string {
  if (id === "database") {
    return t`Database gateway`;
  }
  if (id === "mcp") {
    return t`MCP servers`;
  }
  return t`REST APIs`;
}

const TAB_IDS: readonly TabId[] = ["database", "mcp", "rest"];

const SAMPLE_PAYLOAD = `[
  {
    "orderId": "SO-1042",
    "customer": { "name": "Pine Brewery", "region": "North" },
    "amount": 12450.50,
    "orderedOn": "2026-12-18",
    "priority": true,
    "lines": [{ "sku": "KEG-50", "qty": 40 }]
  }
]`;

function statusColor(status: ConnectorStatus): "positive" | "warning" {
  return status === "placeholder" ? "warning" : "positive";
}

function statusLabel(status: ConnectorStatus): string {
  if (status === "connected") {
    return t`Connected`;
  }
  if (status === "available") {
    return t`Available`;
  }
  return t`Placeholder`;
}

function StatusBadge({ status }: { status: ConnectorStatus }) {
  return (
    <Badge color={statusColor(status)} variant="light">
      {statusLabel(status)}
    </Badge>
  );
}

function Card({ children }: { children: ReactNode }) {
  return (
    <Box
      p="md"
      style={{
        border: "1px solid var(--mb-color-border-neutral)",
        borderRadius: 10,
        backgroundColor: "var(--mb-color-background_surface-primary)",
        flex: "1 1 300px",
      }}
    >
      {children}
    </Box>
  );
}

function DatabaseGatewayTab({ gateways }: { gateways: DatabaseGateway[] }) {
  if (gateways.length === 0) {
    return (
      <Text c="text-secondary">
        {t`No databases are registered yet. Add one under Admin settings → Databases to use it as a gateway.`}
      </Text>
    );
  }
  return (
    <Flex gap="md" wrap="wrap" data-testid="database-gateway-list">
      {gateways.map((gw) => (
        <Card key={gw.id}>
          <Group justify="space-between" mb="xs">
            <Text fw={600}>{gw.name}</Text>
            <StatusBadge status="connected" />
          </Group>
          <Text size="sm" c="text-secondary">
            {t`Engine:`} {gw.engine ?? t`unknown`}
            {gw.is_sample ? t` · sample dataset` : ""}
          </Text>
        </Card>
      ))}
    </Flex>
  );
}

function McpTab({ servers }: { servers: McpServer[] }) {
  return (
    <Box>
      <Text size="sm" c="text-secondary" mb="md">
        {t`MCP connectors let the assistant call tools that expose an MCP endpoint. The model reads any JSON shape natively, so no schema mapping is needed. Connections are placeholders until an MCP endpoint and credentials are approved.`}
      </Text>
      <Flex gap="md" wrap="wrap" data-testid="mcp-server-list">
        {servers.map((srv) => (
          <Card key={srv.id}>
            <Group justify="space-between" mb="xs">
              <Text fw={600}>{srv.name}</Text>
              <StatusBadge status={srv.status} />
            </Group>
            <Text size="sm" mb="xs">
              {srv.summary}
            </Text>
            <Text size="xs" c="text-secondary">
              {t`Category:`} {srv.category} · {t`Transport:`} {srv.transport} ·{" "}
              {t`Auth:`} {srv.auth}
            </Text>
            <Group gap={4} mt="sm" wrap="wrap">
              {srv.tools.map((tool) => (
                <Code key={tool}>{tool}</Code>
              ))}
            </Group>
            <Button mt="md" variant="default" disabled>
              {t`Configure (coming soon)`}
            </Button>
          </Card>
        ))}
      </Flex>
    </Box>
  );
}

function RestTab({ apis }: { apis: RestApiConnector[] }) {
  const [sample, setSample] = useState<string>(SAMPLE_PAYLOAD);
  const [detecting, setDetecting] = useState(false);
  const [result, setResult] = useState<DetectSchemaResponse | null>(null);
  const [detectError, setDetectError] = useState<string | null>(null);

  const handleDetect = useCallback(async () => {
    setDetecting(true);
    setDetectError(null);
    try {
      const res = await detectRestSchema(sample);
      setResult(res);
    } catch (err) {
      setResult(null);
      setDetectError(
        err instanceof Error ? err.message : t`Could not detect schema.`,
      );
    } finally {
      setDetecting(false);
    }
  }, [sample]);

  return (
    <Box>
      <Text size="sm" c="text-secondary" mb="md">
        {t`Legacy tools without MCP support: each provider uses different auth and payload shapes. Paste a sample JSON response and we infer column names and PostgreSQL types so nested data lands as typed columns. No outbound request is made from this page.`}
      </Text>
      <Flex gap="md" wrap="wrap" data-testid="rest-api-list">
        {apis.map((api) => (
          <Card key={api.id}>
            <Group justify="space-between" mb="xs">
              <Text fw={600}>{api.name}</Text>
              <StatusBadge status={api.status} />
            </Group>
            <Text size="sm" mb="xs">
              {api.summary}
            </Text>
            <Text size="xs" c="text-secondary">
              {t`Category:`} {api.category} · {t`Auth:`} {api.auth} ·{" "}
              <Code>{api.sample_path}</Code>
            </Text>
            <Button mt="md" variant="default" disabled>
              {t`Configure (coming soon)`}
            </Button>
          </Card>
        ))}
      </Flex>

      <Box
        mt="xl"
        p="md"
        style={{
          border: "1px solid var(--mb-color-border-neutral)",
          borderRadius: 10,
        }}
      >
        <Title order={4} mb="xs">
          {t`Auto-detect schema from a sample payload`}
        </Title>
        <Text size="sm" c="text-secondary" mb="sm">
          {t`Paste one JSON object or an array of objects. Nested objects are flattened one level; deeper nesting becomes jsonb.`}
        </Text>
        <Textarea
          aria-label={t`Sample JSON payload`}
          value={sample}
          onChange={(e) => setSample(e.currentTarget.value)}
          minRows={8}
          autosize
          styles={{ input: { fontFamily: "monospace", fontSize: 12 } }}
        />
        <Group mt="sm">
          <Button onClick={handleDetect} loading={detecting}>
            {t`Detect schema`}
          </Button>
        </Group>
        {detectError && (
          <Text c="error" mt="sm" fw={600}>
            {detectError}
          </Text>
        )}
        {result && (
          <Box mt="md" data-testid="detected-schema">
            <Text fw={600} mb="xs">
              {t`Detected`} {result.columns.length} {t`columns from`}{" "}
              {result.object_count} {t`objects`}
            </Text>
            <Box
              component="table"
              style={{ width: "100%", borderCollapse: "collapse" }}
            >
              <thead>
                <tr>
                  <th align="left">{t`Source path`}</th>
                  <th align="left">{t`Column`}</th>
                  <th align="left">{t`PostgreSQL type`}</th>
                  <th align="left">{t`Nullable`}</th>
                  <th align="left">{t`Sample`}</th>
                </tr>
              </thead>
              <tbody>
                {result.columns.map((col) => (
                  <tr key={col.source_path}>
                    <td>
                      <Code>{col.source_path}</Code>
                    </td>
                    <td>{col.column}</td>
                    <td>
                      <Badge variant="light" style={{ textTransform: "none" }}>
                        {col.type}
                      </Badge>
                    </td>
                    <td>{col.nullable ? t`Yes` : t`No`}</td>
                    <td>
                      <Text size="xs" c="text-secondary">
                        {col.sample ?? "—"}
                      </Text>
                    </td>
                  </tr>
                ))}
              </tbody>
            </Box>
            <Text fw={600} mt="md" mb="xs">
              {t`Proposed DDL`}
            </Text>
            <Code block>{result.ddl}</Code>
          </Box>
        )}
      </Box>
    </Box>
  );
}

export function ConnectionsPage() {
  const [data, setData] = useState<ConnectionsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId>("database");

  useEffect(() => {
    let cancelled = false;
    fetchConnections()
      .then((res) => {
        if (!cancelled) {
          setData(res);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : t`Unable to load connections.`,
          );
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Box p="lg" maw={1440} mx="auto">
      <Flex justify="space-between" align="center" mb="sm" wrap="wrap" gap="sm">
        <div>
          <Title order={2}>{t`Connections`}</Title>
          <Text size="sm" c="text-secondary">
            {t`Connect NubrixAI to your enterprise tools: databases, MCP servers, and legacy REST APIs.`}
          </Text>
        </div>
      </Flex>

      {error && (
        <Box
          p="md"
          mb="md"
          style={{
            border: "1px solid var(--mb-color-error)",
            borderRadius: 8,
          }}
        >
          <Text c="error" fw={600}>
            {error}
          </Text>
        </Box>
      )}

      {loading ? (
        <Text size="sm" c="text-secondary">
          {t`Loading connectors...`}
        </Text>
      ) : (
        data && (
          <>
            <Flex gap="md" mb="lg" wrap="wrap">
              {data.connector_types.map((ct) => (
                <Box
                  key={ct.id}
                  p="md"
                  style={{
                    flex: "1 1 260px",
                    border:
                      tab === ct.id
                        ? "2px solid var(--mb-color-brand)"
                        : "1px solid var(--mb-color-border-neutral)",
                    borderRadius: 10,
                    cursor: "pointer",
                  }}
                  role="button"
                  tabIndex={0}
                  aria-pressed={tab === ct.id}
                  onClick={() => setTab(ct.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setTab(ct.id);
                    }
                  }}
                >
                  <Group justify="space-between" mb={4}>
                    <Text fw={600}>{ct.name}</Text>
                    <StatusBadge status={ct.status} />
                  </Group>
                  <Text size="sm" c="text-secondary">
                    {ct.summary}
                  </Text>
                </Box>
              ))}
            </Flex>

            <Group gap="xs" mb="md" role="tablist">
              {TAB_IDS.map((id) => (
                <Button
                  key={id}
                  role="tab"
                  aria-selected={tab === id}
                  variant={tab === id ? "filled" : "default"}
                  onClick={() => setTab(id)}
                >
                  {tabLabel(id)}
                </Button>
              ))}
            </Group>

            {tab === "database" && (
              <DatabaseGatewayTab gateways={data.database_gateways} />
            )}
            {tab === "mcp" && <McpTab servers={data.mcp_servers} />}
            {tab === "rest" && <RestTab apis={data.rest_apis} />}
          </>
        )
      )}
    </Box>
  );
}
