-- CI-only Vault key round-trip and permission smoke test.
begin;

do $$
begin
  if has_function_privilege('anon', 'public.izi_set_helius_api_key(uuid,text)', 'EXECUTE') then
    raise exception 'anon can execute Helius key setter';
  end if;
  if has_function_privilege('authenticated', 'public.izi_set_helius_api_key(uuid,text)', 'EXECUTE') then
    raise exception 'authenticated can execute Helius key setter';
  end if;
  if not has_function_privilege('service_role', 'public.izi_set_helius_api_key(uuid,text)', 'EXECUTE') then
    raise exception 'service_role cannot execute Helius key setter';
  end if;
  if has_function_privilege('anon', 'public.izi_get_helius_api_key(uuid)', 'EXECUTE') then
    raise exception 'anon can execute Helius key getter';
  end if;
  if has_function_privilege('authenticated', 'public.izi_get_helius_api_key(uuid)', 'EXECUTE') then
    raise exception 'authenticated can execute Helius key getter';
  end if;
  if has_function_privilege('anon', 'public.izi_delete_helius_api_key(uuid)', 'EXECUTE') then
    raise exception 'anon can execute Helius key deleter';
  end if;
  if has_function_privilege('authenticated', 'public.izi_delete_helius_api_key(uuid)', 'EXECUTE') then
    raise exception 'authenticated can execute Helius key deleter';
  end if;
end
$$;

set local role service_role;
select public.izi_set_helius_api_key(
  '11111111-1111-4111-8111-111111111111',
  'ci-only-fake-helius-api-key'
);

do $$
declare v_key text;
begin
  v_key := public.izi_get_helius_api_key('11111111-1111-4111-8111-111111111111');
  if v_key <> 'ci-only-fake-helius-api-key' then
    raise exception 'Helius Vault round-trip did not return the CI fixture';
  end if;
end
$$;

select public.izi_delete_helius_api_key('11111111-1111-4111-8111-111111111111');
reset role;

do $$
begin
  if exists (
    select 1 from vault.secrets
    where name = 'izi_helius_api_key_11111111-1111-4111-8111-111111111111'
  ) then
    raise exception 'Helius Vault delete did not remove the CI fixture';
  end if;
end
$$;

rollback;do $$
declare
  v_signature text;
  v_config text[];
begin
  foreach v_signature in array array[
    'public.izi_set_helius_api_key(uuid,text)',
    'public.izi_get_helius_api_key(uuid)',
    'public.izi_delete_helius_api_key(uuid)',
    'public.izi_get_project_izi_owner_id()'
  ] loop
    if has_function_privilege('public', v_signature, 'EXECUTE')
       or has_function_privilege('anon', v_signature, 'EXECUTE')
       or has_function_privilege('authenticated', v_signature, 'EXECUTE') then
      raise exception 'untrusted role can execute Vault RPC %', v_signature;
    end if;
    if not has_function_privilege('service_role', v_signature, 'EXECUTE') then
      raise exception 'service_role cannot execute Vault RPC %', v_signature;
    end if;
    if not (select prosecdef from pg_proc where oid = to_regprocedure(v_signature)) then
      raise exception 'Vault RPC is not SECURITY DEFINER: %', v_signature;
    end if;
    select proconfig into v_config from pg_proc where oid = to_regprocedure(v_signature);
    if v_config is null or not exists (
      select 1 from unnest(v_config) setting
      where setting like 'search_path=pg_catalog,%pg_temp'
    ) then
      raise exception 'Vault RPC has no pinned safe search_path: %', v_signature;
    end if;
  end loop;

  if has_table_privilege('anon', 'vault.secrets', 'SELECT')
     or has_table_privilege('authenticated', 'vault.secrets', 'SELECT')
     or has_table_privilege('anon', 'vault.decrypted_secrets', 'SELECT')
     or has_table_privilege('authenticated', 'vault.decrypted_secrets', 'SELECT') then
    raise exception 'untrusted role can directly read Vault storage';
  end if;
end
$$;

set local role service_role;
select public.izi_set_helius_api_key(
  '11111111-1111-4111-8111-111111111111',
  'ci-only-fake-helius-api-key'
);

do $$
declare v_key text;
begin
  v_key := public.izi_get_helius_api_key('11111111-1111-4111-8111-111111111111');
  if v_key <> 'ci-only-fake-helius-api-key' then
    raise exception 'Helius Vault round-trip did not return the CI fixture';
  end if;
end
$$;

select public.izi_delete_helius_api_key('11111111-1111-4111-8111-111111111111');
reset role;

do $$
begin
  if exists (
    select 1 from vault.secrets
    where name = 'izi_helius_api_key_11111111-1111-4111-8111-111111111111'
  ) then
    raise exception 'Helius Vault delete did not remove the CI fixture';
  end if;
end
$$;

rollback;
