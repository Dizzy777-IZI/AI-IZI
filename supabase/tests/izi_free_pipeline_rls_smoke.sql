-- RLS isolation and least-privilege test for IZI free ingestion.
begin;

insert into public.izi_ingestion_runs(owner_id, run_id, status, result_json)
values
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','succeeded','{"fixture":true}'::jsonb),
 ('22222222-2222-4222-8222-222222222222','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','succeeded','{"fixture":true}'::jsonb);

insert into public.izi_onchain_snapshots(
 owner_id,run_id,event_key,chain,provider,dataset,record_index,observed_at_epoch_s,record_json
)
values
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('a',64),'solana','dexscreener','market_candidates',0,1798000000,'{"record":{"token_address":"mint-a"}}'::jsonb),
 ('22222222-2222-4222-8222-222222222222','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',repeat('b',64),'solana','helius','wallet_activity',0,1798000000,'{"record":{"wallet":"wallet-b"}}'::jsonb),
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('c',64),'solana','dexpaprika','market_validation',0,1798000000,'{"record":{"provider":"dexpaprika"}}'::jsonb),
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('d',64),'solana','geckoterminal','market_validation',2,1798000000,'{"record":{"provider":"geckoterminal"}}'::jsonb),
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('e',64),'solana','geckoterminal','market_candidates',100,1798000000,'{"record":{"provider":"geckoterminal","source":"new_pools"}}'::jsonb);

set local role authenticated;
select set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',true);

do $$
declare
  v_runs integer;
  v_snapshots integer;
begin
  select count(*) into v_runs from public.izi_ingestion_runs;
  select count(*) into v_snapshots from public.izi_onchain_snapshots;
  if v_runs <> 1 or v_snapshots <> 4 then
    raise exception 'IZI on-chain RLS isolation failed: runs %, snapshots %', v_runs, v_snapshots;
  end if;
  if (select count(*) from public.izi_onchain_snapshots where dataset = 'market_validation') <> 2 then
    raise exception 'DexPaprika + GeckoTerminal validation rows did not coexist in one run';
  end if;
  if (select count(*) from public.izi_onchain_snapshots where dataset = 'market_candidates') <> 2 then
    raise exception 'DexScreener market and GeckoTerminal discovery rows did not coexist';
  end if;
  if (select count(distinct record_index) from public.izi_onchain_snapshots where dataset = 'market_candidates') <> 2 then
    raise exception 'DexScreener and GeckoTerminal discovery record indexes collided';
  end if;
  if (select count(*) from public.izi_onchain_snapshots where dataset = 'market_candidates' and provider = 'geckoterminal' and record_index >= 100) <> 1 then
    raise exception 'GeckoTerminal new-pool discovery evidence did not coexist separately from DexScreener market rows';
  end if;
  if (select count(distinct record_index) from public.izi_onchain_snapshots where dataset = 'market_validation') <> 2 then
    raise exception 'Independent provider record indexes collided';
  end if;
  if has_table_privilege('authenticated','public.izi_ingestion_runs','INSERT') then
    raise exception 'authenticated role unexpectedly has INSERT on izi_ingestion_runs';
  end if;
  if has_table_privilege('authenticated','public.izi_onchain_snapshots','INSERT') then
    raise exception 'authenticated role unexpectedly has INSERT on izi_onchain_snapshots';
  end if;
  if has_table_privilege('anon','public.izi_onchain_snapshots','SELECT') then
    raise exception 'anon role unexpectedly has SELECT on izi_onchain_snapshots';
  end if;
  if not has_table_privilege('service_role','public.izi_onchain_snapshots','DELETE') then
    raise exception 'service_role lacks DELETE required for owner-scoped retention';
  end if;
end
$$;

rollback;
