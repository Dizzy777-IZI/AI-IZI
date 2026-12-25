-- PROJECT IZI scheduler migration is intentionally disabled.
-- This guard is a source-level safety barrier, not a deployable scheduler.
-- The owner has not designated a nonproduction target or authorized scheduler
-- activation. Singapore production remains read-only and the EU project is
-- only a candidate; no DB-bound environment identity has been approved.
--
-- Do not replace this guard with placeholders or a default project URL/key.
-- A future scheduler implementation requires a separately reviewed per-project
-- identity binding, real pg_cron/pg_net ACL evidence, queue-header risk decision,
-- retention policy, tests, and explicit owner approval.

DO $izi_scheduler_no_go$
BEGIN
  RAISE EXCEPTION USING
    ERRCODE = '55000',
    MESSAGE = 'IZI_SCHEDULER_NO_GO',
    DETAIL = 'No scheduler target has been designated or approved. No extension, Vault secret, cron job, or network request may be created.',
    HINT = 'Keep this migration unapplied. A future scheduler change requires a separate owner-approved target and deployment scope.';
END
$izi_scheduler_no_go$;
