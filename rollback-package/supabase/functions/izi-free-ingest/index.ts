import { resolveProjectRuntimeConfig } from "../_shared/project-runtime-config.ts";
import { createFailClosedHandler } from "../_shared/fail-closed.ts";

const PROJECT_RUNTIME_CONFIG = resolveProjectRuntimeConfig({
  IZI_ENVIRONMENT: Deno.env.get("IZI_ENVIRONMENT") ?? undefined,
  IZI_EXPECTED_PROJECT_REF: Deno.env.get("IZI_EXPECTED_PROJECT_REF") ?? undefined,
  IZI_ALLOWED_ORIGINS: Deno.env.get("IZI_ALLOWED_ORIGINS") ?? undefined,
  SUPABASE_URL: Deno.env.get("SUPABASE_URL") ?? undefined,
  SUPABASE_PUBLISHABLE_KEYS: Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") ?? undefined,
  SUPABASE_PUBLISHABLE_KEY: Deno.env.get("SUPABASE_PUBLISHABLE_KEY") ?? undefined,
  SUPABASE_ANON_KEY: Deno.env.get("SUPABASE_ANON_KEY") ?? undefined,
});

if (import.meta.main) {
  Deno.serve(createFailClosedHandler({
    projectUrl: PROJECT_RUNTIME_CONFIG?.projectUrl ?? "",
    publishableKey: PROJECT_RUNTIME_CONFIG?.publishableKey ?? "",
    allowedOrigins: PROJECT_RUNTIME_CONFIG?.allowedOrigins ?? [],
  }));
}
