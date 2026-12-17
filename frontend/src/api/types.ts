export type HealthStatus = "HEALTHY" | "WARNING" | "CRITICAL" | "UNKNOWN" | "NOT_APPLICABLE";
export type DataSource = "mock" | "live";

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  mockMode: boolean;
  dataSource: DataSource;
  database: {
    status: "connected" | "disconnected";
  };
  timestamp: string;
}

export interface OverviewSummary {
  totalDatabases: number;
  enabledDatabases: number;
  pausedDatabases: number;
  healthy: number;
  warning: number;
  critical: number;
  unknown: number;
  notApplicable: number;
}

export interface AttentionItem {
  id: string;
  name: string;
  environment: string;
  scenarioKey: string | null;
  lastStatus: HealthStatus;
  lastCheckedAt: string | null;
}

export interface RecentCheckItem {
  id: string;
  databaseId: string;
  databaseName: string;
  triggerType: "scheduled" | "manual";
  executionStatus: "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELLED";
  overallStatus: HealthStatus | null;
  startedAt: string | null;
  finishedAt: string | null;
  durationMs: number | null;
  scenarioKey: string | null;
}

export interface OverviewResponse {
  mockMode: boolean;
  dataSource: DataSource;
  generatedAt: string;
  summary: OverviewSummary;
  attention: AttentionItem[];
  recentChecks: RecentCheckItem[];
}

export type DatabaseEnvironment = "production" | "uat" | "development";
export type TlsMode = "disable" | "prefer" | "require" | "verify-full";
export type ConnectionStatus = "UNKNOWN" | "CONNECTED" | "FAILED";
export type CredentialType = "password" | "secret_reference" | "none";

export interface DatabaseProfile {
  id: string;
  name: string;
  environment: DatabaseEnvironment;
  host: string;
  port: number;
  databaseName: string;
  username: string;
  engine: "postgresql";
  dataSource: DataSource;
  scenarioKey: string | null;
  ownerTeam: string | null;
  description: string | null;
  tlsMode: TlsMode;
  isEnabled: boolean;
  hasPassword: boolean;
  secretReference: string | null;
  credentialType: CredentialType;
  connectionStatus: ConnectionStatus;
  lastConnectionCheckedAt: string | null;
  lastConnectionLatencyMs: number | null;
  lastServerVersion: string | null;
  lastConnectionErrorCode: string | null;
  lastConnectionErrorMessage: string | null;
  isDemo: boolean;
  isReadOnly: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface DatabaseListResponse {
  items: DatabaseProfile[];
  total: number;
  demoMode: boolean;
  generatedAt: string;
}

export interface DatabaseProfilePayload {
  name: string;
  environment: DatabaseEnvironment;
  host: string;
  port: number;
  databaseName: string;
  username: string;
  password?: string;
  secretReference?: string;
  ownerTeam?: string | null;
  description?: string | null;
  tlsMode: TlsMode;
  isEnabled: boolean;
}

export type DatabaseProfileUpdatePayload = Partial<DatabaseProfilePayload>;

export interface DatabaseFilters {
  search?: string;
  environment?: DatabaseEnvironment | "";
  connectionStatus?: ConnectionStatus | "";
}

export interface ConnectionTestResult {
  profileId: string;
  success: boolean;
  latencyMs: number;
  serverVersion: string | null;
  errorCode: string | null;
  errorMessage: string | null;
  dataSource: DataSource;
  simulated: boolean;
  testedAt: string;
}

export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  code: string;
  instance?: string;
  requestId?: string;
  errors?: Array<{ field: string; message: string; type: string }>;
}
