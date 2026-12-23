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

rollback;
