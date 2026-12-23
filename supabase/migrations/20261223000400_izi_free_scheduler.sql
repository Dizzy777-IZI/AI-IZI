-- Supabase-hosted 30-minute schedule for PROJECT IZI's free market/wallet worker.
-- The random token is generated only when this migration is applied and stored in Vault.
begin;

create schema if not exists extensions;
create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

create or replace function public.izi_get_helius_ingest_cron_token()
returns text
language sql
security definer
set search_path = pg_catalog, vault
as $function$
  select decrypted_secret
  from vault.decrypted_secrets
  where name = 'izi_helius_ingest_cron_token'
  limit 1;
$function$;

create or replace function public.izi_get_project_izi_owner_id()
returns uuid
language sql
security definer
set search_path = pg_catalog, auth
as $function$
  select case when count(*) = 1 then (array_agg(id))[1] else null end
  from auth.users
  where raw_app_meta_data ->> 'project_role' = 'izi_owner_console'
    and raw_user_meta_data ->> 'workspace' = 'PROJECT-IZI';
$function$;

revoke all on function public.izi_get_helius_ingest_cron_token() from public, anon, authenticated;
revoke all on function public.izi_get_project_izi_owner_id() from public, anon, authenticated;
grant execute on function public.izi_get_helius_ingest_cron_token() to service_role;
grant execute on function public.izi_get_project_izi_owner_id() to service_role;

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

-- Do not grant application roles access to queue tables or scheduler functions.
revoke all on schema cron, net from public, anon, authenticated;
revoke all on all tables in schema cron, net from public, anon, authenticated;
revoke all on all sequences in schema cron, net from public, anon, authenticated;
revoke execute on all functions in schema cron, net from public, anon, authenticated;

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
