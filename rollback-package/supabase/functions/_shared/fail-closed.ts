export interface FailClosedOptions {
  projectUrl: string;
  publishableKey: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  maxAuthResponseBytes?: number;
}

type AuthUser = {
  id?: unknown;
  app_metadata?: unknown;
};

function isProjectOwner(user: AuthUser): boolean {
  if (typeof user.id !== "string" || user.id.length === 0) return false;
  if (!user.app_metadata || typeof user.app_metadata !== "object" || Array.isArray(user.app_metadata)) return false;
  return (user.app_metadata as Record<string, unknown>).project_role === "izi_owner_console";
}

async function readBoundedText(response: Response, maxBytes: number): Promise<string> {
  if (!response.body) return "";
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let total = 0;
  let output = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > maxBytes) {
        await reader.cancel("response too large").catch(() => undefined);
        throw new Error("AUTH_RESPONSE_TOO_LARGE");
      }
      output += decoder.decode(value, { stream: true });
    }
    return output + decoder.decode();
  } finally {
    reader.releaseLock();
  }
}

function jsonResponse(
  status: number,
  code: string,
  origin: string,
  projectOrigin: string,
): Response {
  return new Response(JSON.stringify({ ok: false, code }), {
    status,
    headers: {
      "Access-Control-Allow-Origin": origin === "null" || origin === projectOrigin ? origin : "null",
      "Access-Control-Allow-Headers": "authorization, apikey, content-type",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Cache-Control": "no-store",
      "Content-Type": "application/json; charset=utf-8",
      "X-Content-Type-Options": "nosniff",
      "Vary": "Origin",
    },
  });
}

/**
 * Rollback entry point: verifies a Supabase Auth session and trusted app_metadata,
 * then refuses every operation. It has no database/Vault/service-role dependency.
 */
export function createFailClosedHandler(options: FailClosedOptions): (request: Request) => Promise<Response> {
  const projectUrl = options.projectUrl.replace(/\/+$/, "");
  const projectOrigin = projectUrl;
  const publishableKey = options.publishableKey;
  const fetchImpl = options.fetchImpl ?? fetch;
  const timeoutMs = options.timeoutMs ?? 5_000;
  const maxAuthResponseBytes = options.maxAuthResponseBytes ?? 32_768;

  return async (request: Request): Promise<Response> => {
    const requestOrigin = request.headers.get("origin") ?? "null";
    if (requestOrigin !== "null" && requestOrigin !== projectOrigin) {
      return jsonResponse(403, "ORIGIN_NOT_ALLOWED", requestOrigin, projectOrigin);
    }
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          "Access-Control-Allow-Origin": requestOrigin,
          "Access-Control-Allow-Headers": "authorization, apikey, content-type",
          "Access-Control-Allow-Methods": "POST, OPTIONS",
          "Cache-Control": "no-store",
          "Vary": "Origin",
        },
      });
    }
    if (request.method !== "POST") {
      return jsonResponse(405, "POST_REQUIRED", requestOrigin, projectOrigin);
    }
    if (!projectUrl || !publishableKey) {
      return jsonResponse(503, "ROLLBACK_CONFIG_UNAVAILABLE", requestOrigin, projectOrigin);
    }

    const authorization = request.headers.get("authorization") ?? "";
    const match = authorization.match(/^Bearer\s+([A-Za-z0-9._-]{1,8192})$/i);
    if (!match) return jsonResponse(401, "OWNER_SESSION_REQUIRED", requestOrigin, projectOrigin);

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      let response: Response;
      try {
        response = await fetchImpl(projectUrl + "/auth/v1/user", {
          method: "GET",
          headers: {
            apikey: publishableKey,
            Authorization: "Bearer " + match[1],
          },
          signal: controller.signal,
        });
      } catch {
        return jsonResponse(
          503,
          controller.signal.aborted ? "AUTH_VERIFICATION_TIMEOUT" : "AUTH_VERIFICATION_UNAVAILABLE",
          requestOrigin,
          projectOrigin,
        );
      }

      if (!response.ok) {
        await response.body?.cancel().catch(() => undefined);
        return jsonResponse(401, "OWNER_SESSION_INVALID", requestOrigin, projectOrigin);
      }

      let user: AuthUser;
      try {
        const raw = await readBoundedText(response, maxAuthResponseBytes);
        const parsed: unknown = JSON.parse(raw);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          return jsonResponse(401, "OWNER_SESSION_INVALID", requestOrigin, projectOrigin);
        }
        user = parsed as AuthUser;
      } catch {
        return jsonResponse(
          controller.signal.aborted ? 503 : 401,
          controller.signal.aborted ? "AUTH_VERIFICATION_TIMEOUT" : "OWNER_SESSION_INVALID",
          requestOrigin,
          projectOrigin,
        );
      }

      if (!isProjectOwner(user)) {
        return jsonResponse(403, "PROJECT_IZI_OWNER_REQUIRED", requestOrigin, projectOrigin);
      }

      // Deliberately fail closed after identity verification. No body is read and
      // no database, Vault, scheduler, provider, or trading code is reachable.
      return jsonResponse(503, "FUNCTION_DISABLED", requestOrigin, projectOrigin);
    } finally {
      // The timeout stays active until the bounded Auth response has been fully read.
      clearTimeout(timer);
    }
  };
}
