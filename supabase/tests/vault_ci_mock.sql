-- CI-only mock of the Supabase Vault interface used by the PROJECT IZI migrations.
-- This file is never applied to the hosted production project.
create schema vault;
create table vault.secrets (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  description text,
  secret text not null
);
create view vault.decrypted_secrets as
  select id, name, description, secret as decrypted_secret
  from vault.secrets;

create function vault.create_secret(
  secret text,
  name text default null,
  description text default null,
  key_id uuid default null
) returns uuid
language plpgsql
security definer
set search_path = pg_catalog, vault
as $function$
declare v_id uuid := gen_random_uuid();
begin
  insert into vault.secrets(id, name, description, secret)
  values (v_id, name, description, secret);
  return v_id;
end
$function$;

create function vault.update_secret(
  secret_id uuid,
  new_secret text,
  new_name text default null,
  new_description text default null,
  new_key_id uuid default null
) returns uuid
language plpgsql
security definer
set search_path = pg_catalog, vault
as $function$
begin
  update vault.secrets
  set secret = new_secret,
      name = coalesce(new_name, name),
      description = coalesce(new_description, description)
  where id = secret_id;
  return secret_id;
end
$function$;
