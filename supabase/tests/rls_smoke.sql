-- Verify RLS and grants on every table created by the migration.
do $verify$
declare
    v_table_name text;
    v_table_names text[] := array[
        'market_ticker_snapshots',
        'gmgn_refresh_runs',
        'gmgn_trade_observations',
        'gmgn_wallet_stat_snapshots',
        'gmgn_token_flow_snapshots',
        'gmgn_activity_events',
        'gmgn_activity_sync_state',
        'gmgn_token_intelligence_snapshots'
    ];
    v_rls_enabled boolean;
    v_policy_count integer;
    v_relation text;
begin
    foreach v_table_name in array v_table_names loop
        select c.relrowsecurity
          into v_rls_enabled
          from pg_class as c
          join pg_namespace as n on n.oid = c.relnamespace
         where n.nspname = 'public' and c.relname = v_table_name;

        if coalesce(v_rls_enabled, false) is not true then
            raise exception 'RLS is not enabled for public.%', v_table_name;
        end if;

        select count(*)
          into v_policy_count
          from pg_policies as p
         where p.schemaname = 'public'
           and p.tablename = v_table_name
           and p.roles @> array['authenticated']::name[]
           and p.policyname in (
               v_table_name || '_select_own',
               v_table_name || '_insert_own'
           );

        if v_policy_count <> 2 then
            raise exception 'Expected two owner policies for public.%, got %', v_table_name, v_policy_count;
        end if;

        v_relation := format('public.%I', v_table_name);
        if not has_table_privilege('authenticated', v_relation, 'SELECT')
           or not has_table_privilege('authenticated', v_relation, 'INSERT')
           or has_table_privilege('authenticated', v_relation, 'UPDATE')
           or has_table_privilege('authenticated', v_relation, 'DELETE') then
            raise exception 'Authenticated grants are not least-privilege for public.%', v_table_name;
        end if;

        if has_table_privilege('anon', v_relation, 'SELECT')
           or has_table_privilege('anon', v_relation, 'INSERT')
           or has_table_privilege('anon', v_relation, 'UPDATE')
           or has_table_privilege('anon', v_relation, 'DELETE') then
            raise exception 'Anonymous role has table access to public.%', v_table_name;
        end if;
    end loop;
end $verify$;

-- Executed against a disposable PostgreSQL instance with a minimal Supabase Auth contract.
-- This verifies that the migration runs and that authenticated users cannot read
-- or insert another user's rows, while UPDATE/DELETE and anonymous reads are denied.

-- Seed a second user's record as the migration owner.
insert into public.market_ticker_snapshots (
    owner_id, event_key, source_record_id, captured_at_utc, symbol,
    last_price, turnover_24h, volume_24h, price_change_24h_pct
) values (
    '22222222-2222-4222-8222-222222222222',
    repeat('b', 64), 2, '2026-12-18T00:00:00Z', 'ETHUSDT',
    3000, 100, 2, 0
);

begin;
set local role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', true);

insert into public.market_ticker_snapshots (
    owner_id, event_key, source_record_id, captured_at_utc, symbol,
    last_price, turnover_24h, volume_24h, price_change_24h_pct
) values (
    '11111111-1111-4111-8111-111111111111',
    repeat('a', 64), 1, '2026-12-18T00:00:00Z', 'BTCUSDT',
    90000, 1000, 2, -0.5
);

-- Pagination checkpoints are append-only snapshots rather than an upserted current row.
insert into public.gmgn_activity_sync_state (
    owner_id, event_key, chain, wallet_address, pages_read, next_cursor,
    has_more, status, last_synced_at_epoch_s, first_sync_at_epoch_s,
    rows_returned, rows_rejected
) values
    ('11111111-1111-4111-8111-111111111111', repeat('d', 64), 'sol', 'Wallet111', 1,
     'cursor-1', true, 'MORE_PAGES', 1700000001, 1700000000, 50, 0),
    ('11111111-1111-4111-8111-111111111111', repeat('e', 64), 'sol', 'Wallet111', 2,
     'cursor-2', true, 'MORE_PAGES', 1700000002, 1700000000, 100, 0);

-- A repeated event key must be safely ignored by the same uniqueness key.
insert into public.market_ticker_snapshots (
    owner_id, event_key, source_record_id, captured_at_utc, symbol,
    last_price, turnover_24h, volume_24h, price_change_24h_pct
) values (
    '11111111-1111-4111-8111-111111111111',
    repeat('a', 64), 1, '2026-12-18T00:00:00Z', 'BTCUSDT',
    90000, 1000, 2, -0.5
) on conflict (owner_id, event_key) do nothing;

do $test$
declare
    visible_count integer;
begin
    begin
        insert into public.market_ticker_snapshots (
            owner_id, event_key, source_record_id, captured_at_utc, symbol,
            last_price, turnover_24h, volume_24h, price_change_24h_pct
        ) values (
            '22222222-2222-4222-8222-222222222222',
            repeat('c', 64), 3, '2026-12-18T00:00:00Z', 'SOLUSDT',
            100, 100, 1, 0
        );
        raise exception 'RLS unexpectedly allowed cross-user INSERT';
    exception when insufficient_privilege then
        null;
    end;

    select count(*) into visible_count from public.gmgn_activity_sync_state;
    if visible_count <> 2 then
        raise exception 'Expected two preserved pagination snapshots, received %', visible_count;
    end if;

    select count(*) into visible_count from public.market_ticker_snapshots;
    if visible_count <> 1 then
        raise exception 'RLS expected one visible owner row, received %', visible_count;
    end if;

    begin
        update public.market_ticker_snapshots set symbol = 'HACKED';
        raise exception 'UPDATE unexpectedly allowed';
    exception when insufficient_privilege then
        null;
    end;

    begin
        delete from public.market_ticker_snapshots;
        raise exception 'DELETE unexpectedly allowed';
    exception when insufficient_privilege then
        null;
    end;
end
$test$;
rollback;

begin;
set local role anon;
do $test$
begin
    begin
        perform count(*) from public.market_ticker_snapshots;
        raise exception 'Anonymous SELECT unexpectedly allowed';
    exception when insufficient_privilege then
        null;
    end;
end
$test$;
rollback;
