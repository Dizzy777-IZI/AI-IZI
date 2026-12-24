-- Optional owner-scoped Helius Free-plan API key; no GMGN key dependency.
begin;

-- Fail closed instead of replacing an existing RPC with unknown ownership/ACL.
do $izi_vault_preflight$
begin
  if exists (
    select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public' and p.proname in (
      'izi_set_helius_api_key','izi_get_helius_api_key',
      'izi_delete_helius_api_key','izi_get_project_izi_owner_id'
    )
  ) then
    raise exception 'PROJECT IZI Vault RPC name already exists; reconcile signature, owner and grants before applying';
  end if;
end
$izi_vault_preflight$;

create function public.izi_set_helius_api_key(p_owner_id uuid, p_api_key text)
returns void
language plpgsql
security definer
set search_path = pg_catalog, vault, pg_temp
as $function$
declare
  v_name text;
  v_secret_id uuid;
begin
  if p_owner_id is null or p_api_key is null or length(p_api_key) < 16 or length(p_api_key) > 256 then
    raise exception 'invalid Helius API key input';
  end if;
  v_name := 'izi_helius_api_key_' || p_owner_id::text;
  select id into v_secret_id from vault.secrets where name = v_name limit 1;
  if v_secret_id is null then
    perform vault.create_secret(p_api_key, v_name, 'PROJECT IZI owner-scoped Helius Free-plan API key');
  else
    perform vault.update_secret(
      secret_id := v_secret_id,
      new_secret := p_api_key,
      new_name := v_name,
      new_description := 'PROJECT IZI owner-scoped Helius Free-plan API key',
      new_key_id := null
    );
  end if;
end
$function$;

create function public.izi_get_helius_api_key(p_owner_id uuid)
returns text
language sql
security definer
set search_path = pg_catalog, vault, pg_temp
as $function$
  select decrypted_secret
  from vault.decrypted_secrets
  where name = 'izi_helius_api_key_' || p_owner_id::text
  limit 1;
$function$;

create function public.izi_delete_helius_api_key(p_owner_id uuid)
returns void
language sql
security definer
set search_path = pg_catalog, vault, pg_temp
as $function$
  delete from vault.secrets where name = 'izi_helius_api_key_' || p_owner_id::text;
$function$;

revoke all on function public.izi_set_helius_api_key(uuid,text) from public, anon, authenticated;
revoke all on function public.izi_get_helius_api_key(uuid) from public, anon, authenticated;
revoke all on function public.izi_delete_helius_api_key(uuid) from public, anon, authenticated;
grant execute on function public.izi_set_helius_api_key(uuid,text) to service_role;
grant execute on function public.izi_get_helius_api_key(uuid) to service_role;
grant execute on function public.izi_delete_helius_api_key(uuid) to service_role;


-- Owner lookup is required for authenticated manual ingestion before the
-- optional scheduler is activated. The scheduler migration repeats it safely.
create function public.izi_get_project_izi_owner_id()
returns uuid
language sql
security definer
set search_path = pg_catalog, auth, pg_temp
as $function$
  select case when count(*) = 1 then (array_agg(id))[1] else null end
  from auth.users
  where raw_app_meta_data ->> 'project_role' = 'izi_owner_console'
    and raw_user_meta_data ->> 'workspace' = 'PROJECT-IZI';
$function$;

revoke all on function public.izi_get_project_izi_owner_id() from public, anon, authenticated;
grant execute on function public.izi_get_project_izi_owner_id() to service_role;

commit;
