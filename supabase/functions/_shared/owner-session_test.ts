import { assertEquals } from "jsr:@std/assert@1";
import { isProjectIziOwnerUser } from "./owner-session.ts";

Deno.test("trusted app_metadata role authorizes the unique PROJECT IZI owner", () => {
  assertEquals(isProjectIziOwnerUser({
    id: "11111111-1111-4111-8111-111111111111",
    app_metadata: { project_role: "izi_owner_console" },
    user_metadata: {},
  }), true);
});

Deno.test("user-editable metadata cannot grant PROJECT IZI owner privileges", () => {
  assertEquals(isProjectIziOwnerUser({
    id: "22222222-2222-4222-8222-222222222222",
    app_metadata: {},
    user_metadata: { project_role: "izi_owner_console", workspace: "PROJECT-IZI" },
  }), false);
});

Deno.test("workspace in user_metadata is not an authorization input", () => {
  assertEquals(isProjectIziOwnerUser({
    id: "33333333-3333-4333-8333-333333333333",
    app_metadata: { project_role: "izi_owner_console" },
    user_metadata: { workspace: "OTHER-WORKSPACE" },
  }), true);
});

Deno.test("missing, malformed, and anonymous user objects are rejected", () => {
  for (const value of [null, undefined, {}, { id: "owner", app_metadata: null }, { app_metadata: { project_role: "izi_owner_console" } }]) {
    assertEquals(isProjectIziOwnerUser(value), false);
  }
});
