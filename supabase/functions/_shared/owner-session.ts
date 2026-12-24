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
