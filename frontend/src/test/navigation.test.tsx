import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/app/queryClient";
import { AppRoutes } from "@/router";

const healthPayload = {
  status: "ok",
  service: "DB Sentinel API",
  version: "0.1.0",
  environment: "development",
  mockMode: true,
  dataSource: "mock",
  database: { status: "connected" },
  timestamp: "2026-12-17T10:00:00Z",
};

const overviewPayload = {
  mockMode: true,
  dataSource: "mock",
  generatedAt: "2026-12-17T10:00:00Z",
  summary: {
    totalDatabases: 0,
    enabledDatabases: 0,
    pausedDatabases: 0,
    healthy: 0,
    warning: 0,
    critical: 0,
    unknown: 0,
    notApplicable: 0,
  },
  attention: [],
  recentChecks: [],
};

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

function renderAt(path = "/") {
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
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  return { user: userEvent.setup() };
}

describe("DB Sentinel application shell", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
        const pathname = new URL(url, "http://localhost").pathname;
        if (pathname === "/api/health") {
          return jsonResponse(healthPayload);
        }
        if (pathname === "/api/overview") {
          return jsonResponse(overviewPayload);
        }
        if (pathname === "/api/databases") {
          return jsonResponse({
            items: [],
            total: 0,
            demoMode: false,
            generatedAt: "2026-12-17T10:00:00Z",
          });
        }
        return jsonResponse({ detail: "Not Found", code: "not_found" }, 404);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders the overview empty states, mock labels, and live platform connectivity", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});

    renderAt("/");

    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
    expect(await screen.findByText("Operational")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText("No databases to review yet")).toBeInTheDocument();
    expect(screen.getByText("No health checks recorded")).toBeInTheDocument();
    expect(screen.getByText("DEMO MODE")).toBeInTheDocument();
    expect(screen.getAllByText("Mock").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Development").length).toBeGreaterThan(0);
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("navigates between every primary section without console errors", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const { user } = renderAt("/");

    await screen.findByText("No databases to review yet");

    const destinations = [
      { link: "Database Inventory", path: "/inventory", title: "Database Inventory", empty: "No database profiles yet" },
      { link: "Health Checks", path: "/health-checks", title: "Health Checks", empty: "No health checks recorded" },
      { link: "Settings", path: "/settings", title: "Settings", empty: "No settings available yet" },
      { link: "Overview", path: "/", title: "Overview", empty: "No databases to review yet" },
    ];

    for (const destination of destinations) {
      await user.click(screen.getByRole("link", { name: destination.link }));

      expect(await screen.findByRole("heading", { level: 1, name: destination.title })).toBeInTheDocument();
      expect(screen.getByText(destination.empty)).toBeInTheDocument();
      expect(screen.getByTestId("location")).toHaveTextContent(destination.path);
    }

    expect(consoleError).not.toHaveBeenCalled();
  });

  it("shows an actionable error state when the API is unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );

    renderAt("/");

    expect(await screen.findByText("Overview data is unavailable")).toBeInTheDocument();
    expect(await screen.findByText("Unreachable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeEnabled();
  });
});
