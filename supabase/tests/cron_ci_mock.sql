-- CI-only stand-in for Supabase pg_cron + pg_net extension interfaces.
-- Models Supabase pg_net: ext registration namespace=extensions; runtime
-- objects are in net and owned/granted by supabase_admin (not postgres).
-- The hosted project installs the actual extensions; this mock is never deployed.
create schema if not exists extensions;
create extension if not exists pgcrypto with schema extensions;

create schema cron;
create table cron.job (
  jobid bigserial primary key,
  jobname text unique,
  schedule text not null,
  command text not null
);
create table cron.job_run_details (
  runid bigserial primary key,
  jobid bigint,
  status text
);

create function cron.schedule(job_name text, schedule text, command text)
returns bigint
language plpgsql
as $function$
declare v_job_id bigint;
begin
  insert into cron.job(jobname, schedule, command)
  values (job_name, schedule, command)
  returning jobid into v_job_id;
  return v_job_id;
end
$function$;

create role supabase_admin noinherit;
set role supabase_admin;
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
