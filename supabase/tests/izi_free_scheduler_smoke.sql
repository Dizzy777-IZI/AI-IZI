-- CI-only scheduler migration behavior test against cron/net mocks.
begin;

do $$
declare
  v_secret_count integer;
  v_job_count integer;
  v_schedule text;
  v_owner uuid;
begin
  select count(*) into v_secret_count
  from vault.secrets
  where name = 'izi_helius_ingest_cron_token';
  if v_secret_count <> 1 then
    raise exception 'expected exactly one Vault cron token, found %', v_secret_count;
  end if;

  select count(*), min(schedule) into v_job_count, v_schedule
  from cron.job
  where jobname = 'izi-free-ingest-30m';
  if v_job_count <> 1 or v_schedule <> '*/30 * * * *' then
    raise exception 'expected one 30-minute free-ingest job; count %, schedule %', v_job_count, v_schedule;
  end if;

  -- Supabase-managed pg_net ACLs are granted by supabase_admin to PUBLIC;
  -- postgres cannot revoke grants it did not issue. This is a known platform
  -- constraint, not a claim that anon/authenticated have DB LOGIN.
  if not has_schema_privilege('anon', 'net', 'USAGE') or
     not has_table_privilege('anon', 'net.http_request_queue', 'SELECT') or
     not has_function_privilege('anon', 'net.http_post(text,jsonb,jsonb,jsonb,integer)', 'EXECUTE') then
    raise exception 'CI mock no longer models Supabase-managed pg_net PUBLIC grants';
  end if;

  if has_schema_privilege('anon', 'cron', 'USAGE') or
     has_schema_privilege('authenticated', 'cron', 'USAGE') then
    raise exception 'application roles unexpectedly have cron schema access';
  end if;

  if has_function_privilege('anon', 'public.izi_get_helius_ingest_cron_token()', 'EXECUTE') or
     has_function_privilege('authenticated', 'public.izi_get_helius_ingest_cron_token()', 'EXECUTE') then
    raise exception 'application roles can read the internal cron token RPC';
  end if;

  v_owner := public.izi_get_project_izi_owner_id();
  if v_owner <> '11111111-1111-4111-8111-111111111111'::uuid then
    raise exception 'scheduler owner resolver returned an unexpected owner';
  end if;

  if not exists (
    select 1
    from cron.job
    where jobname = 'izi-free-ingest-30m'
      and command like '%izi-free-ingest%'
      and command like '%x-izi-cron-token%'
      and command not like '%sb_secret_%'
  ) then
    raise exception 'cron job command is missing its safe internal call contract';
  end if;
end
$$;

rollback;
