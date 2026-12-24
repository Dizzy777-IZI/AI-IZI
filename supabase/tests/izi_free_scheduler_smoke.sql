-- CI-only scheduler migration behavior test against Supabase ACL/ownership mocks.
begin;

do $$
declare
  v_secret_count integer;
  v_job_count integer;
  v_schedule text;
  v_username text;
  v_job_id bigint;
  v_owner uuid;
begin
  select count(*) into v_secret_count
  from vault.secrets
  where name = 'izi_helius_ingest_cron_token';
  if v_secret_count <> 1 then
    raise exception 'expected exactly one Vault cron token, found %', v_secret_count;
  end if;

  select count(*), min(schedule), min(username), min(jobid)
    into v_job_count, v_schedule, v_username, v_job_id
  from cron.job
  where jobname = 'izi-free-ingest-30m' and active;
  if v_job_count <> 1 or v_schedule <> '*/30 * * * *' or v_username <> 'postgres' then
    raise exception 'expected one active 30-minute job owned by migration role postgres';
  end if;

  -- Supabase pg_cron grants are platform-managed: PUBLIC table/function grants
  -- remain, but PUBLIC has no schema USAGE. Only postgres has cron schema access.
  if has_schema_privilege('anon', 'cron', 'USAGE')
     or has_schema_privilege('authenticated', 'cron', 'USAGE')
     or not has_table_privilege('anon', 'cron.job', 'SELECT')
     or not has_table_privilege('anon', 'cron.job_run_details', 'SELECT')
     or not has_table_privilege('anon', 'cron.job_run_details', 'DELETE')
     or not has_function_privilege('anon', 'cron.schedule(text,text,text)', 'EXECUTE')
     or not has_function_privilege('anon', 'cron.unschedule(text)', 'EXECUTE')
     or has_function_privilege('anon', 'cron.alter_job(bigint,boolean)', 'EXECUTE') then
    raise exception 'CI pg_cron ACL model differs from Supabase-managed access contract';
  end if;

  -- Supabase pg_net grants are also managed by supabase_admin; postgres cannot
  -- revoke PUBLIC grants. The queue is outside Data API by default, but any
  -- database LOGIN role with net schema usage can inspect queued request headers.
  if not has_schema_privilege('anon', 'net', 'USAGE')
     or not has_table_privilege('anon', 'net.http_request_queue', 'SELECT')
     or not has_function_privilege('anon', 'net.http_post(text,jsonb,jsonb,jsonb,integer)', 'EXECUTE') then
    raise exception 'CI pg_net mock no longer models Supabase-managed PUBLIC grants';
  end if;

  if has_function_privilege('anon', 'public.izi_get_helius_ingest_cron_token()', 'EXECUTE')
     or has_function_privilege('authenticated', 'public.izi_get_helius_ingest_cron_token()', 'EXECUTE') then
    raise exception 'application roles can read the internal cron token RPC';
  end if;

  v_owner := public.izi_get_project_izi_owner_id();
  if v_owner <> '11111111-1111-4111-8111-111111111111'::uuid then
    raise exception 'scheduler owner resolver returned an unexpected owner';
  end if;

  if not exists (
    select 1 from cron.job
    where jobid = v_job_id
      and command like '%izi-free-ingest%'
      and command like '%x-izi-cron-token%'
      and command not like '%sb_secret_%'
  ) then
    raise exception 'cron job command is missing its safe internal call contract';
  end if;

  -- Safe stop path: disable, then unschedule as the job owner (postgres).
  perform cron.alter_job(v_job_id, false);
  if exists (select 1 from cron.job where jobid = v_job_id and active) then
    raise exception 'cron.alter_job failed to disable the PROJECT IZI schedule';
  end if;
  if not cron.unschedule('izi-free-ingest-30m') then
    raise exception 'cron.unschedule failed for the owning role';
  end if;
  if exists (select 1 from cron.job where jobid = v_job_id) then
    raise exception 'cron.unschedule did not remove the scheduled job';
  end if;
end
$$;

rollback;
