export type IziEnvironment = "development" | "staging" | "production";

export type ProjectRuntimeConfig = {
  environment: IziEnvironment;
  projectRef: string;
  projectUrl: string;
  publishableKey: string;
  allowedOrigins: readonly string[];
};

const PROJECT_REF_PATTERN = /^[a-z0-9]{20}$/;
const PUBLISHABLE_KEY_PATTERN = /^sb_publishable_[A-Za-z0-9_-]{12,}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function isSafePublishableKey(value: unknown): value is string {
  if (typeof value !== "string" || value.length === 0) return false;
  if (PUBLISHABLE_KEY_PATTERN.test(value)) return true;

  // Legacy anon JWTs remain supported, but service_role JWTs are never accepted.
  const segments = value.split(".");
  if (segments.length !== 3 || !segments[0].startsWith("eyJ")) return false;
  try {
    const normalized = segments[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized + "=".repeat((4 - normalized.length % 4) % 4);
    const bytes = Uint8Array.from(atob(padded), (character) => character.charCodeAt(0));
    const payload = JSON.parse(new TextDecoder().decode(bytes)) as Record<string, unknown>;
    return payload.role === "anon";
  } catch {
    return false;
  }
}

function readPublishableKey(env: Record<string, string | undefined>): string | null {
  const keyMap = env.SUPABASE_PUBLISHABLE_KEYS;
  let candidate: unknown;
  if (keyMap !== undefined) {
    try {
      const parsed: unknown = JSON.parse(keyMap);
      if (!isRecord(parsed) || typeof parsed.default !== "string") return null;
      candidate = parsed.default;
    } catch {
      return null;
    }
  } else {
    candidate = env.SUPABASE_PUBLISHABLE_KEY ?? env.SUPABASE_ANON_KEY;
  }
  return isSafePublishableKey(candidate) ? candidate : null;
}

function parseAllowedOrigins(
  raw: string | undefined,
  environment: IziEnvironment,
): readonly string[] | null {
  if (typeof raw !== "string" || raw.length === 0) return null;
  let values: unknown;
  try { values = JSON.parse(raw); } catch { return null; }
  if (!Array.isArray(values) || values.length === 0 || values.length > 20) return null;

  const origins: string[] = [];
  for (const item of values) {
    if (typeof item !== "string" || origins.includes(item)) return null;
    if (item === "null") {
      if (environment !== "development") return null;
      origins.push(item);
      continue;
    }
    try {
      const parsed = new URL(item);
      const localDevelopment = environment === "development" &&
        parsed.protocol === "http:" &&
        (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1");
      const hostedOrigin = parsed.protocol === "https:";
      if ((!localDevelopment && !hostedOrigin) || parsed.origin !== item ||
          parsed.username || parsed.password || parsed.pathname !== "/" ||
          parsed.search || parsed.hash) return null;
      origins.push(item);
    } catch {
      return null;
    }
  }
  return Object.freeze(origins);
}

export function resolveProjectRuntimeConfig(
  env: Record<string, string | undefined>,
): ProjectRuntimeConfig | null {
  const environment = env.IZI_ENVIRONMENT;
  if (environment !== "development" && environment !== "staging" && environment !== "production") {
    return null;
  }

  const projectRef = env.IZI_EXPECTED_PROJECT_REF ?? "";
  const rawProjectUrl = env.SUPABASE_URL ?? "";
  let parsedProjectUrl: URL;
  try { parsedProjectUrl = new URL(rawProjectUrl); } catch { return null; }
  if (parsedProjectUrl.username || parsedProjectUrl.password ||
      parsedProjectUrl.search || parsedProjectUrl.hash ||
      parsedProjectUrl.pathname !== "/") return null;

  const localDevelopment = environment === "development" &&
    projectRef === "local" &&
    parsedProjectUrl.protocol === "http:" &&
    (parsedProjectUrl.hostname === "kong" ||
      parsedProjectUrl.hostname === "localhost" ||
      parsedProjectUrl.hostname === "127.0.0.1") &&
    (parsedProjectUrl.port === "8000" || parsedProjectUrl.port === "54321");

  const hostedProject = PROJECT_REF_PATTERN.test(projectRef) &&
    parsedProjectUrl.protocol === "https:" &&
    parsedProjectUrl.hostname === projectRef + ".supabase.co" &&
    parsedProjectUrl.port === "";

  if (!localDevelopment && !hostedProject) return null;

  const publishableKey = readPublishableKey(env);
  const allowedOrigins = parseAllowedOrigins(env.IZI_ALLOWED_ORIGINS, environment);
  if (!publishableKey || !allowedOrigins) return null;

  return Object.freeze({
    environment,
    projectRef,
    projectUrl: parsedProjectUrl.origin,
    publishableKey,
    allowedOrigins,
  });
}
