import { resolveProjectRuntimeConfig } from "./project-runtime-config.ts";

const KEY = "sb_publishable_test_key_0123456789abcdef";
const STAGING_REF = "stagingref1234567890";
const PRODUCTION_REF = "productionref1234567";

function base(overrides: Record<string, string> = {}): Record<string, string> {
  return {
    IZI_ENVIRONMENT: "staging",
    IZI_EXPECTED_PROJECT_REF: STAGING_REF,
    SUPABASE_URL: "https://" + STAGING_REF + ".supabase.co",
    SUPABASE_PUBLISHABLE_KEYS: JSON.stringify({ default: KEY }),
    IZI_ALLOWED_ORIGINS: JSON.stringify(["https://staging.izi.example"]),
    ...overrides,
  };
}

Deno.test("accepts an explicitly bound staging project and HTTPS dashboard origin", () => {
  const config = resolveProjectRuntimeConfig(base());
  if (!config) throw new Error("expected valid staging configuration");
  if (config.environment !== "staging" || config.projectRef !== STAGING_REF) {
    throw new Error("unexpected staging identity");
  }
  if (config.projectUrl !== "https://" + STAGING_REF + ".supabase.co") {
    throw new Error("unexpected project URL");
  }
  if (!config.allowedOrigins.includes("https://staging.izi.example")) {
    throw new Error("expected dashboard origin to be allowlisted");
  }
});

Deno.test("accepts local development only with the explicit local identity", () => {
  const config = resolveProjectRuntimeConfig(base({
    IZI_ENVIRONMENT: "development",
    IZI_EXPECTED_PROJECT_REF: "local",
    SUPABASE_URL: "http://kong:8000",
    IZI_ALLOWED_ORIGINS: JSON.stringify(["null", "http://localhost:8080"]),
  }));
  if (!config || config.projectRef !== "local" || !config.allowedOrigins.includes("null")) {
    throw new Error("expected explicit local development config");
  }
});

Deno.test("accepts production only when URL and expected project ref match", () => {
  const config = resolveProjectRuntimeConfig(base({
    IZI_ENVIRONMENT: "production",
    IZI_EXPECTED_PROJECT_REF: PRODUCTION_REF,
    SUPABASE_URL: "https://" + PRODUCTION_REF + ".supabase.co",
    IZI_ALLOWED_ORIGINS: JSON.stringify(["https://izi.example"]),
  }));
  if (!config || config.environment !== "production") {
    throw new Error("expected production configuration");
  }
});

Deno.test("fails closed when required environment or project binding is missing", () => {
  if (resolveProjectRuntimeConfig({}) !== null) throw new Error("missing config must fail");
  if (resolveProjectRuntimeConfig(base({ IZI_ENVIRONMENT: "preview" })) !== null) {
    throw new Error("unknown environment must fail");
  }
  if (resolveProjectRuntimeConfig(base({ IZI_EXPECTED_PROJECT_REF: "" })) !== null) {
    throw new Error("missing expected project ref must fail");
  }
});

Deno.test("fails closed on project URL and expected ref mismatch", () => {
  if (resolveProjectRuntimeConfig(base({
    SUPABASE_URL: "https://" + PRODUCTION_REF + ".supabase.co",
  })) !== null) throw new Error("mismatched project URL must fail");
  if (resolveProjectRuntimeConfig(base({
    SUPABASE_URL: "http://192.168.1.10:54321",
    IZI_ENVIRONMENT: "development",
    IZI_EXPECTED_PROJECT_REF: "local",
  })) !== null) throw new Error("non-loopback development URL must fail");
});

Deno.test("accepts a legacy anon JWT but rejects service-role JWTs", () => {
  const encode = (value: unknown) => btoa(JSON.stringify(value))
    .replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
  const header = encode({ alg: "HS256", typ: "JWT" });
  const anon = header + "." + encode({ role: "anon" }) + ".signature";
  const service = header + "." + encode({ role: "service_role" }) + ".signature";
  const anonEnv = base();
  delete anonEnv.SUPABASE_PUBLISHABLE_KEYS;
  anonEnv.SUPABASE_ANON_KEY = anon;
  const serviceEnv = base();
  delete serviceEnv.SUPABASE_PUBLISHABLE_KEYS;
  serviceEnv.SUPABASE_ANON_KEY = service;
  const anonConfig = resolveProjectRuntimeConfig(anonEnv);
  const serviceConfig = resolveProjectRuntimeConfig(serviceEnv);
  if (!anonConfig || serviceConfig !== null) {
    throw new Error("only public anon JWT compatibility is allowed");
  }
});

Deno.test("rejects malformed key maps and wildcard or insecure hosted CORS origins", () => {
  if (resolveProjectRuntimeConfig(base({ SUPABASE_PUBLISHABLE_KEYS: "{" })) !== null) {
    throw new Error("malformed key map must fail");
  }
  if (resolveProjectRuntimeConfig(base({ IZI_ALLOWED_ORIGINS: JSON.stringify(["*"]) })) !== null) {
    throw new Error("wildcard origin must fail");
  }
  if (resolveProjectRuntimeConfig(base({
    IZI_ALLOWED_ORIGINS: JSON.stringify(["http://staging.izi.example"]),
  })) !== null) throw new Error("hosted non-HTTPS origin must fail");
});


Deno.test("opaque null origin is rejected outside explicit local development", () => {
  if (resolveProjectRuntimeConfig(base({
    IZI_ALLOWED_ORIGINS: JSON.stringify(["null"]),
  })) !== null) throw new Error("staging must reject null origin");
});
