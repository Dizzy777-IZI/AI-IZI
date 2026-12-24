-- CI-only interface mock; never deployed.
-- Models Supabase-managed pg_cron/pg_net ownership, schema split and default grants.
-- It is not a substitute for testing the actual extension binaries/catalog.
create schema if not exists extensions;
create extension if not exists pgcrypto with schema extensions;

create role supabase_admin noinherit;
grant create on database postgres to supabase_admin;
set role supabase_admin;

create schema cron authorization supabase_admin;
create table cron.job (
  jobid bigserial primary key,
  jobname text unique,
  schedule text not null,
  command text not null,
  username text not null,
  active boolean not null default true
);
create table cron.job_run_details (
  runid bigserial primary key,
  jobid bigint,
  status text
);
grant usage on schema cron to postgres;
grant select on cron.job to public;
grant select, delete on cron.job_run_details to public;

create function cron.schedule(job_name text, schedule text, command text)
returns bigint
language plpgsql
security definer
set search_path = pg_catalog, cron, pg_temp
as $function$
declare v_job_id bigint;
begin
  insert into cron.job(jobname, schedule, command, username, active)
  values (job_name, schedule, command, session_user, true)
  returning jobid into v_job_id;
  return v_job_id;
end
$function$;
grant execute on function cron.schedule(text,text,text) to public;

create function cron.unschedule(job_name text)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, cron, pg_temp
as $function$
declare v_count integer;
begin
  delete from cron.job where jobname = job_name and username = session_user;
  get diagnostics v_count = row_count;
  return v_count = 1;
end
$function$;
grant execute on function cron.unschedule(text) to public;

create function cron.alter_job(p_job_id bigint, p_active boolean)
returns void
language plpgsql
security definer
set search_path = pg_catalog, cron, pg_temp
as $function$
begin
  update cron.job set active = p_active
  where jobid = p_job_id and username = session_user;
  if not found then raise exception 'job not owned by session role'; end if;
end
$function$;
revoke all on function cron.alter_job(bigint,boolean) from public;
grant execute on function cron.alter_job(bigint,boolean) to postgres;

create schema net authorization supabase_admin;
create table net.http_request_queue (id bigint generated always as identity, headers jsonb);
create table net._http_response (id bigint generated always as identity, status_code integer);
grant usage on schema net to public;
grant all on all tables in schema net to public;
create function net.http_post(
  url text,
  body jsonb default '{}'::jsonb,
  params jsonb default '{}'::jsonb,
  headers jsonb default '{"Content-Type":"application/json"}'::jsonb,
  timeout_milliseconds integer default 2000
) returns bigint
language sql
security definer
as $function$
  select 1::bigint;
$function$;
grant execute on function net.http_post(text,jsonb,jsonb,jsonb,integer) to public;

reset role;
