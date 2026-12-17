import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/app/queryClient";
import type { ConnectionTestResult, DatabaseProfile } from "@/api/types";
import { AppRoutes } from "@/router";

interface RecordedCall {
  method: string;
  pathname: string;
  searchParams: URLSearchParams;
  body: Record<string, unknown> | null;
}

interface BackendOptions {
  profiles?: DatabaseProfile[];
  demoMode?: boolean;
  testOutcomes?: Record<string, Partial<ConnectionTestResult>>;
}

const GENERATED_AT = "2026-12-17T10:00:00Z";

function makeProfile(overrides: Partial<DatabaseProfile> & Pick<DatabaseProfile, "id" | "name">): DatabaseProfile {
  return {
    environment: "production",
    host: "127.0.0.1",
    port: 5432,
    databaseName: "core_banking",
    username: "sentinel_ro",
    engine: "postgresql",
    dataSource: "live",
    scenarioKey: null,
    ownerTeam: "Core Banking Platform",
    description: "Primary core banking database",
    tlsMode: "prefer",
    isEnabled: true,
    hasPassword: true,
    secretReference: null,
    credentialType: "password",
    connectionStatus: "UNKNOWN",
    lastConnectionCheckedAt: null,
    lastConnectionLatencyMs: null,
    lastServerVersion: null,
    lastConnectionErrorCode: null,
    lastConnectionErrorMessage: null,
    isDemo: false,
    isReadOnly: false,
    createdAt: "2026-12-17T09:00:00Z",
    updatedAt: "2026-12-17T09:00:00Z",
    ...overrides,
  };
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function problemResponse(status: number, code: string, detail: string, extra: Record<string, unknown> = {}) {
  return new Response(
    JSON.stringify({
      type: `urn:db-sentinel:problem:${code}`,
      title: status === 409 ? "Conflict" : status === 422 ? "Validation error" : "Error",
      status,
      detail,
      code,
      ...extra,
    }),
    {
      status,
      headers: { "Content-Type": "application/problem+json" },
    },
  );
}

function installBackend(options: BackendOptions = {}) {
  const profiles = (options.profiles ?? []).map((profile) => ({ ...profile }));
  const demoMode = options.demoMode ?? false;
  const calls: RecordedCall[] = [];
  let createdCount = 0;

  const handler = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const url = new URL(rawUrl, "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    const body =
      typeof init?.body === "string" && init.body
        ? (JSON.parse(init.body) as Record<string, unknown>)
        : null;
    calls.push({ method, pathname: url.pathname, searchParams: url.searchParams, body });

    if (url.pathname === "/api/health") {
      return jsonResponse({
        status: "ok",
        service: "DB Sentinel API",
        version: "0.2.0",
        environment: "development",
        mockMode: demoMode,
        dataSource: demoMode ? "mock" : "live",
        database: { status: "connected" },
        timestamp: GENERATED_AT,
      });
    }

    if (url.pathname === "/api/overview") {
      const enabled = profiles.filter((profile) => profile.isEnabled).length;
      return jsonResponse({
        mockMode: demoMode,
        dataSource: demoMode ? "mock" : "live",
        generatedAt: GENERATED_AT,
        summary: {
          totalDatabases: profiles.length,
          enabledDatabases: enabled,
          pausedDatabases: profiles.length - enabled,
          healthy: 0,
          warning: 0,
          critical: 0,
          unknown: profiles.length,
          notApplicable: 0,
        },
        attention: [],
        recentChecks: [],
      });
    }

    if (url.pathname === "/api/databases" && method === "GET") {
      const search = (url.searchParams.get("search") ?? "").trim().toLowerCase();
      const environment = url.searchParams.get("environment");
      const connectionStatus = url.searchParams.get("connectionStatus");
      const filtered = profiles.filter((profile) => {
        if (environment && profile.environment !== environment) {
          return false;
        }
        if (connectionStatus && profile.connectionStatus !== connectionStatus) {
          return false;
        }
        if (!search) {
          return true;
        }
        return [profile.name, profile.host, profile.databaseName, profile.ownerTeam ?? ""].some((value) =>
          value.toLowerCase().includes(search),
        );
      });
      return jsonResponse({
        items: filtered,
        total: filtered.length,
        demoMode,
        generatedAt: GENERATED_AT,
      });
    }

    if (url.pathname === "/api/databases" && method === "POST") {
      const payload = body ?? {};
      const duplicate = profiles.find((profile) => profile.name === payload.name);
      if (duplicate) {
        return problemResponse(409, "database_name_conflict", `A database profile named "${String(payload.name)}" already exists.`);
      }
      createdCount += 1;
      const hasPassword = typeof payload.password === "string" && payload.password.length > 0;
      const created: DatabaseProfile = makeProfile({
        id: `created-${createdCount}`,
        name: String(payload.name),
        environment: payload.environment as DatabaseProfile["environment"],
        host: String(payload.host),
        port: Number(payload.port),
        databaseName: String(payload.databaseName),
        username: String(payload.username),
        ownerTeam: (payload.ownerTeam as string | null | undefined) ?? null,
        description: (payload.description as string | null | undefined) ?? null,
        tlsMode: (payload.tlsMode as DatabaseProfile["tlsMode"]) ?? "prefer",
        isEnabled: Boolean(payload.isEnabled),
        hasPassword,
        secretReference: hasPassword ? null : String(payload.secretReference),
        credentialType: hasPassword ? "password" : "secret_reference",
        connectionStatus: "UNKNOWN",
        scenarioKey: null,
        lastConnectionCheckedAt: null,
        lastConnectionLatencyMs: null,
        lastServerVersion: null,
        lastConnectionErrorCode: null,
        lastConnectionErrorMessage: null,
        dataSource: "live",
        isDemo: false,
        isReadOnly: false,
        createdAt: "2026-12-17T10:01:00Z",
        updatedAt: "2026-12-17T10:01:00Z",
      });
      profiles.push(created);
      return jsonResponse(created, 201);
    }

    const profileMatch = /^\/api\/databases\/([^/]+)$/.exec(url.pathname);
    if (profileMatch) {
      const profile = profiles.find((item) => item.id === profileMatch[1]);
      if (!profile) {
        return problemResponse(404, "database_not_found", "The database profile does not exist.");
      }
      if (method === "PUT") {
        if (profile.isReadOnly) {
          return problemResponse(403, "demo_profile_read_only", "Demo profiles are read-only.");
        }
        const payload = body ?? {};
        const updatable = [
          "name",
          "environment",
          "host",
          "port",
          "databaseName",
          "username",
          "ownerTeam",
          "description",
          "tlsMode",
          "isEnabled",
        ] as const;
        for (const key of updatable) {
          if (key in payload) {
            (profile as unknown as Record<string, unknown>)[key] = payload[key];
          }
        }
        if (typeof payload.password === "string" && payload.password !== "") {
          profile.hasPassword = true;
          profile.secretReference = null;
          profile.credentialType = "password";
        } else if (typeof payload.secretReference === "string" && payload.secretReference !== "") {
          profile.hasPassword = false;
          profile.secretReference = payload.secretReference;
          profile.credentialType = "secret_reference";
        }
        profile.updatedAt = "2026-12-17T10:02:00Z";
        return jsonResponse(profile);
      }
      if (method === "DELETE") {
        if (profile.isReadOnly) {
          return problemResponse(403, "demo_profile_read_only", "Demo profiles are read-only.");
        }
        profiles.splice(profiles.indexOf(profile), 1);
        return new Response(null, { status: 204 });
      }
    }

    const testMatch = /^\/api\/databases\/([^/]+)\/test-connection$/.exec(url.pathname);
    if (testMatch && method === "POST") {
      const profile = profiles.find((item) => item.id === testMatch[1]);
      if (!profile) {
        return problemResponse(404, "database_not_found", "The database profile does not exist.");
      }
      const simulated = profile.isDemo;
      const outcome = options.testOutcomes?.[profile.name];
      const result: ConnectionTestResult = {
        profileId: profile.id,
        success: true,
        latencyMs: 12,
        serverVersion: "PostgreSQL 16.4 on aarch64-unknown-linux-gnu",
        errorCode: null,
        errorMessage: null,
        dataSource: profile.dataSource,
        simulated,
        testedAt: "2026-12-17T10:05:00Z",
        ...outcome,
      };
      profile.connectionStatus = result.success ? "CONNECTED" : "FAILED";
      profile.lastConnectionCheckedAt = result.testedAt;
      profile.lastConnectionLatencyMs = result.latencyMs;
      profile.lastServerVersion = result.serverVersion;
      profile.lastConnectionErrorCode = result.errorCode;
      profile.lastConnectionErrorMessage = result.errorMessage;
      return jsonResponse(result);
    }

    return jsonResponse({ detail: "Not Found", code: "not_found" }, 404);
  });

  vi.stubGlobal("fetch", handler);
  return { calls, profiles };
}

function renderApp(path = "/inventory") {
  const queryClient = createQueryClient();
  queryClient.setDefaultOptions({
    queries: {
      retry: false,
      refetchInterval: false,
      refetchOnWindowFocus: false,
      staleTime: Infinity,
    },
  });

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  return { user: userEvent.setup() };
}

describe("Database Inventory page", () => {  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders the inventory table with the required columns and live connection metadata", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    installBackend({
      profiles: [
        makeProfile({
          id: "db-1",
          name: "core-banking-prod",
          environment: "production",
          host: "10.10.1.21",
          port: 5432,
          connectionStatus: "CONNECTED",
          lastConnectionCheckedAt: "2026-12-17T09:30:00Z",
          lastConnectionLatencyMs: 14,
          lastServerVersion: "PostgreSQL 16.4",
        }),
        makeProfile({
          id: "db-2",
          name: "payments-uat",
          environment: "uat",
          host: "payments-uat.internal",
          port: 6432,
          databaseName: "payments",
          username: "payments_ro",
          ownerTeam: "Payments Team",
          isEnabled: false,
          connectionStatus: "UNKNOWN",
        }),
      ],
    });

    renderApp();

    expect(await screen.findByText("core-banking-prod")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Registered PostgreSQL database profiles" });
    const headers = within(table)
      .getAllByRole("columnheader")
      .map((header) => header.textContent);
    expect(headers).toEqual([
      "Database name",
      "Environment",
      "Hostname",
      "Port",
      "Database type",
      "Connection status",
      "Monitoring status",
      "Last checked",
      "Actions",
    ]);

    const row = screen.getByText("core-banking-prod").closest("tr") as HTMLElement;
    expect(within(row).getByText("Production")).toBeInTheDocument();
    expect(within(row).getByText("10.10.1.21")).toBeInTheDocument();
    expect(within(row).getByText("5432")).toBeInTheDocument();
    expect(within(row).getByText("PostgreSQL")).toBeInTheDocument();
    expect(within(row).getByText("Connected")).toBeInTheDocument();
    expect(within(row).getByText("Live check")).toBeInTheDocument();
    expect(within(row).getByText("Enabled")).toBeInTheDocument();
    expect(within(row).getByText("14 ms")).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Test connection for core-banking-prod" })).toBeEnabled();
    expect(within(row).getByRole("button", { name: "Edit core-banking-prod" })).toBeEnabled();
    expect(within(row).getByRole("button", { name: "Delete core-banking-prod" })).toBeEnabled();

    const secondRow = screen.getByText("payments-uat").closest("tr") as HTMLElement;
    expect(within(secondRow).getByText("UAT")).toBeInTheDocument();
    expect(within(secondRow).getByText("6432")).toBeInTheDocument();
    expect(within(secondRow).getByText("Not tested")).toBeInTheDocument();
    expect(within(secondRow).getByText("Disabled")).toBeInTheDocument();
    expect(within(secondRow).getByText("Never")).toBeInTheDocument();

    expect(screen.queryByText("Mock")).not.toBeInTheDocument();
    expect(screen.queryByText("DEMO MODE")).not.toBeInTheDocument();
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("filters by search, environment, and connection status and clears filters", async () => {
    const { calls } = installBackend({
      profiles: [
        makeProfile({ id: "db-1", name: "alpha-core", environment: "production", connectionStatus: "CONNECTED" }),
        makeProfile({
          id: "db-2",
          name: "beta-payments",
          environment: "uat",
          databaseName: "payments",
          connectionStatus: "FAILED",
        }),
        makeProfile({
          id: "db-3",
          name: "gamma-reports",
          environment: "development",
          databaseName: "reporting",
          ownerTeam: "Reporting Team",
          connectionStatus: "UNKNOWN",
        }),
      ],
    });
    const { user } = renderApp();

    await screen.findByText("alpha-core");
    expect(screen.getByText("beta-payments")).toBeInTheDocument();
    expect(screen.getByText("gamma-reports")).toBeInTheDocument();

    await user.type(screen.getByRole("searchbox", { name: "Search databases" }), "payments");
    await waitFor(() => expect(screen.queryByText("alpha-core")).not.toBeInTheDocument());
    expect(screen.getByText("beta-payments")).toBeInTheDocument();
    expect(screen.queryByText("gamma-reports")).not.toBeInTheDocument();
    expect(calls.some((call) => call.method === "GET" && call.searchParams.get("search") === "payments")).toBe(true);

    await user.clear(screen.getByRole("searchbox", { name: "Search databases" }));
    await waitFor(() => expect(screen.getByText("alpha-core")).toBeInTheDocument());

    await user.selectOptions(screen.getByRole("combobox", { name: "Filter by environment" }), "production");
    await waitFor(() => expect(screen.queryByText("beta-payments")).not.toBeInTheDocument());
    expect(screen.getByText("alpha-core")).toBeInTheDocument();
    expect(screen.queryByText("gamma-reports")).not.toBeInTheDocument();
    expect(calls.some((call) => call.searchParams.get("environment") === "production")).toBe(true);

    await user.selectOptions(screen.getByRole("combobox", { name: "Filter by connection status" }), "FAILED");
    expect(await screen.findByText("No databases match your filters")).toBeInTheDocument();
    expect(calls.some((call) => call.searchParams.get("connectionStatus") === "FAILED")).toBe(true);

    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    await waitFor(() => expect(screen.getByText("alpha-core")).toBeInTheDocument());
    expect(screen.getByText("beta-payments")).toBeInTheDocument();
    expect(screen.getByText("gamma-reports")).toBeInTheDocument();
    expect(screen.queryByText("No databases match your filters")).not.toBeInTheDocument();
  });

  it("adds a database using sensible defaults and PostgreSQL port auto-population", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const { calls } = installBackend();
    const { user } = renderApp();

    expect(await screen.findByText("No database profiles yet")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Add database" })[0]);

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Add database" })).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Environment")).toHaveValue("development");
    expect(within(dialog).getByLabelText("Database type")).toHaveValue("postgresql");
    expect(within(dialog).getByLabelText("Port")).toHaveValue("5432");
    expect(within(dialog).getByLabelText("TLS mode")).toHaveValue("prefer");
    expect(within(dialog).getByLabelText("Monitoring enabled")).toBeChecked();

    await user.clear(within(dialog).getByLabelText("Port"));
    await user.type(within(dialog).getByLabelText("Port"), "6543");
    expect(within(dialog).getByLabelText("Port")).toHaveValue("6543");
    fireEvent.change(within(dialog).getByLabelText("Database type"), { target: { value: "postgresql" } });
    expect(within(dialog).getByLabelText("Port")).toHaveValue("5432");

    await user.type(within(dialog).getByLabelText("Database name"), "new-core-db");
    await user.selectOptions(within(dialog).getByLabelText("Environment"), "production");
    await user.type(within(dialog).getByLabelText("Hostname / IP address"), "db.internal");
    await user.type(within(dialog).getByLabelText("Target database name"), "core_banking");
    await user.type(within(dialog).getByLabelText("Username"), "sentinel_ro");
    await user.type(within(dialog).getByLabelText("Password"), "TopSecret123!");
    await user.type(within(dialog).getByLabelText("Owner / responsible team"), "Core Team");
    await user.click(within(dialog).getByRole("button", { name: "Add database" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText("new-core-db")).toBeInTheDocument();
    expect(screen.queryByText("No database profiles yet")).not.toBeInTheDocument();

    const post = calls.find((call) => call.method === "POST" && call.pathname === "/api/databases");
    expect(post?.body).toEqual({
      name: "new-core-db",
      environment: "production",
      host: "db.internal",
      port: 5432,
      databaseName: "core_banking",
      username: "sentinel_ro",
      ownerTeam: "Core Team",
      description: null,
      tlsMode: "prefer",
      isEnabled: true,
      password: "TopSecret123!",
    });
    expect(document.body.textContent).not.toContain("TopSecret123!");
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("validates the form client-side and maps server validation errors to fields", async () => {
    installBackend({
      profiles: [makeProfile({ id: "db-1", name: "core-banking-prod" })],
    });
    const { user } = renderApp();

    await screen.findByText("core-banking-prod");
    await user.click(screen.getAllByRole("button", { name: "Add database" })[0]);
    const dialog = await screen.findByRole("dialog");

    await user.click(within(dialog).getByRole("button", { name: "Add database" }));
    expect(within(dialog).getByText("Database name is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("Hostname or IP address is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("Target database name is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("Username is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("Password is required.")).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Database name"), "core-banking-prod");
    await user.type(within(dialog).getByLabelText("Hostname / IP address"), "db.internal");
    await user.type(within(dialog).getByLabelText("Target database name"), "core_banking");
    await user.type(within(dialog).getByLabelText("Username"), "sentinel_ro");
    await user.type(within(dialog).getByLabelText("Password"), "TopSecret123!");
    await user.click(within(dialog).getByRole("button", { name: "Add database" }));

    expect(
      await within(dialog).findByText('A database profile named "core-banking-prod" already exists.'),
    ).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Database name")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    await user.selectOptions(within(dialog).getByLabelText("Credential type"), "secret_reference");
    expect(within(dialog).queryByLabelText("Password")).not.toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Secret reference"), "not-a-reference");
    await user.click(within(dialog).getByRole("button", { name: "Add database" }));
    expect(
      within(dialog).getByText("Use the format env:VARIABLE_NAME (letters, digits, and underscores)."),
    ).toBeInTheDocument();
  });

  it("edits a live profile without resubmitting the stored credential and can rotate the password", async () => {
    const { calls } = installBackend({
      profiles: [
        makeProfile({
          id: "db-1",
          name: "core-banking-prod",
          ownerTeam: "Core Banking Platform",
          description: "Primary core banking database",
        }),
      ],
    });
    const { user } = renderApp();

    await screen.findByText("core-banking-prod");
    await user.click(screen.getByRole("button", { name: "Edit core-banking-prod" }));
    let dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Edit database" })).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Database name")).toHaveValue("core-banking-prod");
    expect(within(dialog).getByLabelText("Hostname / IP address")).toHaveValue("127.0.0.1");
    expect(within(dialog).getByLabelText("Credential type")).toHaveValue("keep");
    expect(within(dialog).queryByLabelText("Password")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain("password_ciphertext");

    const ownerInput = within(dialog).getByLabelText("Owner / responsible team");
    await user.clear(ownerInput);
    await user.type(ownerInput, "Core Platform v2");
    const descriptionInput = within(dialog).getByLabelText("Description");
    await user.clear(descriptionInput);
    await user.type(descriptionInput, "Updated description");
    await user.click(within(dialog).getByLabelText("Monitoring enabled"));
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const row = screen.getByText("core-banking-prod").closest("tr") as HTMLElement;
    expect(within(row).getByText("Core Platform v2")).toBeInTheDocument();
    expect(within(row).getByText("Disabled")).toBeInTheDocument();

    const firstPut = calls.find((call) => call.method === "PUT" && call.pathname === "/api/databases/db-1");
    expect(firstPut?.body).toMatchObject({
      name: "core-banking-prod",
      host: "127.0.0.1",
      ownerTeam: "Core Platform v2",
      description: "Updated description",
      isEnabled: false,
    });
    expect(firstPut?.body).not.toHaveProperty("password");
    expect(firstPut?.body).not.toHaveProperty("secretReference");

    await user.click(screen.getByRole("button", { name: "Edit core-banking-prod" }));
    dialog = await screen.findByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText("Credential type"), "password");
    await user.type(within(dialog).getByLabelText("Password"), "RotatedSecret!42");
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    const puts = calls.filter((call) => call.method === "PUT" && call.pathname === "/api/databases/db-1");
    expect(puts).toHaveLength(2);
    expect(puts[1].body).toHaveProperty("password", "RotatedSecret!42");
    expect(document.body.textContent).not.toContain("RotatedSecret!42");
  });

  it("deletes a profile only after confirmation", async () => {
    const { calls } = installBackend({
      profiles: [makeProfile({ id: "db-1", name: "core-banking-prod" })],
    });
    const { user } = renderApp();

    await screen.findByText("core-banking-prod");
    await user.click(screen.getByRole("button", { name: "Delete core-banking-prod" }));

    let dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Delete database profile?" })).toBeInTheDocument();
    expect(within(dialog).getByText("core-banking-prod")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByText("core-banking-prod")).toBeInTheDocument();
    expect(calls.some((call) => call.method === "DELETE")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Delete core-banking-prod" }));
    dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Delete database" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(screen.queryByText("core-banking-prod")).not.toBeInTheDocument());
    expect(await screen.findByText("No database profiles yet")).toBeInTheDocument();
    expect(calls.filter((call) => call.method === "DELETE" && call.pathname === "/api/databases/db-1")).toHaveLength(1);
  });

  it("runs live connection tests and shows success, latency, version, and failure explanations", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    installBackend({
      profiles: [
        makeProfile({ id: "db-1", name: "core-banking-prod", connectionStatus: "UNKNOWN" }),
        makeProfile({
          id: "db-2",
          name: "payments-uat",
          environment: "uat",
          host: "payments-uat.internal",
          databaseName: "payments",
          connectionStatus: "UNKNOWN",
        }),
      ],
      testOutcomes: {
        "payments-uat": {
          success: false,
          latencyMs: 37,
          serverVersion: null,
          errorCode: "authentication_failed",
          errorMessage:
            "PostgreSQL rejected the credentials. Check the username and the configured password or secret reference.",
        },
      },
    });
    const { user } = renderApp();

    await screen.findByText("core-banking-prod");
    await user.click(screen.getByRole("button", { name: "Test connection for core-banking-prod" }));

    let dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Test connection" })).toBeInTheDocument();
    expect(await within(dialog).findByText("Connection successful")).toBeInTheDocument();
    expect(within(dialog).getByText("12 ms")).toBeInTheDocument();
    expect(within(dialog).getByText("PostgreSQL 16.4 on aarch64-unknown-linux-gnu")).toBeInTheDocument();
    expect(within(dialog).getByText("Live result.")).toBeInTheDocument();
    expect(within(dialog).getByText("Live")).toBeInTheDocument();
    expect(within(dialog).queryByText("Simulated")).not.toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    const firstRow = screen.getByText("core-banking-prod").closest("tr") as HTMLElement;
    await waitFor(() => expect(within(firstRow).getByText("Connected")).toBeInTheDocument());
    expect(within(firstRow).getByText("12 ms")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Test connection for payments-uat" }));
    dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Connection failed")).toBeInTheDocument();
    expect(within(dialog).getByText("37 ms")).toBeInTheDocument();
    expect(within(dialog).getByText("Not available")).toBeInTheDocument();
    expect(within(dialog).getByText("authentication_failed")).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        "PostgreSQL rejected the credentials. Check the username and the configured password or secret reference.",
      ),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("Error explanation")).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    const secondRow = screen.getByText("payments-uat").closest("tr") as HTMLElement;
    await waitFor(() => expect(within(secondRow).getByText("Failed")).toBeInTheDocument());
    expect(within(secondRow).getByText(/authentication_failed/)).toBeInTheDocument();
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("marks demo profiles read-only, labels them as mock, and shows simulated test results", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    installBackend({
      demoMode: true,
      profiles: [
        makeProfile({
          id: "mock-1",
          name: "core-banking-prod",
          dataSource: "mock",
          scenarioKey: "healthy",
          hasPassword: false,
          credentialType: "none",
          connectionStatus: "CONNECTED",
          lastConnectionCheckedAt: "2026-12-17T09:45:00Z",
          lastConnectionLatencyMs: 18,
          lastServerVersion: "PostgreSQL 16.4 (simulated)",
          isDemo: true,
          isReadOnly: true,
        }),
        makeProfile({
          id: "mock-2",
          name: "cards-prod",
          dataSource: "mock",
          scenarioKey: "unreachable",
          hasPassword: false,
          credentialType: "none",
          connectionStatus: "FAILED",
          lastConnectionCheckedAt: "2026-12-17T09:45:00Z",
          lastConnectionLatencyMs: 5001,
          lastConnectionErrorCode: "connection_timeout",
          lastServerVersion: null,
          isDemo: true,
          isReadOnly: true,
        }),
      ],
      testOutcomes: {
        "cards-prod": {
          success: false,
          simulated: true,
          dataSource: "mock",
          latencyMs: 5001,
          serverVersion: null,
          errorCode: "connection_timeout",
          errorMessage: "The simulated target did not respond within 5000 ms.",
        },
      },
    });
    const { user } = renderApp();

    await screen.findByText("cards-prod");
    expect(screen.getByText("DEMO MODE")).toBeInTheDocument();
    expect(screen.getAllByText("Mock").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("Simulated").length).toBeGreaterThanOrEqual(2);

    const coreRow = screen.getByText("core-banking-prod").closest("tr") as HTMLElement;
    expect(within(coreRow).getByText("Connected")).toBeInTheDocument();
    expect(within(coreRow).getByText("Simulated")).toBeInTheDocument();
    expect(within(coreRow).getByRole("button", { name: "Edit core-banking-prod" })).toBeDisabled();
    expect(within(coreRow).getByRole("button", { name: "Delete core-banking-prod" })).toBeDisabled();
    expect(within(coreRow).getByRole("button", { name: "Test connection for core-banking-prod" })).toBeEnabled();

    const cardsRow = screen.getByText("cards-prod").closest("tr") as HTMLElement;
    expect(within(cardsRow).getByText("Failed")).toBeInTheDocument();
    expect(within(cardsRow).getByText(/connection_timeout/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Test connection for cards-prod" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Connection failed")).toBeInTheDocument();
    expect(within(dialog).getByText("5001 ms")).toBeInTheDocument();
    expect(within(dialog).getByText("Not available")).toBeInTheDocument();
    expect(within(dialog).getByText("The simulated target did not respond within 5000 ms.")).toBeInTheDocument();
    expect(within(dialog).getByText("Simulated demo result.")).toBeInTheDocument();
    expect(within(dialog).getByText("Simulated")).toBeInTheDocument();
    expect(within(dialog).queryByText("Live result.")).not.toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("shows an actionable error state when the inventory request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );

    renderApp();

    expect(await screen.findByText("Database inventory is unavailable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeEnabled();
  });
});
