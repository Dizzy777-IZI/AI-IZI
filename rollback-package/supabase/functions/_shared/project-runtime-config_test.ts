import { resolveProjectRuntimeConfig } from "./project-runtime-config.ts";
const KEY = "sb_publishable_rollback_test_only_012345";
const REF = "rollbackprojref12345";
function env(overrides: Record<string, string> = {}): Record<string, string> {
  return {
    IZI_ENVIRONMENT: "staging",
    IZI_EXPECTED_PROJECT_REF: REF,
    SUPABASE_URL: "https://" + REF + ".supabase.co",
    SUPABASE_PUBLISHABLE_KEYS: JSON.stringify({ default: KEY }),
    IZI_ALLOWED_ORIGINS: JSON.stringify(["https://dashboard.example"]),
    ...overrides,
  };
}
Deno.test("rollback validator binds its explicit staging identity", () => {
  const config = resolveProjectRuntimeConfig(env());
  if (!config || config.environment !== "staging" || config.projectRef !== REF) throw new Error("bad staging identity");
});
Deno.test("rollback validator rejects missing and mismatched projects", () => {
  if (resolveProjectRuntimeConfig({}) !== null) throw new Error("missing config must fail");
  if (resolveProjectRuntimeConfig(env({ SUPABASE_URL: "https://uwbcujjekbxtieockjyd.supabase.co" })) !== null) {
    throw new Error("cross-project URL must fail");
  }
});
Deno.test("rollback validator rejects opaque null origins outside local development", () => {
  if (resolveProjectRuntimeConfig(env({ IZI_ALLOWED_ORIGINS: JSON.stringify(["null"]) })) !== null) {
    throw new Error("staging must reject null origin");
  }
});
