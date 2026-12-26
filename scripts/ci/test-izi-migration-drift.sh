#!/usr/bin/env bash
set -euo pipefail

# ROLLBACK assertions below verify the migrations leave no partial DDL after preflight failure.

: "${PGHOST:=127.0.0.1}"
: "${PGPORT:=5432}"
: "${PGUSER:=postgres}"
: "${PGPASSWORD:=postgres}"

psql_base=(psql -X -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -v ON_ERROR_STOP=1)
createdb_cmd=(createdb -h "$PGHOST" -p "$PGPORT" -U "$PGUSER")

suffix="${GITHUB_RUN_ID:-local}_${GITHUB_RUN_ATTEMPT:-1}"
vault_db="izi_vault_drift_${suffix//[^a-zA-Z0-9_]/_}"
pipeline_db="izi_pipeline_drift_${suffix//[^a-zA-Z0-9_]/_}"
pipeline_index_db="izi_pipeline_index_drift_${suffix//[^a-zA-Z0-9_]/_}"
cleanup() {
  dropdb -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" --if-exists "$vault_db" >/dev/null 2>&1 || true
  dropdb -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" --if-exists "$pipeline_db" >/dev/null 2>&1 || true
  dropdb -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" --if-exists "$pipeline_index_db" >/dev/null 2>&1 || true
}
trap cleanup EXIT

"${createdb_cmd[@]}" "$vault_db"
"${psql_base[@]}" -d "$vault_db" <<'SQL'
create function public.izi_set_helius_api_key(uuid, text)
returns void
language plpgsql
as $function$
begin
  return;
end
$function$;
SQL

vault_log="$(mktemp)"
if "${psql_base[@]}" -d "$vault_db" -f supabase/migrations/20261223000050_helius_free_vault.sql >"$vault_log" 2>&1; then
  cat "$vault_log"
  echo "ERROR: Vault migration unexpectedly accepted a conflicting RPC."
  exit 1
fi
if ! grep -q "Vault RPC name already exists" "$vault_log"; then
  cat "$vault_log"
  echo "ERROR: Vault migration failed for an unexpected reason."
  exit 1
fi
rm -f "$vault_log"

vault_state=$("${psql_base[@]}" -d "$vault_db" -Atc "select
  (to_regprocedure('public.izi_set_helius_api_key(uuid,text)') is not null)::int || ',' ||
  (to_regprocedure('public.izi_get_helius_api_key(uuid)') is not null)::int || ',' ||
  (to_regprocedure('public.izi_delete_helius_api_key(uuid)') is not null)::int || ',' ||
  (to_regprocedure('public.izi_get_project_izi_owner_id()') is not null)::int")
if [[ "$vault_state" != "1,0,0,0" ]]; then
  echo "ERROR: Vault migration left unexpected partial objects: $vault_state"
  exit 1
fi
echo "PASS: Vault name-collision preflight rolled back all migration-created objects."

"${createdb_cmd[@]}" "$pipeline_db"
"${psql_base[@]}" -d "$pipeline_db" <<'SQL'
create table public.izi_ingestion_runs (sentinel text not null);
create table public.izi_drift_index_sentinel (id integer primary key);
create index idx_izi_snapshots_owner_run on public.izi_drift_index_sentinel(id);
SQL

pipeline_log="$(mktemp)"
if "${psql_base[@]}" -d "$pipeline_db" -f supabase/migrations/20261223000300_izi_free_pipeline.sql >"$pipeline_log" 2>&1; then
  cat "$pipeline_log"
  echo "ERROR: Pipeline migration unexpectedly accepted conflicting objects."
  exit 1
fi
if ! grep -q "pipeline object name already exists" "$pipeline_log"; then
  cat "$pipeline_log"
  echo "ERROR: Pipeline migration failed for an unexpected reason."
  exit 1
fi
rm -f "$pipeline_log"

pipeline_state=$("${psql_base[@]}" -d "$pipeline_db" -Atc "select
  (to_regclass('public.izi_ingestion_runs') is not null)::int || ',' ||
  (to_regclass('public.izi_onchain_snapshots') is not null)::int || ',' ||
  (to_regclass('public.idx_izi_snapshots_owner_run') is not null)::int || ',' ||
  (select count(*) from information_schema.columns where table_schema='public' and table_name='izi_ingestion_runs' and column_name='sentinel')")
if [[ "$pipeline_state" != "1,0,1,1" ]]; then
  echo "ERROR: Pipeline migration left unexpected partial objects or changed sentinel: $pipeline_state"
  exit 1
fi
echo "PASS: Pipeline table/index collision preflight rolled back all migration-created objects."
echo "EXPECTED_DRIFT_FAILURE: both Gate 1 migrations aborted atomically on disposable catalog collisions."

# Also exercise the named-index collision guard independently of the table collision.
"${createdb_cmd[@]}" "$pipeline_index_db"
"${psql_base[@]}" -d "$pipeline_index_db" <<'SQL'
create table public.izi_index_drift_sentinel (id integer primary key);
create index idx_izi_snapshots_owner_run on public.izi_index_drift_sentinel(id);
SQL

index_log="$(mktemp)"
if "${psql_base[@]}" -d "$pipeline_index_db" -f supabase/migrations/20261223000300_izi_free_pipeline.sql >"$index_log" 2>&1; then
  cat "$index_log"
  echo "ERROR: Pipeline migration unexpectedly accepted a conflicting index."
  exit 1
fi
if ! grep -q "pipeline object name already exists" "$index_log"; then
  cat "$index_log"
  echo "ERROR: Pipeline index-drift migration failed for an unexpected reason."
  exit 1
fi
rm -f "$index_log"

index_state=$("${psql_base[@]}" -d "$pipeline_index_db" -Atc "select
  (to_regclass('public.izi_ingestion_runs') is null)::int || ',' ||
  (to_regclass('public.izi_onchain_snapshots') is null)::int || ',' ||
  (to_regclass('public.idx_izi_snapshots_owner_run') is not null)::int")
if [[ "$index_state" != "1,1,1" ]]; then
  echo "ERROR: Pipeline index-collision preflight left partial objects or removed sentinel: $index_state"
  exit 1
fi
echo "PASS: Pipeline index-name collision preflight left the catalog unchanged."
