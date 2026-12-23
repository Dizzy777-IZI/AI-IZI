-- CI-only stand-in for Supabase pg_cron + pg_net extension interfaces.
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

create schema net;
create function net.http_post(
  url text,
  headers jsonb,
  body jsonb,
  timeout_milliseconds integer default 1000
) returns bigint
language sql
as $function$
  select 1::bigint;
$function$;
