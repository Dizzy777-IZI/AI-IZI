import { fetchBoundedText, type BoundedTextFetcher } from "./bounded-response.ts";

type JsonObject = Record<string, unknown>;

/**
 * Resolve a bearer session with this project's Auth API. A decoded JWT payload
 * is not identity proof; /auth/v1/user verifies signature, expiry and issuer.
 */
export async function resolveSupabaseUserFromBearer(
  authorization: string | null,
  projectUrl: string,
  publishableKey: string,
  fetcher: BoundedTextFetcher = fetch,
): Promise<JsonObject | null> {
  const match = authorization?.match(/^Bearer\\s+([A-Za-z0-9._-]+)$/i);
  if (!match || !projectUrl || !publishableKey) return null;

  try {
    const { response, text } = await fetchBoundedText(
      projectUrl.replace(/\\/+$/, "") + "/auth/v1/user",
      {
        method: "GET",
        headers: {
          apikey: publishableKey,
          Authorization: "Bearer " + match[1],
        },
      },
      32_768,
      "OWNER_SESSION_RESPONSE_TOO_LARGE",
      8_000,
      fetcher,
    );
    if (!response.ok) return null;
    const parsed: unknown = JSON.parse(text);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
    return parsed as JsonObject;
  } catch {
    return null;
  }
}

/**
 * PROJECT IZI authorization must use server-managed app_metadata only.
 * user_metadata is user-editable and must never grant owner privileges.
 */
export function isProjectIziOwnerUser(value: unknown): value is {
  id: string;
  app_metadata: Record<string, unknown>;
} {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const user = value as Record<string, unknown>;
  if (typeof user.id !== "string" || user.id.length === 0) return false;
  const app = user.app_metadata;
  if (!app || typeof app !== "object" || Array.isArray(app)) return false;
  return (app as Record<string, unknown>).project_role === "izi_owner_console";
}
