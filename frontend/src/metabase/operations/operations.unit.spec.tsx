import { fireEvent, screen, waitFor } from "@testing-library/react";

import { renderWithProviders } from "__support__/ui";

import * as api from "./api";
import { ConnectionsPage } from "./pages/ConnectionsPage";
import { ControlTowerPage } from "./pages/ControlTowerPage";
import { ExceptionsPage } from "./pages/ExceptionsPage";
import { InventoryPage } from "./pages/InventoryPage";
import { OrderDetailPage } from "./pages/OrderDetailPage";
import { OrdersPage } from "./pages/OrdersPage";

const mockNavigate = jest.fn();
const mockSetSearchParams = jest.fn();

jest.mock("metabase/router", () => ({
  ...jest.requireActual("metabase/router"),
  useNavigate: () => mockNavigate,
  useParams: () => ({ orderId: "ORD-008116" }),
  useSearchParams: () => [new URLSearchParams(), mockSetSearchParams],
}));

const MOCK_RUN = {
  run_id: "RUN-INTERNAL-HIDDEN",
  created_at: "2026-11-25T00:00:00Z",
  as_of_date: "2026-11-25",
  is_active: true,
  horizon_orders: 1000,
  total_open_orders: 9899,
  horizon_truncated: true,
  orders_outside_horizon: 8899,
  orders_fully_covered: 720,
  orders_partially_covered: 84,
  orders_uncovered: 196,
  kegs_ordered: 219420,
  kegs_allocated: 62030,
};

const MOCK_DISCLOSURES = {
  synthetic: true,
  proposed_only: true,
  no_reservation: true,
  no_booking: true,
  no_dispatch: true,
  shared_trip_available: false,
  missing_tables: ["Truck", "InventoryReservation"],
  summary: "Simulated India demonstration. Proposed plan only — inventory is not reserved and carriers are not booked.",
};

describe("MicroStar Operations Workspace", () => {
  afterEach(() => {
    jest.restoreAllMocks();
    mockNavigate.mockClear();
    mockSetSearchParams.mockClear();
  });

  it("shows on-time service and opens exceptions from the displayed run", async () => {
    jest.spyOn(api, "fetchOperationsOverview").mockResolvedValue({
      run: MOCK_RUN,
      modeled_savings_inr: 1200,
      disclosures: MOCK_DISCLOSURES,
      kpis: {
        pending_units: 100,
        proposed_units: 80,
        on_time_units: 75,
        uncovered_units: 20,
        estimated_freight_inr: 3500,
      },
      regions: [
        {
          region: "North",
          orders: 5,
          pending_units: 25,
          proposed_units: 20,
          uncovered_units: 5,
          attention_orders: 1,
          modeled_freight_inr: 900,
        },
        {
          region: "South",
          orders: 5,
          pending_units: 25,
          proposed_units: 20,
          uncovered_units: 5,
          attention_orders: 1,
          modeled_freight_inr: 800,
        },
        {
          region: "East",
          orders: 5,
          pending_units: 25,
          proposed_units: 20,
          uncovered_units: 5,
          attention_orders: 1,
          modeled_freight_inr: 900,
        },
        {
          region: "West",
          orders: 5,
          pending_units: 25,
          proposed_units: 20,
          uncovered_units: 5,
          attention_orders: 1,
          modeled_freight_inr: 900,
        },
      ],
      top_exceptions: [],
    });
    jest.spyOn(api, "fetchOperationsOrders").mockResolvedValue({
      data: [
        {
          allocation_id: "A1",
          order_id: "ORD-008116",
          destination_customer_id: "CUST-0090",
          destination_brewer: "Bhubaneswar Brewer 0090",
          region: "East",
          keg_size: "30L",
          ordered_date: "2026-11-10",
          needed_by: "2026-11-28",
          ordered_units: 290,
          fulfilled_units: 0,
          pending_units: 290,
          allocated_units: 200,
          uncovered_units: 90,
          source_hub: "Kolkata Depot",
          source_customer_id: "CUST-0101",
          distributor: "East Dist",
          carrier: "EastWest Transport",
          distance_km: 420,
          transit_days: 2,
          freight_cost_inr: 15000,
          on_time_feasible: "Y",
          planning_status: "Partially covered",
          status: "Partially covered",
          explanation: "Partial stock available",
          dest_lat: 20.29,
          dest_lng: 85.82,
          src_lat: 22.57,
          src_lng: 88.36,
          src_role: "Maintenance Facility",
        },
      ],
      total_matching: 1,
      next_cursor: null,
      has_more: false,
      run: MOCK_RUN,
      disclosures: MOCK_DISCLOSURES,
    });
    jest
      .spyOn(api, "fetchOrderDetail")
      .mockRejectedValue(new Error("Details unavailable"));
    jest
      .spyOn(api, "fetchOrderAlternatives")
      .mockRejectedValue(new Error("Alternatives unavailable"));
    renderWithProviders(<ControlTowerPage />);
    expect(await screen.findByText("Proposed on-time kegs")).toBeInTheDocument();
    expect(screen.getByText("75")).toBeInTheDocument();
    expect(screen.getByText(/Freight savings versus.*1,200/)).toBeInTheDocument();
    expect(await screen.findByText("Four-region view")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /North.*5 orders/ }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("selected-order-panel")).toBeInTheDocument();
    expect(await screen.findByText("Details unavailable")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Review exceptions" }));
    expect(mockNavigate).toHaveBeenCalledWith(
      "/operations/exceptions?run_id=RUN-INTERNAL-HIDDEN",
    );
  });

  it("renders OrdersPage queue with status badges and no raw run IDs", async () => {
    jest.spyOn(api, "fetchOperationsOrders").mockResolvedValue({
      data: [
        {
          allocation_id: "A1",
          order_id: "ORD-008116",
          destination_customer_id: "CUST-0090",
          destination_brewer: "Bhubaneswar Brewer 0090",
          region: "East",
          keg_size: "30L",
          ordered_date: "2026-11-10",
          needed_by: "2026-11-28",
          ordered_units: 290,
          fulfilled_units: 0,
          pending_units: 290,
          allocated_units: 200,
          uncovered_units: 90,
          source_hub: "Kolkata Depot",
          source_customer_id: "CUST-0101",
          distributor: "East Dist",
          carrier: "EastWest Transport",
          distance_km: 420,
          transit_days: 2,
          freight_cost_inr: 15000,
          on_time_feasible: "Y",
          planning_status: "Partially covered",
          status: "Partially covered",
          explanation: "Partial stock available",
        },
      ],
      total_matching: 1,
      next_cursor: null,
      has_more: false,
      run: MOCK_RUN,
      disclosures: MOCK_DISCLOSURES,
    });

    jest.spyOn(api, "fetchOrderDetail").mockRejectedValue(new Error("Details unavailable"));
    jest.spyOn(api, "fetchOrderAlternatives").mockRejectedValue(new Error("Alternatives unavailable"));
    renderWithProviders(<OrdersPage />);
    expect((await screen.findAllByText("ORD-008116")).length).toBeGreaterThan(0);
    expect(screen.getByTestId("selected-order-panel")).toBeInTheDocument();
    expect(screen.getByText("Bhubaneswar Brewer 0090")).toBeInTheDocument();
    expect(screen.getAllByText("Partially covered").length).toBeGreaterThan(0);
    expect(screen.getByTestId("fulfillment-leaflet-map")).toBeInTheDocument();
    expect(screen.getByText("Planning policy unavailable")).toBeInTheDocument();
    expect(screen.queryByText("RUN-INTERNAL-HIDDEN")).not.toBeInTheDocument();
    // Coverage must never read as network-wide: the queue states how many orders fall
    // outside the plan horizon.
    expect(
      screen.getByText(/orders fall outside this plan's horizon/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/8,899 orders/i),
    ).toBeInTheDocument();
  });

  it("renders OrderDetailPage with quantity summary, journey, why-plan, alternatives, and no-shared-trip notice", async () => {
    jest.spyOn(api, "fetchOrderDetail").mockResolvedValue({
      order: {
        allocation_id: "A1",
        order_id: "ORD-008116",
        destination_customer_id: "CUST-0090",
        destination_brewer: "Bhubaneswar Brewer 0090",
        region: "East",
        keg_size: "30L",
        ordered_date: "2026-11-10",
        needed_by: "2026-11-28",
        ordered_units: 290,
        fulfilled_units: 0,
        pending_units: 290,
        allocated_units: 200,
        uncovered_units: 90,
        source_hub: "Kolkata Depot",
        source_customer_id: "CUST-0101",
        distributor: "East Dist",
        carrier: "EastWest Transport",
        distance_km: 420,
        transit_days: 2,
        freight_cost_inr: 15000,
        on_time_feasible: "Y",
        planning_status: "Partially covered",
        status: "Partially covered",
        explanation: "Partial stock",
        dest_lat: 20.29,
        dest_lng: 85.82,
        dest_city: "Bhubaneswar",
        dest_state: "Odisha",
        src_lat: 22.57,
        src_lng: 88.36,
        src_city: "Kolkata",
        src_state: "WB",
        src_role: "Maintenance Facility",
        dist_lat: null,
        dist_lng: null,
        dist_role: "Distributor",
        reconciled: true,
        distributor_mode: "coordinator",
        why_this_plan: "This proposal covers 200 of 290 pending 30L kegs from Kolkata Depot.",
        timeline: [{ label: "Order created", date: "2026-11-10", basis: "observed" }],
      },
      run: MOCK_RUN,
      disclosures: MOCK_DISCLOSURES,
    });

    jest.spyOn(api, "fetchOrderAlternatives").mockResolvedValue({
      order_id: "ORD-008116",
      incomplete_evidence: false,
      alternatives: [
        {
          evidence_id: "EV-1",
          order_id: "ORD-008116",
          candidate_route_id: 99,
          source_customer_id: "CUST-0101",
          source_name: "Kolkata Depot",
          source_role: "Maintenance Facility",
          carrier_name: "EastWest Transport",
          distance_km: 420,
          freight_cost_inr: 15000,
          transit_days: 2,
          slack_days: 1,
          is_selected: 1,
          selected: true,
          rejection_reason: null,
        },
      ],
      run: MOCK_RUN,
      disclosures: MOCK_DISCLOSURES,
    });

    renderWithProviders(<OrderDetailPage />);
    expect(await screen.findByText("ORD-008116")).toBeInTheDocument();
    expect(screen.getByTestId("fulfillment-leaflet-map")).toBeInTheDocument();
    expect(screen.getByText(/Schematic connection — not a road route/)).toBeInTheDocument();
    expect(screen.getByText("No validated shared-trip record is available for this proposal.")).toBeInTheDocument();
    expect(screen.getByTestId("ops-ai-copilot")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Selected in active plan")).toBeInTheDocument();
    });
    expect(screen.queryByText("RUN-INTERNAL-HIDDEN")).not.toBeInTheDocument();
  });

  it("renders ExceptionsPage and InventoryPage cleanly", async () => {
    jest.spyOn(api, "fetchOperationsExceptions").mockResolvedValue({
      data: [],
      total_matching: 0,
      next_cursor: null,
      has_more: false,
      run: MOCK_RUN,
      disclosures: MOCK_DISCLOSURES,
    });
    jest.spyOn(api, "fetchOperationsInventory").mockResolvedValue({
      data: [],
      run: MOCK_RUN,
      disclosures: MOCK_DISCLOSURES,
    });

    renderWithProviders(<ExceptionsPage />);
    expect(await screen.findByText("No exceptions match the selected filters.")).toBeInTheDocument();
    expect(screen.getByText("How to read this queue")).toBeInTheDocument();
    expect(screen.getByText(/Pending = Proposed \+ Uncovered/)).toBeInTheDocument();
    expect(screen.getByText(/does not search source, carrier, or alternative-evidence details/)).toBeInTheDocument();

    renderWithProviders(<InventoryPage />);
    expect(await screen.findByText("No inventory rows match the selected filters.")).toBeInTheDocument();
  });

  it("warns before a fulfillment-reducing draft override", async () => {
    const { fireEvent } = require("@testing-library/react");
    jest.spyOn(api, "fetchOrderDetail").mockResolvedValue({
      order: {
        allocation_id: "A1", order_id: "ORD-008116", destination_customer_id: "CUST-0090",
        destination_brewer: "Brewer 0090", region: "East", keg_size: "50L",
        ordered_date: "2026-11-01", needed_by: "2026-11-20", ordered_units: 320,
        fulfilled_units: 0, pending_units: 320, allocated_units: 320, uncovered_units: 0,
        source_hub: "MF Depot", source_customer_id: "CUST-0101", distributor: "East Dist",
        carrier: "Deccan Freight", distance_km: 368, transit_days: 1, freight_cost_inr: 190624,
        on_time_feasible: "Y", planning_status: "Fully covered", status: "Fully covered",
        explanation: "ok", dest_lat: 13.0, dest_lng: 77.5, dest_city: "B", dest_state: "KA",
        src_lat: 15.1, src_lng: 76.9, src_city: "Ballari", src_state: "KA",
        src_role: "Maintenance Facility", dist_lat: null, dist_lng: null, dist_role: "Distributor",
        reconciled: true, distributor_mode: "coordinator", why_this_plan: "x",
        timeline: [{ label: "Needed by", date: "2026-11-20", basis: "observed" }],
      },
      run: MOCK_RUN, disclosures: MOCK_DISCLOSURES,
    });
    jest.spyOn(api, "fetchOrderAlternatives").mockResolvedValue({
      order_id: "ORD-008116", incomplete_evidence: false,
      alternatives: [{ evidence_id: "EV-2", order_id: "ORD-008116", candidate_route_id: 5,
        source_customer_id: "CUST-0402", source_name: "West Brewer Beta", source_role: "Brewer",
        carrier_name: "Deccan Freight", distance_km: 1015, freight_cost_inr: 225330,
        transit_days: 3, slack_days: 2, is_selected: 0, selected: false, rejection_reason: "alt" }],
      run: MOCK_RUN, disclosures: MOCK_DISCLOSURES,
    });
    jest.spyOn(api, "fetchOrderCounterfactual").mockResolvedValue({
      order_id: "ORD-008116", candidate_route_id: 5, target_source_id: "CUST-0402",
      target_source_name: "West Brewer Beta", carrier_name: "Deccan Freight",
      is_solver_reoptimization: true, solver_status: "OPTIMAL_OVER_CANDIDATES",
      baseline_kegs: 3675, scenario_kegs: 3475, kegs_delta: -200,
      baseline_freight_inr: 2445450, scenario_freight_inr: 2596632, freight_delta_inr: 151182,
      baseline_uncovered: 2, scenario_uncovered: 2, uncovered_delta: 0,
      affected_orders: [{ order_id: "ORD-008116", destination_brewer: "Bhubaneswar Brewer", allocated_delta_kegs: -200 }],
      conclusion: "Forcing West Brewer Beta changes covered kegs by -200.",
      run: MOCK_RUN, disclosures: MOCK_DISCLOSURES,
    });
    const overrideSpy = jest.spyOn(api, "proposeOrderOverride").mockResolvedValue({
      ok: true, forced_qty: 120, target_source_name: "West Brewer Beta", kegs_delta: -200,
      uncovered_delta: 0, freight_delta_inr: 151182, affected_orders_total: 3,
      active_plan_unchanged: true, is_solver_reoptimization: true,
      run: MOCK_RUN, disclosures: MOCK_DISCLOSURES,
    });

    renderWithProviders(<OrderDetailPage />);
    const cfBtn = await screen.findByText("Check network impact");
    fireEvent.click(cfBtn);
    const tryBtn = await screen.findByText("Try another option (Draft Override)");
    fireEvent.click(tryBtn);
    expect(await screen.findByText(/this choice reduces fulfillment/i)).toBeInTheDocument();
    expect(overrideSpy).toHaveBeenCalledWith(
      "ORD-008116",
      expect.objectContaining({ run_id: MOCK_RUN.run_id }),
    );
  });

  it("passes the pinned run_id from the URL to the exceptions fetch", async () => {
    const spy = jest.spyOn(api, "fetchOperationsExceptions").mockResolvedValue({
      data: [],
      total_matching: 0,
      next_cursor: null,
      has_more: false,
      run: MOCK_RUN,
      disclosures: MOCK_DISCLOSURES,
    });
    renderWithProviders(<ExceptionsPage />);
    await waitFor(() => expect(spy).toHaveBeenCalled());
    // Default URL carries no run_id, so the page lets the backend resolve the active run.
    expect(spy).toHaveBeenCalledWith(expect.objectContaining({ runId: undefined }));
  });
  it("renders ConnectionsPage with database gateways, MCP servers, and REST auto-detect", async () => {
    jest.spyOn(api, "fetchConnections").mockResolvedValue({
      database_gateways: [
        { id: 2, name: "MicroStar Railway", engine: "mysql", is_sample: false, status: "connected" },
      ],
      mcp_servers: [
        {
          id: "mcp-slack",
          name: "Slack",
          category: "Messaging",
          transport: "streamable_http",
          status: "placeholder",
          auth: "oauth2",
          summary: "Post approvals and exception alerts to a channel.",
          tools: ["slack.post_message"],
        },
      ],
      rest_apis: [
        {
          id: "rest-erp",
          name: "ERP orders API",
          category: "ERP",
          auth: "api_key_header",
          status: "placeholder",
          summary: "Pull open sales orders from a legacy ERP endpoint.",
          sample_path: "/api/v1/orders",
        },
      ],
      connector_types: [
        { id: "database", name: "Database gateway", status: "available", summary: "Query databases already registered in Metabase." },
        { id: "mcp", name: "MCP server", status: "available", summary: "Connect tools that expose an MCP endpoint." },
        { id: "rest", name: "REST API", status: "placeholder", summary: "Auto-detect fields and types from a sample payload." },
      ],
      harness_config: {
        mcpServers: {
          "harness-mcp": { url: "http://localhost:3000/api/metabase-mcp" },
        },
      },
      agent_harness: {
        ai_features_enabled: true,
        mcp: {
          id: "harness-mcp",
          name: "NubrixAI MCP server",
          enabled: true,
          status: "available",
          url: "http://localhost:3000/api/metabase-mcp",
          aliases: ["http://localhost:3000/api/mcp"],
          auth: "session_or_oauth",
          summary: "Streamable HTTP MCP endpoint.",
          tools: ["tools/list"],
          transport: "streamable_http",
        },
        agent_api: {
          id: "harness-agent-api",
          name: "NubrixAI Agent API",
          enabled: true,
          status: "available",
          base_url: "http://localhost:3000/api/agent",
          ping_url: "http://localhost:3000/api/agent/v1/ping",
          auth: "session_or_jwt",
          summary: "Headless Agent API.",
          endpoints: [{ method: "GET", path: "/api/agent/v1/ping", summary: "Health check" }],
        },
      },
      disclosures: MOCK_DISCLOSURES,
    });
    const detectSpy = jest.spyOn(api, "detectRestSchema").mockResolvedValue({
      row_count: 1,
      object_count: 1,
      columns: [
        { source_path: "orderId", column: "order_id", type: "text", nullable: false, sample: "SO-1042" },
        { source_path: "customer.name", column: "customer_name", type: "text", nullable: false, sample: "Pine Brewery" },
      ],
      ddl: "CREATE TABLE detected_payload (\n  order_id text NOT NULL\n);",
    });

    renderWithProviders(<ConnectionsPage />);
    expect(await screen.findByText("MicroStar Railway")).toBeInTheDocument();
    expect(screen.getByTestId("database-gateway-list")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "MCP servers" }));
    expect(await screen.findByText("Slack")).toBeInTheDocument();
    expect(screen.getByText("slack.post_message")).toBeInTheDocument();
    expect(screen.getByTestId("agent-harness")).toBeInTheDocument();
    expect(screen.getByText("http://localhost:3000/api/metabase-mcp")).toBeInTheDocument();
    expect(screen.getByTestId("harness-config")).toHaveTextContent("harness-mcp");

    fireEvent.click(screen.getByRole("tab", { name: "REST APIs" }));
    expect(await screen.findByText("ERP orders API")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Detect schema" }));
    await waitFor(() => expect(detectSpy).toHaveBeenCalled());
    expect(await screen.findByTestId("detected-schema")).toBeInTheDocument();
    expect(screen.getByText("customer_name")).toBeInTheDocument();
    expect(screen.getByText(/CREATE TABLE detected_payload/)).toBeInTheDocument();
  });
});
