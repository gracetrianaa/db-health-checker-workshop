import type { ConnectionStatus, DatabaseEnvironment, TlsMode } from "@/api/types";

export const ENVIRONMENT_LABELS: Record<DatabaseEnvironment, string> = {
  production: "Production",
  uat: "UAT",
  development: "Development",
};

export const ENVIRONMENT_OPTIONS: DatabaseEnvironment[] = ["production", "uat", "development"];

export const ENVIRONMENT_BADGE_STYLES: Record<DatabaseEnvironment, string> = {
  production: "border-rose-200 bg-rose-50 text-rose-700",
  uat: "border-amber-200 bg-amber-50 text-amber-800",
  development: "border-sky-200 bg-sky-50 text-sky-700",
};

export const TLS_MODE_LABELS: Record<TlsMode, string> = {
  prefer: "Prefer TLS (default)",
  require: "Require TLS",
  "verify-full": "Verify full certificate",
  disable: "Disable TLS",
};

export const TLS_MODE_OPTIONS: TlsMode[] = ["prefer", "require", "verify-full", "disable"];

export const CONNECTION_STATUS_LABELS: Record<ConnectionStatus, string> = {
  CONNECTED: "Connected",
  FAILED: "Failed",
  UNKNOWN: "Not tested",
};

export const CONNECTION_STATUS_OPTIONS: ConnectionStatus[] = ["CONNECTED", "FAILED", "UNKNOWN"];

export const CONNECTION_STATUS_BADGE_STYLES: Record<ConnectionStatus, { badge: string; dot: string }> = {
  CONNECTED: {
    badge: "border-emerald-200 bg-emerald-50 text-emerald-700",
    dot: "bg-emerald-500",
  },
  FAILED: {
    badge: "border-red-200 bg-red-50 text-red-700",
    dot: "bg-red-500",
  },
  UNKNOWN: {
    badge: "border-slate-300 border-dashed bg-slate-50 text-slate-600",
    dot: "bg-slate-400",
  },
};

export const SECRET_REFERENCE_PATTERN = /^env:[A-Za-z_][A-Za-z0-9_]*$/;
