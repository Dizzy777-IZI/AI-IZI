-- Supabase-hosted 30-minute schedule for PROJECT IZI's free market/wallet worker.
-- The random token is generated only when this migration is applied and stored in Vault.
begin;

-- Existing extension installs must match Supabase's documented layout.
-- pg_net's extension catalog namespace is extensions, while its API/queue
-- objects live in the dedicated net schema. A mock schema alone is not proof.
do $izi_extension_preflight$
begin
  if exists (select 1 from pg_extension where extname = 'pg_net'
             and extnamespace is distinct from to_regnamespace('extensions')) then
    raise exception 'pg_net is installed in an unexpected extension namespace';
  end if;
  if exists (select 1 from pg_extension where extname = 'pg_cron'
             and extnamespace is distinct from to_regnamespace('pg_catalog')) then
    raise exception 'pg_cron is installed in an unexpected extension namespace';
  end if;
end
$izi_extension_preflight$;

create schema if not exists extensions;
create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

do $izi_scheduler_preflight$
begin
  if exists (
    select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public' and p.proname = 'izi_get_helius_ingest_cron_token'
  ) then
    raise exception 'PROJECT IZI cron token RPC already exists; reconcile its owner and grants before applying';
  end if;
  if exists (select 1 from cron.job where jobname = 'izi-free-ingest-30m') then
    raise exception 'IZI scheduler job already exists; inspect owner, command and schedule before applying';
  end if;
end
$izi_scheduler_preflight$;

create function public.izi_get_helius_ingest_cron_token()
returns text
language sql
security definer
set search_path = pg_catalog, vault, pg_temp
as $function$
  select decrypted_secret
  from vault.decrypted_secrets
  where name = 'izi_helius_ingest_cron_token'
  limit 1;
$function$;

revoke all on function public.izi_get_helius_ingest_cron_token() from public, anon, authenticated;
grant execute on function public.izi_get_helius_ingest_cron_token() to service_role;

do $$
begin
  if not exists (
    select 1 from vault.secrets where name = 'izi_helius_ingest_cron_token'
  ) then
    perform vault.create_secret(
      encode(extensions.gen_random_bytes(32), 'hex'),
      'izi_helius_ingest_cron_token',
      'Private internal bearer token for PROJECT IZI free ingestion scheduler'
    );
  end if;
end
$$;

-- Supabase-managed pg_net objects are owned by supabase_admin. Supabase
-- documents that REVOKE as postgres is ineffective and PUBLIC grants are
-- platform-managed; do not claim this migration secures the queue. Treat every
-- database LOGIN role as able to inspect queued headers. Keep net outside the
-- Data API exposed schemas and do not grant direct DB LOGIN to untrusted users.
do $$
begin
  if to_regnamespace('net') is null
     or to_regprocedure('net.http_post(text,jsonb,jsonb,jsonb,integer)') is null
     or to_regclass('net.http_request_queue') is null
     or to_regclass('net._http_response') is null
     or to_regclass('cron.job') is null
     or to_regclass('cron.job_run_details') is null
     or to_regprocedure('cron.schedule(text,text,text)') is null then
    raise exception 'pg_net/pg_cron runtime objects missing or incompatible; stop scheduler activation';
  end if;
end
$$;

do $$
begin
  if not exists (select 1 from cron.job where jobname = 'izi-free-ingest-30m') then
    perform cron.schedule(
      'izi-free-ingest-30m',
      '*/30 * * * *',
      $job$
        select net.http_post(
          url := 'https://uwbcujjekbxtieockjyd.supabase.co/functions/v1/izi-free-ingest',
          headers := jsonb_build_object(
            'Content-Type', 'application/json',
            'apikey', 'sb_publishable_1nlkyQua7GDsDRTiCGlkjg_4f6gQpgP',
            'x-izi-cron-token',
            (select decrypted_secret
             from vault.decrypted_secrets
             where name = 'izi_helius_ingest_cron_token')
          ),
          body := jsonb_build_object('requested_at', now()),
          timeout_milliseconds := 120000
        ) as request_id;
      $job$
    );
  end if;
end
$$;

commit;
