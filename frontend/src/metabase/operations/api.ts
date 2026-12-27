import type {
  ConnectionsResponse,
  DetectSchemaResponse,
  HarnessTestResponse,
  InventoryListResponse,
  OpsAssistantResponse,
  OperationsRunSummary,
  OperationsDisclosures,
  OrderAlternativesResponse,
  OrderCounterfactualResponse,
  OrderDetailResponse,
  OrderOverrideResponse,
  OrdersListResponse,
  ProbeResponse,
  SavedConnectorResponse,
  ScenarioRunResponse,
  ScenariosCompareResponse,
} from "./types";

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    method: "GET",
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errBody = await response.json();
      if (errBody?.message) {
        message = String(errBody.message);
      } else if (errBody?.error) {
        message = String(errBody.error);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

function buildQuery(params: Record<string, string | number | boolean | undefined>) {
  const search = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val !== undefined && val !== "" && val !== false) {
      search.set(key, String(val));
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export function fetchOperationsOverview(runId?: string) {
  return fetchJson<{
    run: OperationsRunSummary;
    modeled_savings_inr?: number | null;
    disclosures: OperationsDisclosures;
    kpis: {
      pending_units: number;
      proposed_units: number;
      on_time_units: number;
      uncovered_units: number;
      estimated_freight_inr: number;
    };
    regions?: {
      region: string;
      orders: number;
      pending_units: number;
      proposed_units: number;
      uncovered_units: number;
      attention_orders: number;
      modeled_freight_inr: number;
    }[];
    top_exceptions: { order_id: string; destination_brewer: string; uncovered_units: number }[];
  }>(`/api/operations/overview${buildQuery({ run_id: runId })}`);
}

export function fetchOperationsOrders(params: {
  q?: string;
  status?: string;
  region?: string;
  keg_size?: string;
  exceptions_only?: boolean;
  cursor?: string;
  limit?: number;
  run_id?: string;
}): Promise<OrdersListResponse> {
  return fetchJson<OrdersListResponse>(`/api/operations/orders${buildQuery(params)}`);
}

export function fetchOrderDetail(
  orderId: string,
  runId?: string,
): Promise<OrderDetailResponse> {
  return fetchJson<OrderDetailResponse>(
    `/api/operations/orders/${encodeURIComponent(orderId)}${buildQuery({ run_id: runId })}`,
  );
}

export function fetchOrderAlternatives(
  orderId: string,
  runId?: string,
): Promise<OrderAlternativesResponse> {
  return fetchJson<OrderAlternativesResponse>(
    `/api/operations/orders/${encodeURIComponent(orderId)}/alternatives${buildQuery({ run_id: runId })}`,
  );
}

export function fetchOrderCounterfactual(
  orderId: string,
  candidateRouteId: number,
  runId?: string,
): Promise<OrderCounterfactualResponse> {
  return fetchJson<OrderCounterfactualResponse>(
    `/api/operations/orders/${encodeURIComponent(orderId)}/counterfactual${buildQuery({
      candidate_route_id: String(candidateRouteId),
      run_id: runId,
    })}`,
  );
}

export function fetchOperationsExceptions(params: {
  limit?: number;
  offset?: number;
  region?: string;
  q?: string;
  sort?: string;
  runId?: string;
} = {}): Promise<OrdersListResponse> {
  const { runId, ...rest } = params;
  return fetchJson<OrdersListResponse>(
    `/api/operations/exceptions${buildQuery({ ...rest, run_id: runId })}`,
  );
}

export function fetchOperationsInventory(params: {
  q?: string;
  region?: string;
  keg_size?: string;
} = {}): Promise<InventoryListResponse> {
  return fetchJson<InventoryListResponse>(
    `/api/operations/inventory${buildQuery(params)}`,
  );
}

export function fetchScenariosCompare(): Promise<ScenariosCompareResponse> {
  return fetchJson<ScenariosCompareResponse>("/api/operations/scenarios/compare");
}

export async function runWhatIfScenario(payload: {
  scenario_type: string;
  run_id?: string;
  disabled_carrier?: string;
  stock_pct?: number;
  deadline_days_delta?: number;
}): Promise<ScenarioRunResponse> {
  const response = await fetch("/api/operations/scenarios/run", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(`Scenario simulation failed (${response.status})`);
  }
  return response.json() as Promise<ScenarioRunResponse>;
}

export async function proposeOrderOverride(
  orderId: string,
  payload: {
    source_customer_id: string;
    carrier: string;
    quantity?: number;
    run_id?: string;
  },
): Promise<OrderOverrideResponse> {
  const response = await fetch(
    `/api/operations/orders/${encodeURIComponent(orderId)}/override`,
    {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw new Error(`Draft override re-solve failed (${response.status})`);
  }
  return response.json() as Promise<OrderOverrideResponse>;
}

export async function askOpsAssistant(payload: {
  question: string;
  run_id?: string;
  order_id?: string;
}): Promise<OpsAssistantResponse> {
  const response = await fetch("/api/operations/assistant", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(`AI Copilot request failed (${response.status})`);
  }
  return response.json() as Promise<OpsAssistantResponse>;
}

export function fetchConnections(): Promise<ConnectionsResponse> {
  return fetchJson<ConnectionsResponse>("/api/operations/connections");
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(body ?? {}),
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errBody = await response.json();
      if (errBody?.message) {
        message = String(errBody.message);
      } else if (errBody?.error) {
        message = String(errBody.error);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

async function deleteJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    method: "DELETE",
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export function saveMcpConnector(body: {
  id?: string;
  name: string;
  url: string;
  token?: string;
  category?: string;
  summary?: string;
  tools?: string[];
  enabled?: boolean;
}): Promise<SavedConnectorResponse> {
  return postJson<SavedConnectorResponse>("/api/operations/connections/mcp", body);
}

export function deleteMcpConnector(id: string): Promise<{ ok: boolean }> {
  return deleteJson(`/api/operations/connections/mcp/${encodeURIComponent(id)}`);
}

export function testMcpConnector(body: {
  id?: string;
  url?: string;
  token?: string;
}): Promise<ProbeResponse> {
  return postJson<ProbeResponse>("/api/operations/connections/mcp/test", body);
}

export function saveRestConnector(body: {
  id?: string;
  name: string;
  url: string;
  method?: string;
  auth?: string;
  api_key?: string;
  category?: string;
  summary?: string;
  sample_path?: string;
  enabled?: boolean;
}): Promise<SavedConnectorResponse> {
  return postJson<SavedConnectorResponse>("/api/operations/connections/rest", body);
}

export function deleteRestConnector(id: string): Promise<{ ok: boolean }> {
  return deleteJson(`/api/operations/connections/rest/${encodeURIComponent(id)}`);
}

export function testRestConnector(body: {
  id?: string;
  url?: string;
  method?: string;
  auth?: string;
  api_key?: string;
}): Promise<ProbeResponse> {
  return postJson<ProbeResponse>("/api/operations/connections/rest/test", body);
}

export function testAgentHarness(): Promise<HarnessTestResponse> {
  return postJson<HarnessTestResponse>("/api/operations/connections/harness/test", {});
}

export async function detectRestSchema(
  samplePayload: string,
): Promise<DetectSchemaResponse> {
  const response = await fetch("/api/operations/connections/rest/detect-schema", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ sample_payload: samplePayload }),
  });
  if (!response.ok) {
    let message = `Schema detection failed (${response.status})`;
    try {
      const body = await response.json();
      if (body?.message) {
        message = String(body.message);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(message);
  }
  return response.json() as Promise<DetectSchemaResponse>;
}
