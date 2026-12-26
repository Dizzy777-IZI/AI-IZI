-- Non-production snapshot persistence/read contract and owner isolation.
-- Runs after the IZI pipeline migration against the disposable CI PostgreSQL 17 service.
begin;

set local role service_role;
insert into public.izi_ingestion_runs(owner_id, run_id, status, result_json)
values
 (
  '11111111-1111-4111-8111-111111111111',
  'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  'succeeded',
  '{"market_screening_summary":{"formula_version":"izi_market_v2","total_candidates":3,"eligible_watch_candidates":1,"incomplete_candidates":1,"unranked_candidates":1}}'::jsonb
 ),
 (
  '22222222-2222-4222-8222-222222222222',
  'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
  'succeeded',
  '{"fixture":true}'::jsonb
 );

insert into public.izi_onchain_snapshots(
 owner_id,run_id,event_key,chain,provider,dataset,record_index,observed_at_epoch_s,record_json
)
values
 (
  '11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('a',64),'solana','dexscreener','market_candidates',0,1798000000,
  '{"source":"dexscreener","dataset":"market_candidates","record":{"token_address":"mint-watch","token_symbol":"WATCH","screening":{"status":"WATCH","score":82,"score_eligible":true,"evidence_complete":true,"formula_version":"izi_market_v2"}}}'::jsonb
 ),
 (
  '11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('b',64),'solana','dexscreener','market_candidates',1,1798000000,
  '{"source":"dexscreener","dataset":"market_candidates","record":{"token_address":"mint-incomplete","screening":{"status":"INCOMPLETE","score":null,"score_eligible":false,"evidence_complete":false,"formula_version":"izi_market_v2"}}}'::jsonb
 ),
 (
  '11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('c',64),'solana','dexscreener','market_candidates',2,1798000000,
  '{"source":"dexscreener","dataset":"market_candidates","record":{"token_address":"mint-unranked","screening":{"status":"WATCH","score":99,"score_eligible":false,"evidence_complete":false,"formula_version":"izi_market_v2"}}}'::jsonb
 ),
 ('22222222-2222-4222-8222-222222222222','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',repeat('d',64),'solana','helius','wallet_activity',0,1798000000,
  '{"record":{"wallet":"wallet-b","analysis_completeness_scope":"bounded_sample_only_not_lifetime_history"}}'::jsonb),
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('e',64),'solana','dexpaprika','market_validation',0,1798000000,'{"record":{"provider":"dexpaprika"}}'::jsonb),
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('f',64),'solana','geckoterminal','market_validation',2,1798000000,'{"record":{"provider":"geckoterminal"}}'::jsonb),
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('1',64),'solana','geckoterminal','market_candidates',100,1798000000,'{"record":{"provider":"geckoterminal","source":"new_pools"}}'::jsonb),
 ('11111111-1111-4111-8111-111111111111','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',repeat('2',64),'solana','helius','wallet_activity',0,1798000000,
  '{"record":{"wallet":"wallet-a","candidate_tags":["repeat_positive_balance_inflow_candidate"],"analysis_completeness_scope":"bounded_sample_only_not_lifetime_history","historical_window_has_more":true,"recent_window_has_more":false}}'::jsonb);
reset role;

set local role authenticated;
select set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',true);

do $$
declare
  v_runs integer;
  v_snapshots integer;
  v_summary jsonb;
  v_watch jsonb;
  v_incomplete jsonb;
  v_unranked jsonb;
  v_wallet jsonb;
begin
  select count(*) into v_runs from public.izi_ingestion_runs;
  select count(*) into v_snapshots from public.izi_onchain_snapshots;
  if v_runs <> 1 or v_snapshots <> 7 then
    raise exception 'IZI owner snapshot read failed: runs %, snapshots %', v_runs, v_snapshots;
  end if;

  select result_json -> 'market_screening_summary'
    into v_summary
    from public.izi_ingestion_runs
   where run_id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  if v_summary ->> 'formula_version' <> 'izi_market_v2'
     or (v_summary ->> 'total_candidates')::integer <> 3
     or (v_summary ->> 'eligible_watch_candidates')::integer <> 1
     or (v_summary ->> 'incomplete_candidates')::integer <> 1
     or (v_summary ->> 'unranked_candidates')::integer <> 1 then
    raise exception 'Persisted market_screening_summary did not satisfy the response contract: %', v_summary;
  end if;

  select record_json -> 'record' into v_watch
    from public.izi_onchain_snapshots
   where dataset = 'market_candidates' and provider = 'dexscreener' and record_index = 0;
  if v_watch #>> '{screening,status}' <> 'WATCH'
     or v_watch #>> '{screening,formula_version}' <> 'izi_market_v2'
     or v_watch #>> '{screening,score_eligible}' <> 'true'
     or jsonb_typeof(v_watch #> '{screening,score}') <> 'number' then
    raise exception 'Eligible WATCH snapshot cannot be consumed as expected: %', v_watch;
  end if;

  select record_json -> 'record' into v_incomplete
    from public.izi_onchain_snapshots
   where dataset = 'market_candidates' and provider = 'dexscreener' and record_index = 1;
  if v_incomplete #>> '{screening,status}' <> 'INCOMPLETE'
     or v_incomplete #> '{screening,score}' <> 'null'::jsonb
     or v_incomplete #>> '{screening,score_eligible}' <> 'false' then
    raise exception 'INCOMPLETE snapshot must preserve a null score and false eligibility: %', v_incomplete;
  end if;

  select record_json -> 'record' into v_unranked
    from public.izi_onchain_snapshots
   where dataset = 'market_candidates' and provider = 'dexscreener' and record_index = 2;
  if v_unranked #>> '{screening,status}' <> 'WATCH'
     or v_unranked #>> '{screening,score_eligible}' <> 'false' then
    raise exception 'Invalid WATCH must remain available as an unranked record: %', v_unranked;
  end if;

  select record_json -> 'record' into v_wallet
    from public.izi_onchain_snapshots
   where dataset = 'wallet_activity' and provider = 'helius';
  if v_wallet ->> 'analysis_completeness_scope' <> 'bounded_sample_only_not_lifetime_history'
     or v_wallet ->> 'historical_window_has_more' <> 'true'
     or v_wallet ->> 'recent_window_has_more' <> 'false' then
    raise exception 'Wallet bounded-window metadata was not preserved: %', v_wallet;
  end if;

  if (select count(*) from public.izi_onchain_snapshots where dataset = 'market_validation') <> 2 then
    raise exception 'DexPaprika + GeckoTerminal validation rows did not coexist in one run';
  end if;
  if (select count(*) from public.izi_onchain_snapshots where dataset = 'market_candidates') <> 4 then
    raise exception 'Three DexScreener candidates and independent GeckoTerminal discovery row were not preserved';
  end if;
  if (select count(distinct record_index) from public.izi_onchain_snapshots where dataset = 'market_candidates') <> 4 then
    raise exception 'Market discovery record indexes collided';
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

-- A second authenticated owner must see only their own row and run.
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
do $$
begin
  if (select count(*) from public.izi_ingestion_runs) <> 1
     or (select count(*) from public.izi_onchain_snapshots) <> 1 then
    raise exception 'Second owner can see rows belonging to another owner';
  end if;
end
$$;

rollback;
