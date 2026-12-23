export async function assertHeliusHttpOk(response: Response): Promise<void> {
  if (response.ok) return;
  // Do not read provider error bodies: they may be HTML, oversized, or contain
  // request diagnostics. Status alone is enough to stop on 401/403/429.
  try {
    await response.body?.cancel();
  } catch {
    // Cancellation is best-effort; the status classification remains safe.
  }
  throw new Error("HELIUS_HTTP_" + response.status + "_RPC_unknown");
}
