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
