(function attachRuntimeConfigContract(root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.IZI_RUNTIME_CONFIG_CONTRACT = api;
})(typeof window === "object" ? window : null, function createRuntimeConfigContract() {
  "use strict";
  const ENVIRONMENTS = new Set(["development", "staging", "production"]);
  const PROJECT_REF_PATTERN = /^[a-z0-9]{20}$/;
  const PUBLISHABLE_KEY_PATTERN = /^sb_publishable_[A-Za-z0-9_-]{12,}$/;

  function failure(code) { return { ok: false, code }; }

  function validateRuntimeConfig(candidate) {
    if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) {
      return failure("RUNTIME_CONFIG_MISSING");
    }
    const environment = candidate.environment;
    const projectRef = candidate.projectRef;
    const supabaseUrl = candidate.supabaseUrl;
    const publishableKey = candidate.publishableKey;

    if (!ENVIRONMENTS.has(environment)) return failure("RUNTIME_ENVIRONMENT_INVALID");
    if (typeof projectRef !== "string" || typeof supabaseUrl !== "string" ||
        typeof publishableKey !== "string") return failure("RUNTIME_CONFIG_INCOMPLETE");
    if (!PUBLISHABLE_KEY_PATTERN.test(publishableKey)) return failure("RUNTIME_PUBLISHABLE_KEY_INVALID");

    let parsed;
    try { parsed = new URL(supabaseUrl); }
    catch { return failure("RUNTIME_SUPABASE_URL_INVALID"); }

    if (parsed.username || parsed.password || parsed.search || parsed.hash || parsed.pathname !== "/") {
      return failure("RUNTIME_SUPABASE_URL_INVALID");
    }

    const localDevelopment = environment === "development" &&
      projectRef === "local" && parsed.protocol === "http:" &&
      (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost") &&
      parsed.port === "54321";
    const hostedProject = PROJECT_REF_PATTERN.test(projectRef) &&
      parsed.protocol === "https:" &&
      parsed.hostname === projectRef + ".supabase.co" &&
      parsed.port === "";

    if (!localDevelopment && !hostedProject) return failure("RUNTIME_PROJECT_IDENTITY_MISMATCH");

    return {
      ok: true,
      config: Object.freeze({
        environment,
        projectRef,
        supabaseUrl: parsed.origin,
        publishableKey,
      }),
    };
  }

  return Object.freeze({ validateRuntimeConfig });
});
