import { useEffect, useState, type FormEvent } from "react";
import { Loader2, LockKeyhole, ShieldAlert } from "lucide-react";

import { api, ApiError } from "@/api/client";
import { invalidateInventory } from "@/api/queries";
import type {
  DatabaseEnvironment,
  DatabaseProfile,
  DatabaseProfilePayload,
  DatabaseProfileUpdatePayload,
  TlsMode,
} from "@/api/types";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import {
  ENVIRONMENT_LABELS,
  ENVIRONMENT_OPTIONS,
  SECRET_REFERENCE_PATTERN,
  TLS_MODE_LABELS,
  TLS_MODE_OPTIONS,
} from "@/features/inventory/labels";
import { cn } from "@/lib/utils";
import { useQueryClient } from "@tanstack/react-query";

type CredentialMode = "keep" | "password" | "secret_reference";

type FieldErrors = Partial<Record<string, string>>;

interface DatabaseFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  profile: DatabaseProfile | null;
  onSaved: () => void;
}

function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) {
    return null;
  }
  return (
    <p id={id} role="alert" className="text-xs leading-5 text-red-600">
      {message}
    </p>
  );
}

function serverFieldErrors(error: ApiError): { fieldErrors: FieldErrors; formError: string | null } {
  const fieldErrors: FieldErrors = {};
  let formError: string | null = null;
  for (const item of error.fieldErrors) {
    const key = item.field.replace(/^body\.?/, "");
    if (!key) {
      formError = formError ?? item.message;
    } else if (!fieldErrors[key]) {
      fieldErrors[key] = item.message;
    }
  }
  if (error.code === "database_name_conflict") {
    fieldErrors.name = error.message;
  } else if (error.code === "database_target_conflict") {
    fieldErrors.host = error.message;
  } else if (Object.keys(fieldErrors).length === 0 && error.code !== "validation_error") {
    formError = formError ?? error.message;
  }
  return { fieldErrors, formError };
}

export function DatabaseFormDialog({ open, onOpenChange, profile, onSaved }: DatabaseFormDialogProps) {
  const queryClient = useQueryClient();
  const isEdit = profile !== null;

  const [name, setName] = useState("");
  const [environment, setEnvironment] = useState<DatabaseEnvironment>("development");
  const [host, setHost] = useState("");
  const [port, setPort] = useState("5432");
  const [databaseName, setDatabaseName] = useState("");
  const [username, setUsername] = useState("");
  const [credentialMode, setCredentialMode] = useState<CredentialMode>("password");
  const [password, setPassword] = useState("");
  const [secretReference, setSecretReference] = useState("");
  const [tlsMode, setTlsMode] = useState<TlsMode>("prefer");
  const [ownerTeam, setOwnerTeam] = useState("");
  const [description, setDescription] = useState("");
  const [isEnabled, setIsEnabled] = useState(true);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    setErrors({});
    setFormError(null);
    setSubmitting(false);
    setPassword("");
    if (profile) {
      setName(profile.name);
      setEnvironment(profile.environment);
      setHost(profile.host);
      setPort(String(profile.port));
      setDatabaseName(profile.databaseName);
      setUsername(profile.username);
      setCredentialMode("keep");
      setSecretReference("");
      setTlsMode(profile.tlsMode);
      setOwnerTeam(profile.ownerTeam ?? "");
      setDescription(profile.description ?? "");
      setIsEnabled(profile.isEnabled);
    } else {
      setName("");
      setEnvironment("development");
      setHost("");
      setPort("5432");
      setDatabaseName("");
      setUsername("");
      setCredentialMode("password");
      setSecretReference("");
      setTlsMode("prefer");
      setOwnerTeam("");
      setDescription("");
      setIsEnabled(true);
    }
  }, [open, profile]);

  const credentialOptions: Array<{ value: CredentialMode; label: string }> = isEdit
    ? [
        { value: "keep", label: "Keep current credential" },
        { value: "password", label: "Set a new password" },
        { value: "secret_reference", label: "Use an external secret reference" },
      ]
    : [
        { value: "password", label: "Password (encrypted at rest)" },
        { value: "secret_reference", label: "External secret reference" },
      ];

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nextErrors: FieldErrors = {};
    const trimmedName = name.trim();
    const trimmedHost = host.trim();
    const trimmedDatabaseName = databaseName.trim();
    const trimmedUsername = username.trim();
    const trimmedPort = port.trim();
    const portNumber = Number(trimmedPort);

    if (!trimmedName) {
      nextErrors.name = "Database name is required.";
    } else if (trimmedName.length > 120) {
      nextErrors.name = "Database name must be at most 120 characters.";
    }
    if (!trimmedHost) {
      nextErrors.host = "Hostname or IP address is required.";
    }
    if (!trimmedPort || !Number.isInteger(portNumber) || portNumber < 1 || portNumber > 65535) {
      nextErrors.port = "Port must be a whole number between 1 and 65535.";
    }
    if (!trimmedDatabaseName) {
      nextErrors.databaseName = "Target database name is required.";
    } else if (/\s/.test(trimmedDatabaseName)) {
      nextErrors.databaseName = "Target database name must not contain spaces.";
    }
    if (!trimmedUsername) {
      nextErrors.username = "Username is required.";
    } else if (/\s/.test(trimmedUsername)) {
      nextErrors.username = "Username must not contain spaces.";
    }
    if (credentialMode === "password" && password === "") {
      nextErrors.password = isEdit ? "Enter a new password, or keep the current credential." : "Password is required.";
    }
    if (
      credentialMode === "secret_reference" &&
      !SECRET_REFERENCE_PATTERN.test(secretReference.trim())
    ) {
      nextErrors.secretReference = "Use the format env:VARIABLE_NAME (letters, digits, and underscores).";
    }
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      setFormError(null);
      return;
    }

    setSubmitting(true);
    setErrors({});
    setFormError(null);

    const base: DatabaseProfilePayload = {
      name: trimmedName,
      environment,
      host: trimmedHost,
      port: portNumber,
      databaseName: trimmedDatabaseName,
      username: trimmedUsername,
      ownerTeam: ownerTeam.trim() || null,
      description: description.trim() || null,
      tlsMode,
      isEnabled,
    };

    try {
      if (profile) {
        const payload: DatabaseProfileUpdatePayload = { ...base };
        if (credentialMode === "password") {
          payload.password = password;
        } else if (credentialMode === "secret_reference") {
          payload.secretReference = secretReference.trim();
        }
        await api.updateDatabase(profile.id, payload);
      } else {
        const payload: DatabaseProfilePayload =
          credentialMode === "password"
            ? { ...base, password }
            : { ...base, secretReference: secretReference.trim() };
        await api.createDatabase(payload);
      }
      await invalidateInventory(queryClient);
      onSaved();
    } catch (error) {
      if (error instanceof ApiError) {
        const mapped = serverFieldErrors(error);
        setErrors(mapped.fieldErrors);
        setFormError(mapped.formError);
      } else {
        setFormError("The database profile could not be saved. Try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (submitting ? undefined : onOpenChange(next))}>
      <DialogContent className="max-w-2xl" closeLabel="Close database form">
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit database" : "Add database"}</DialogTitle>
          <DialogDescription>
            {isEdit
              ? "Update the PostgreSQL inventory profile. Credentials are never returned by the API; leave the credential unchanged to keep the stored secret."
              : "Register a PostgreSQL instance. Connection policy checks run before the profile is saved; the password is encrypted at rest and never returned by the API."}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          {formError ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800"
            >
              <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <span>{formError}</span>
            </div>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor="database-name">Database name</Label>
            <Input
              id="database-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. core-banking-prod"
              aria-invalid={Boolean(errors.name)}
              aria-describedby={errors.name ? "database-name-error" : undefined}
              autoComplete="off"
            />
            <FieldError id="database-name-error" message={errors.name} />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="environment">Environment</Label>
              <Select
                id="environment"
                value={environment}
                onChange={(event) => setEnvironment(event.target.value as DatabaseEnvironment)}
                aria-invalid={Boolean(errors.environment)}
                aria-describedby={errors.environment ? "environment-error" : undefined}
              >
                {ENVIRONMENT_OPTIONS.map((value) => (
                  <option key={value} value={value}>
                    {ENVIRONMENT_LABELS[value]}
                  </option>
                ))}
              </Select>
              <FieldError id="environment-error" message={errors.environment} />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="database-type">Database type</Label>
              <Select
                id="database-type"
                value="postgresql"
                onChange={() => setPort("5432")}
                aria-describedby="database-type-hint"
              >
                <option value="postgresql">PostgreSQL</option>
              </Select>
              <p id="database-type-hint" className="text-xs leading-5 text-muted-foreground">
                Release 1 supports PostgreSQL only. Selecting PostgreSQL resets the port to 5432.
              </p>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_120px]">
            <div className="space-y-1.5">
              <Label htmlFor="host">Hostname / IP address</Label>
              <Input
                id="host"
                value={host}
                onChange={(event) => setHost(event.target.value)}
                placeholder="e.g. db.internal or 10.0.0.12"
                aria-invalid={Boolean(errors.host)}
                aria-describedby={errors.host ? "host-error" : "host-hint"}
                autoComplete="off"
                spellCheck={false}
              />
              <FieldError id="host-error" message={errors.host} />
              {!errors.host ? (
                <p id="host-hint" className="text-xs leading-5 text-muted-foreground">
                  Must be approved by the backend connection policy (ALLOWED_DATABASE_HOSTS).
                </p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="port">Port</Label>
              <Input
                id="port"
                value={port}
                onChange={(event) => setPort(event.target.value)}
                inputMode="numeric"
                aria-invalid={Boolean(errors.port)}
                aria-describedby={errors.port ? "port-error" : undefined}
                autoComplete="off"
              />
              <FieldError id="port-error" message={errors.port} />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="target-database">Target database name</Label>
              <Input
                id="target-database"
                value={databaseName}
                onChange={(event) => setDatabaseName(event.target.value)}
                placeholder="e.g. core_banking"
                aria-invalid={Boolean(errors.databaseName)}
                aria-describedby={errors.databaseName ? "target-database-error" : undefined}
                autoComplete="off"
                spellCheck={false}
              />
              <FieldError id="target-database-error" message={errors.databaseName} />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="username">Username</Label>
              <Input
                id="username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                placeholder="e.g. sentinel_ro"
                aria-invalid={Boolean(errors.username)}
                aria-describedby={errors.username ? "username-error" : undefined}
                autoComplete="off"
                spellCheck={false}
              />
              <FieldError id="username-error" message={errors.username} />
            </div>
          </div>

          <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
            <div className="flex items-center gap-2 text-sm font-medium text-slate-800">
              <LockKeyhole className="size-4 text-slate-500" aria-hidden="true" />
              Credentials
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="credential-mode">Credential type</Label>
                <Select
                  id="credential-mode"
                  value={credentialMode}
                  onChange={(event) => {
                    setCredentialMode(event.target.value as CredentialMode);
                    setPassword("");
                    setSecretReference("");
                    setErrors((current) => ({ ...current, password: undefined, secretReference: undefined }));
                  }}
                >
                  {credentialOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              </div>

              {credentialMode === "password" ? (
                <div className="space-y-1.5">
                  <Label htmlFor="password">Password</Label>
                  <Input
                    id="password"
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder={isEdit ? "Enter a new password" : "Enter database password"}
                    autoComplete="new-password"
                    aria-invalid={Boolean(errors.password)}
                    aria-describedby={errors.password ? "password-error" : undefined}
                  />
                  <FieldError id="password-error" message={errors.password} />
                </div>
              ) : null}

              {credentialMode === "secret_reference" ? (
                <div className="space-y-1.5">
                  <Label htmlFor="secret-reference">Secret reference</Label>
                  <Input
                    id="secret-reference"
                    value={secretReference}
                    onChange={(event) => setSecretReference(event.target.value)}
                    placeholder="env:DATABASE_PASSWORD"
                    autoComplete="off"
                    spellCheck={false}
                    aria-invalid={Boolean(errors.secretReference)}
                    aria-describedby={errors.secretReference ? "secret-reference-error" : undefined}
                  />
                  <FieldError id="secret-reference-error" message={errors.secretReference} />
                </div>
              ) : null}
            </div>

            {credentialMode === "keep" && profile ? (
              <p className="text-xs leading-5 text-muted-foreground">
                {profile.credentialType === "password"
                  ? "A password is stored encrypted for this profile. Leave the credential unchanged to keep it."
                  : profile.credentialType === "secret_reference" && profile.secretReference
                    ? `Currently using secret reference ${profile.secretReference}. Leave the credential unchanged to keep it.`
                    : "No credential is stored for this profile."}
              </p>
            ) : null}
            {credentialMode === "password" ? (
              <p className="text-xs leading-5 text-muted-foreground">
                Passwords are encrypted with the backend encryption key before storage and are never logged or returned.
              </p>
            ) : null}
            {credentialMode === "secret_reference" ? (
              <p className="text-xs leading-5 text-muted-foreground">
                The backend resolves env:VARIABLE_NAME from its own environment when testing; the secret value is never
                stored in the database.
              </p>
            ) : null}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="tls-mode">TLS mode</Label>
              <Select
                id="tls-mode"
                value={tlsMode}
                onChange={(event) => setTlsMode(event.target.value as TlsMode)}
                aria-describedby="tls-mode-hint"
                aria-invalid={Boolean(errors.tlsMode)}
              >
                {TLS_MODE_OPTIONS.map((value) => (
                  <option key={value} value={value}>
                    {TLS_MODE_LABELS[value]}
                  </option>
                ))}
              </Select>
              <p id="tls-mode-hint" className="text-xs leading-5 text-muted-foreground">
                Verify full validates the server certificate and hostname against trusted CAs.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="owner-team">Owner / responsible team</Label>
              <Input
                id="owner-team"
                value={ownerTeam}
                onChange={(event) => setOwnerTeam(event.target.value)}
                placeholder="e.g. Core Banking Platform"
                autoComplete="off"
                aria-invalid={Boolean(errors.ownerTeam)}
              />
              <FieldError id="owner-team-error" message={errors.ownerTeam} />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="description">Description</Label>
            <Textarea
              id="description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Purpose, criticality, or maintenance notes for this database"
              rows={2}
              aria-invalid={Boolean(errors.description)}
            />
            <FieldError id="description-error" message={errors.description} />
          </div>

          <label
            htmlFor="monitoring-enabled"
            className={cn(
              "flex cursor-pointer items-start gap-2.5 rounded-lg border border-slate-200 p-3 text-sm",
              "hover:bg-slate-50",
            )}
          >
            <input
              id="monitoring-enabled"
              type="checkbox"
              aria-label="Monitoring enabled"
              checked={isEnabled}
              onChange={(event) => setIsEnabled(event.target.checked)}
              className="mt-0.5 size-4 shrink-0 cursor-pointer rounded border-slate-300 accent-primary"
            />
            <span>
              <span className="block font-medium text-slate-800">Monitoring enabled</span>
              <span className="mt-0.5 block text-xs leading-5 text-muted-foreground">
                Disabled profiles stay in the inventory but will be skipped by scheduled health checks.
              </span>
            </span>
          </label>

          <DialogFooter className="border-t border-border/70 pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={submitting}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : null}
              {submitting ? "Saving…" : isEdit ? "Save changes" : "Add database"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
