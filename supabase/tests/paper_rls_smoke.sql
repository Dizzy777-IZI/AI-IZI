-- PostgreSQL smoke test for isolated Solana PAPER and Bybit PAPER ledgers.
-- Uses synthetic test rows only. No wallet or exchange keys are involved.

insert into public.solana_paper_journal_events (
    owner_id, event_key, config_fingerprint, journal_version, source_sequence,
    intent_id, intent_json, result_json, created_at_ms
) values (
    '11111111-1111-4111-8111-111111111111', repeat('a', 64), repeat('c', 64),
    1, 1, 'paper-smoke-1',
    '{"intent_id":"paper-smoke-1","input_amount_raw":100}'::jsonb,
    '{"intent_id":"paper-smoke-1","status":"FILLED","accepted":true,"can_sign":false,"can_submit":false}'::jsonb,
    1700000000000
);

insert into public.solana_paper_source_events (
    owner_id, event_key, config_fingerprint, source_wallet, source_signature, first_intent_id
) values (
    '11111111-1111-4111-8111-111111111111', repeat('b', 64), repeat('c', 64),
    'SyntheticSource111', 'SyntheticSignatureForTestOnly', 'paper-smoke-1'
);

insert into public.solana_paper_state_snapshots (
    owner_id, event_key, config_fingerprint, journal_version, event_count, source_event_count,
    initial_token_balances, current_token_balances, initial_sol_balance_lamports,
    current_sol_balance_lamports, kill_switch_active, kill_switch_reason, snapshot_at_ms
) values (
    '11111111-1111-4111-8111-111111111111', repeat('d', 64), repeat('c', 64),
    1, 1, 1, '{"So11111111111111111111111111111111111111112":1000}'::jsonb,
    '{"So11111111111111111111111111111111111111112":900}'::jsonb,
    100000, 99000, false, '', 1700000000000
);

insert into public.bybit_paper_risk_decisions (
    owner_id, event_key, risk_config_fingerprint, decision_id, symbol, direction,
    entry_price, stop_price, take_profit_price, leverage, margin_mode, equity,
    daily_loss_fraction, market_data_age_seconds, open_positions, pending_entry_orders,
    allowed, reason, risk_budget, quantity, notional, execution_enabled,
    decision_at_ms, risk_input_json, risk_result_json
) values (
    '11111111-1111-4111-8111-111111111111', repeat('e', 64), repeat('f', 64),
    'bybit-paper-smoke-1', 'BTCUSDT', 'LONG', 100, 99, 102, 2, 'ISOLATED',
    1000, 0, 1, 0, 0, true, 'risk policy approved paper proposal',
    2.5, 2.5, 250, false, 1700000000000,
    '{"equity":"1000","market_data_age_seconds":1}'::jsonb,
    '{"decision_id":"bybit-paper-smoke-1","allowed":true,"execution_enabled":false}'::jsonb
);

insert into public.bybit_paper_state_snapshots (
    owner_id, event_key, risk_config_fingerprint, snapshot_version, snapshot_at_ms,
    equity, daily_loss_fraction, open_positions, pending_entry_orders,
    kill_switch_active, kill_switch_reason, execution_enabled, state_json
) values (
    '11111111-1111-4111-8111-111111111111', repeat('1', 64), repeat('f', 64),
    1, 1700000000000, 1000, 0, 0, 0, false, '', false,
    '{"execution_enabled":false,"mode":"PAPER"}'::jsonb
);

begin;
set local role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', true);

do $test$
declare
    v_table text;
    v_tables text[] := array[
        'solana_paper_journal_events',
        'solana_paper_source_events',
        'solana_paper_state_snapshots',
        'bybit_paper_risk_decisions',
        'bybit_paper_state_snapshots'
    ];
    v_count integer;
begin
    foreach v_table in array v_tables loop
        execute format('select count(*) from public.%I', v_table) into v_count;
        if v_count <> 1 then
            raise exception 'Expected exactly one own synthetic row in public.%, got %', v_table, v_count;
        end if;
    end loop;

    begin
        insert into public.bybit_paper_risk_decisions (
            owner_id, event_key, risk_config_fingerprint, decision_id, symbol, direction,
            entry_price, stop_price, take_profit_price, leverage, margin_mode, equity,
            daily_loss_fraction, market_data_age_seconds, open_positions, pending_entry_orders,
            allowed, reason, execution_enabled, decision_at_ms, risk_input_json, risk_result_json
        ) values (
            '22222222-2222-4222-8222-222222222222', repeat('2', 64), repeat('3', 64),
            'cross-owner-smoke', 'BTCUSDT', 'LONG', 100, 99, 102, 2, 'ISOLATED',
            1000, 0, 1, 0, 0, true, 'must be rejected', false, 1700000000000,
            '{}'::jsonb, '{"decision_id":"cross-owner-smoke","execution_enabled":false}'::jsonb
        );
        raise exception 'RLS unexpectedly allowed cross-owner Bybit paper INSERT';
    exception when insufficient_privilege then
        null;
    end;

    begin
        update public.solana_paper_journal_events set intent_id = 'modified';
        raise exception 'Solana paper UPDATE unexpectedly allowed';
    exception when insufficient_privilege then
        null;
    end;
    begin
        delete from public.solana_paper_journal_events;
        raise exception 'Solana paper DELETE unexpectedly allowed';
    exception when insufficient_privilege then
        null;
    end;
    begin
        update public.bybit_paper_risk_decisions set reason = 'modified';
        raise exception 'Bybit paper UPDATE unexpectedly allowed';
    exception when insufficient_privilege then
        null;
    end;
    begin
        delete from public.bybit_paper_risk_decisions;
        raise exception 'Bybit paper DELETE unexpectedly allowed';
    exception when insufficient_privilege then
        null;
    end;
end
$test$;
rollback;

begin;
set local role anon;
do $test$
declare
    v_table text;
    v_tables text[] := array[
        'solana_paper_journal_events',
        'solana_paper_source_events',
        'solana_paper_state_snapshots',
        'bybit_paper_risk_decisions',
        'bybit_paper_state_snapshots'
    ];
    v_count integer;
begin
    foreach v_table in array v_tables loop
        begin
            execute format('select count(*) from public.%I', v_table) into v_count;
            raise exception 'Anonymous SELECT unexpectedly allowed on public.%', v_table;
        exception when insufficient_privilege then
            null;
        end;
    end loop;
end
$test$;
rollback;
