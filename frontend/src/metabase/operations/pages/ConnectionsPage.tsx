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

import {
  deleteMcpConnector,
  deleteRestConnector,
  detectRestSchema,
  fetchConnections,
  saveMcpConnector,
  saveRestConnector,
  testAgentHarness,
  testMcpConnector,
  testRestConnector,
} from "../api";
import type {
  AgentHarness,
  ConnectionsResponse,
  HarnessClientConfig,
  ConnectorStatus,
  ConnectorTypeId,
  DatabaseGateway,
  DetectSchemaResponse,
  McpServer,
  ProbeResult,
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

function statusColor(
  status: ConnectorStatus,
): "positive" | "warning" | "negative" | "neutral" {
  if (status === "connected" || status === "available") {
    return "positive";
  }
  if (status === "error") {
    return "negative";
  }
  if (status === "disabled") {
    return "neutral";
  }
  return "warning";
}

function statusLabel(status: ConnectorStatus): string {
  if (status === "connected") {
    return t`Connected`;
  }
  if (status === "available") {
    return t`Available`;
  }
  if (status === "saved") {
    return t`Saved`;
  }
  if (status === "disabled") {
    return t`Disabled`;
  }
  if (status === "error") {
    return t`Unreachable`;
  }
  if (status === "template") {
    return t`Template`;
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

function probeMessage(probe: ProbeResult): string {
  if (probe.skipped && probe.message) {
    return probe.message;
  }
  if (probe.error) {
    return probe.error;
  }
  if (probe.ok) {
    return t`Reachable (HTTP ${probe.status ?? 200}).`;
  }
  if (probe.reachable) {
    return t`Endpoint responded (HTTP ${probe.status ?? "?"}). Authentication may still be required.`;
  }
  return t`Unreachable (HTTP ${probe.status ?? 0}).`;
}

function ProbeNote({ probe }: { probe: ProbeResult | null }) {
  if (!probe) {
    return null;
  }
  return (
    <Text
      size="sm"
      mt="sm"
      c={probe.ok || probe.reachable ? "text-primary" : "error"}
      data-testid="probe-result"
    >
      {probeMessage(probe)}
    </Text>
  );
}

function HarnessPanel({
  harness,
  clientConfig,
}: {
  harness: AgentHarness;
  clientConfig?: HarnessClientConfig;
}) {
  const [probing, setProbing] = useState(false);
  const [probe, setProbe] = useState<ProbeResult | null>(null);
  const [probeError, setProbeError] = useState<string | null>(null);

  const handleProbe = useCallback(async () => {
    setProbing(true);
    setProbeError(null);
    try {
      const res = await testAgentHarness();
      setProbe(res.agent_api_probe);
    } catch (err) {
      setProbe(null);
      setProbeError(err instanceof Error ? err.message : t`Harness probe failed.`);
    } finally {
      setProbing(false);
    }
  }, []);

  return (
    <Box
      mb="lg"
      p="md"
      data-testid="agent-harness"
      style={{
        border: "1px solid var(--mb-color-border-neutral)",
        borderRadius: 10,
      }}
    >
      <Group justify="space-between" mb="xs">
        <Title order={4}>{t`Agentic harness`}</Title>
        <StatusBadge
          status={harness.ai_features_enabled ? "available" : "disabled"}
        />
      </Group>
      <Text size="sm" c="text-secondary" mb="md">
        {t`This Metabase instance is the harness endpoint. Point Cursor, Claude, or the in-repo agent at the MCP URL. The Agent API is the headless surface those agents call.`}
      </Text>
      <Flex gap="md" wrap="wrap">
        <Card>
          <Group justify="space-between" mb="xs">
            <Text fw={600}>{harness.mcp.name}</Text>
            <StatusBadge status={harness.mcp.status} />
          </Group>
          <Text size="sm" mb="xs">
            {harness.mcp.summary}
          </Text>
          <Code block>{harness.mcp.url}</Code>
          <Text size="xs" c="text-secondary" mt="xs">
            {t`Auth:`} {harness.mcp.auth}
          </Text>
        </Card>
        <Card>
          <Group justify="space-between" mb="xs">
            <Text fw={600}>{harness.agent_api.name}</Text>
            <StatusBadge status={harness.agent_api.status} />
          </Group>
          <Text size="sm" mb="xs">
            {harness.agent_api.summary}
          </Text>
          <Code block>{harness.agent_api.base_url}</Code>
          <Group gap={4} mt="sm" wrap="wrap">
            {harness.agent_api.endpoints.map((endpoint) => (
              <Code key={endpoint.path}>
                {endpoint.method} {endpoint.path}
              </Code>
            ))}
          </Group>
          <Button mt="md" onClick={handleProbe} loading={probing}>
            {t`Test Agent API`}
          </Button>
          {probeError && (
            <Text c="error" mt="sm" fw={600}>
              {probeError}
            </Text>
          )}
          <ProbeNote probe={probe} />
        </Card>
      </Flex>
      {clientConfig && (
        <Box mt="md">
          <Text size="sm" fw={600} mb="xs">
            {t`Harness client config`}
          </Text>
          <Text size="xs" c="text-secondary" mb="xs">
            {t`Enabled MCP servers with a saved URL. Paste this into the agent client. Tokens are omitted here.`}
          </Text>
          <Code block data-testid="harness-config">
            {JSON.stringify(clientConfig, null, 2)}
          </Code>
        </Box>
      )}
    </Box>
  );
}

function McpTab({
  servers,
  harness,
  clientConfig,
  onChanged,
}: {
  servers: McpServer[];
  harness?: AgentHarness;
  clientConfig?: HarnessClientConfig;
  onChanged: () => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [editingId, setEditingId] = useState<string | undefined>();
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [probe, setProbe] = useState<ProbeResult | null>(null);

  const reset = () => {
    setName("");
    setUrl("");
    setToken("");
    setEditingId(undefined);
    setProbe(null);
    setFormError(null);
  };

  const handleSave = useCallback(async () => {
    setBusy(true);
    setFormError(null);
    try {
      await saveMcpConnector({
        id: editingId,
        name,
        url,
        token: token || undefined,
      });
      reset();
      await onChanged();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : t`Could not save MCP connector.`);
    } finally {
      setBusy(false);
    }
  }, [editingId, name, onChanged, token, url]);

  const handleTest = useCallback(async () => {
    setBusy(true);
    setFormError(null);
    try {
      const res = await testMcpConnector({
        id: editingId,
        url: url || undefined,
        token: token || undefined,
      });
      setProbe(res.probe);
      await onChanged();
    } catch (err) {
      setProbe(null);
      setFormError(err instanceof Error ? err.message : t`MCP probe failed.`);
    } finally {
      setBusy(false);
    }
  }, [editingId, onChanged, token, url]);

  return (
    <Box>
      {harness && (
        <HarnessPanel harness={harness} clientConfig={clientConfig} />
      )}
      <Text size="sm" c="text-secondary" mb="md">
        {t`External MCP servers are stored for this instance and probed with an initialize request. Tokens are saved locally and never returned to the browser.`}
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
            {srv.url && <Code block>{srv.url}</Code>}
            <Text size="xs" c="text-secondary" mt="xs">
              {t`Category:`} {srv.category} · {t`Transport:`} {srv.transport} ·{" "}
              {t`Auth:`} {srv.auth}
              {srv.has_token ? t` · token stored` : ""}
            </Text>
            <Group gap={4} mt="sm" wrap="wrap">
              {srv.tools.map((tool) => (
                <Code key={tool}>{tool}</Code>
              ))}
            </Group>
            {srv.url && (
              <Group mt="md">
                <Button
                  variant="default"
                  onClick={() => {
                    setEditingId(srv.id);
                    setName(srv.name);
                    setUrl(srv.url ?? "");
                    setToken("");
                    setProbe(srv.last_probe ?? null);
                  }}
                >
                  {t`Edit`}
                </Button>
                <Button
                  variant="subtle"
                  c="error"
                  onClick={async () => {
                    await deleteMcpConnector(srv.id);
                    await onChanged();
                  }}
                >
                  {t`Remove`}
                </Button>
              </Group>
            )}
          </Card>
        ))}
      </Flex>

      <Box
        mt="xl"
        p="md"
        data-testid="mcp-form"
        style={{
          border: "1px solid var(--mb-color-border-neutral)",
          borderRadius: 10,
        }}
      >
        <Title order={4} mb="xs">
          {editingId ? t`Edit MCP server` : t`Add MCP server`}
        </Title>
        <Text size="sm" c="text-secondary" mb="sm">
          {t`Use a streamable HTTP MCP URL, for example this instance's /api/metabase-mcp or an external server.`}
        </Text>
        <Textarea
          aria-label={t`MCP name`}
          placeholder={t`Name`}
          value={name}
          onChange={(e) => setName(e.currentTarget.value)}
          minRows={1}
          mb="sm"
        />
        <Textarea
          aria-label={t`MCP URL`}
          placeholder={t`https://host/api/metabase-mcp`}
          value={url}
          onChange={(e) => setUrl(e.currentTarget.value)}
          minRows={1}
          mb="sm"
        />
        <Textarea
          aria-label={t`MCP bearer token`}
          placeholder={
            editingId
              ? t`Bearer token (leave blank to keep the saved token)`
              : t`Bearer token (optional)`
          }
          value={token}
          onChange={(e) => setToken(e.currentTarget.value)}
          minRows={1}
        />
        <Group mt="sm">
          <Button onClick={handleSave} loading={busy} disabled={!name || !url}>
            {t`Save MCP server`}
          </Button>
          <Button variant="default" onClick={handleTest} loading={busy} disabled={!url && !editingId}>
            {t`Test connection`}
          </Button>
          {editingId && (
            <Button variant="subtle" onClick={reset}>
              {t`Cancel`}
            </Button>
          )}
        </Group>
        {formError && (
          <Text c="error" mt="sm" fw={600}>
            {formError}
          </Text>
        )}
        <ProbeNote probe={probe} />
      </Box>
    </Box>
  );
}

function RestTab({
  apis,
  onChanged,
}: {
  apis: RestApiConnector[];
  onChanged: () => Promise<void>;
}) {
  const [sample, setSample] = useState<string>(SAMPLE_PAYLOAD);
  const [detecting, setDetecting] = useState(false);
  const [result, setResult] = useState<DetectSchemaResponse | null>(null);
  const [detectError, setDetectError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [auth, setAuth] = useState("none");
  const [editingId, setEditingId] = useState<string | undefined>();
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [probe, setProbe] = useState<ProbeResult | null>(null);

  const reset = () => {
    setName("");
    setUrl("");
    setApiKey("");
    setAuth("none");
    setEditingId(undefined);
    setProbe(null);
    setFormError(null);
  };

  const handleSave = useCallback(async () => {
    setBusy(true);
    setFormError(null);
    try {
      await saveRestConnector({
        id: editingId,
        name,
        url,
        auth,
        api_key: apiKey || undefined,
      });
      reset();
      await onChanged();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : t`Could not save REST connector.`);
    } finally {
      setBusy(false);
    }
  }, [apiKey, auth, editingId, name, onChanged, url]);

  const handleTest = useCallback(async () => {
    setBusy(true);
    setFormError(null);
    try {
      const res = await testRestConnector({
        id: editingId,
        url: url || undefined,
        auth,
        api_key: apiKey || undefined,
      });
      setProbe(res.probe);
      await onChanged();
    } catch (err) {
      setProbe(null);
      setFormError(err instanceof Error ? err.message : t`REST probe failed.`);
    } finally {
      setBusy(false);
    }
  }, [apiKey, auth, editingId, onChanged, url]);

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
        {t`Legacy tools without MCP support: save the endpoint, test it, then paste a sample JSON response so we infer column names and PostgreSQL types. Schema detection itself never calls the remote API.`}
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
            {api.url && <Code block>{api.url}</Code>}
            <Text size="xs" c="text-secondary" mt="xs">
              {t`Category:`} {api.category} · {t`Auth:`} {api.auth}
              {api.sample_path ? (
                <>
                  {" · "}
                  <Code>{api.sample_path}</Code>
                </>
              ) : null}
              {api.has_api_key ? t` · key stored` : ""}
            </Text>
            {api.url && (
              <Group mt="md">
                <Button
                  variant="default"
                  onClick={() => {
                    setEditingId(api.id);
                    setName(api.name);
                    setUrl(api.url ?? "");
                    setAuth(api.auth || "none");
                    setApiKey("");
                    setProbe(api.last_probe ?? null);
                  }}
                >
                  {t`Edit`}
                </Button>
                <Button
                  variant="subtle"
                  c="error"
                  onClick={async () => {
                    await deleteRestConnector(api.id);
                    await onChanged();
                  }}
                >
                  {t`Remove`}
                </Button>
              </Group>
            )}
          </Card>
        ))}
      </Flex>

      <Box
        mt="xl"
        p="md"
        data-testid="rest-form"
        style={{
          border: "1px solid var(--mb-color-border-neutral)",
          borderRadius: 10,
        }}
      >
        <Title order={4} mb="xs">
          {editingId ? t`Edit REST API` : t`Add REST API`}
        </Title>
        <Textarea
          aria-label={t`REST name`}
          placeholder={t`Name`}
          value={name}
          onChange={(e) => setName(e.currentTarget.value)}
          minRows={1}
          mb="sm"
        />
        <Textarea
          aria-label={t`REST URL`}
          placeholder={t`https://host/api/v1/orders`}
          value={url}
          onChange={(e) => setUrl(e.currentTarget.value)}
          minRows={1}
          mb="sm"
        />
        <Textarea
          aria-label={t`REST auth`}
          placeholder={t`Auth: none, bearer, api_key_header, or basic`}
          value={auth}
          onChange={(e) => setAuth(e.currentTarget.value)}
          minRows={1}
          mb="sm"
        />
        <Textarea
          aria-label={t`REST API key`}
          placeholder={
            editingId
              ? t`API key (leave blank to keep the saved key)`
              : t`API key (optional)`
          }
          value={apiKey}
          onChange={(e) => setApiKey(e.currentTarget.value)}
          minRows={1}
        />
        <Group mt="sm">
          <Button onClick={handleSave} loading={busy} disabled={!name || !url}>
            {t`Save REST API`}
          </Button>
          <Button variant="default" onClick={handleTest} loading={busy} disabled={!url && !editingId}>
            {t`Test connection`}
          </Button>
          {editingId && (
            <Button variant="subtle" onClick={reset}>
              {t`Cancel`}
            </Button>
          )}
        </Group>
        {formError && (
          <Text c="error" mt="sm" fw={600}>
            {formError}
          </Text>
        )}
        <ProbeNote probe={probe} />
      </Box>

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

  const reload = useCallback(async () => {
    const res = await fetchConnections();
    setData(res);
    setError(null);
  }, []);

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
          <Title order={2}>{t`Data admin · Connections`}</Title>
          <Text size="sm" c="text-secondary">
            {t`Connect NubrixAI to your enterprise tools: databases, this instance's MCP and Agent API, and legacy REST APIs.`}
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
            {tab === "mcp" && (
              <McpTab
                servers={data.mcp_servers}
                harness={data.agent_harness}
                clientConfig={data.harness_config}
                onChanged={reload}
              />
            )}
            {tab === "rest" && (
              <RestTab apis={data.rest_apis} onChanged={reload} />
            )}
          </>
        )
      )}
    </Box>
  );
}
