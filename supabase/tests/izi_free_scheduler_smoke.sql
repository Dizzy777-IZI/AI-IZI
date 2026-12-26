-- CI-only assertion that the scheduler migration is deliberately fail-closed.
-- Run after the expected IZI_SCHEDULER_NO_GO migration failure.
BEGIN;

DO $izi_scheduler_no_side_effects$
DECLARE
  v_secret_count integer := 0;
BEGIN
  IF to_regnamespace('cron') IS NOT NULL OR to_regnamespace('net') IS NOT NULL THEN
    RAISE EXCEPTION 'scheduler NO-GO created cron or net schema';
  END IF;
  IF to_regprocedure('public.izi_get_helius_ingest_cron_token()') IS NOT NULL THEN
    RAISE EXCEPTION 'scheduler NO-GO created a cron-token RPC';
  END IF;
  IF to_regclass('vault.secrets') IS NOT NULL THEN
    EXECUTE 'SELECT count(*) FROM vault.secrets WHERE name = $1'
      INTO v_secret_count USING 'izi_helius_ingest_cron_token';
  END IF;
  IF v_secret_count <> 0 THEN
    RAISE EXCEPTION 'scheduler NO-GO created a Vault bearer token';
  END IF;
END
$izi_scheduler_no_side_effects$;

ROLLBACK;
