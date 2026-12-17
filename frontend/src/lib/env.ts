const ENVIRONMENT_LABELS: Record<string, string> = {
  development: "Development",
  test: "Test",
  staging: "Staging",
  production: "Production",
};

export function getAppEnvironment(): { key: string; label: string } {
  const key = (import.meta.env.VITE_APP_ENV ?? "development").trim().toLowerCase();
  return { key, label: ENVIRONMENT_LABELS[key] ?? key.charAt(0).toUpperCase() + key.slice(1) };
}
