import { createFailClosedHandler } from "../_shared/fail-closed.ts";

const PROJECT_URL = Deno.env.get("SUPABASE_URL") ?? "";
const PUBLISHABLE_KEY = "sb_publishable_1nlkyQua7GDsDRTiCGlkjg_4f6gQpgp";

if (import.meta.main) {
  Deno.serve(createFailClosedHandler({
    projectUrl: PROJECT_URL,
    publishableKey: PUBLISHABLE_KEY,
  }));
}
