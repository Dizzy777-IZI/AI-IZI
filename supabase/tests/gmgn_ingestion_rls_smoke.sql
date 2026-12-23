-- RLS smoke test for owner-scoped GMGN ingestion snapshots.
begin;

insert into public.gmgn_ingestion_runs(owner_id, run_id, status, result_json)
values
  ('11111111-1111-4111-8111-111111111111', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'succeeded', '{"fixture":true}'::jsonb),
  ('22222222-2222-4222-8222-222222222222', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'succeeded', '{"fixture":true}'::jsonb);

insert into public.gmgn_source_snapshots(
  owner_id, run_id, event_key, chain, dataset, record_index, observed_at_epoch_s, record_json
)
values
  ('11111111-1111-4111-8111-111111111111', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
   repeat('a',64), 'sol', 'smartmoney', 0, 1798000000, '{"label":"smart_money"}'::jsonb),
  ('22222222-2222-4222-8222-222222222222', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
   repeat('b',64), 'sol', 'kol', 0, 1798000000, '{"label":"kol"}'::jsonb);

set local role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', true);

do $$
declare
  run_count integer;
  snapshot_count integer;
begin
  select count(*) into run_count from public.gmgn_ingestion_runs;
  select count(*) into snapshot_count from public.gmgn_source_snapshots;
  if run_count <> 1 or snapshot_count <> 1 then
    raise exception 'GMGN ingestion RLS isolation failed: runs %, snapshots %', run_count, snapshot_count;
  end if;
  if has_table_privilege('authenticated', 'public.gmgn_ingestion_runs', 'INSERT') then
    raise exception 'authenticated role unexpectedly has INSERT on gmgn_ingestion_runs';
  end if;
  if has_table_privilege('authenticated', 'public.gmgn_source_snapshots', 'INSERT') then
    raise exception 'authenticated role unexpectedly has INSERT on gmgn_source_snapshots';
  end if;
  if has_table_privilege('anon', 'public.gmgn_ingestion_runs', 'SELECT') or
     has_table_privilege('anon', 'public.gmgn_source_snapshots', 'SELECT') then
    raise exception 'anon role unexpectedly has SELECT on GMGN ingestion tables';
  end if;
  if not has_table_privilege('service_role', 'public.gmgn_source_snapshots', 'DELETE') then
    raise exception 'service_role lacks DELETE required for retention cleanup';
  end if;
end
$$;

rollback;
