const test = require('node:test');
const assert = require('node:assert/strict');
const contract = require('./contract.js');

function row(index, record, provider = 'dexscreener') {
  return {
    provider,
    dataset: 'market_candidates',
    record_index: index,
    observed_at_epoch_s: 1798000000,
    captured_at: '2026-12-25T00:00:00.000Z',
    record_json: { source: provider, dataset: 'market_candidates', record },
  };
}

function watch(score, overrides = {}) {
  return {
    token_address: 'mint-' + score,
    screening: {
      status: 'WATCH',
      score,
      score_eligible: true,
      evidence_complete: true,
      formula_version: 'izi_market_v2',
      ...overrides,
    },
  };
}

test('eligible WATCH requires the complete producer contract and a finite numeric score', () => {
  assert.equal(contract.isEligibleWatch(watch(84)), true);
  assert.equal(contract.isEligibleWatch(watch(84, { score: '84' })), false);
  assert.equal(contract.isEligibleWatch(watch(84, { formula_version: 'old' })), false);
  assert.equal(contract.isEligibleWatch(watch(84, { evidence_complete: false })), false);
  assert.equal(contract.isEligibleWatch(watch(84, { score_eligible: false })), false);
  assert.equal(contract.isEligibleWatch(watch(Infinity)), false);
  assert.equal(contract.isEligibleWatch(watch(101)), false);
});

test('INCOMPLETE and invalid WATCH are distinguished from eligible WATCH', () => {
  assert.equal(contract.classifyCandidate({ screening: { status: 'INCOMPLETE', score: null } }), 'INCOMPLETE');
  assert.equal(contract.classifyCandidate(watch(70, { evidence_complete: false })), 'UNRANKED');
  assert.equal(contract.classifyCandidate(watch(70)), 'WATCH');
});

test('snapshot ranking sorts eligible WATCH descending and preserves ties and unranked order', () => {
  const rows = [
    row(0, { token_address: 'low', screening: watch(70).screening }),
    row(1, { token_address: 'incomplete', screening: { status: 'INCOMPLETE', score: null } }),
    row(2, { token_address: 'high', screening: watch(90).screening }),
    row(3, { token_address: 'tie-first', screening: watch(90).screening }),
    row(4, { token_address: 'bad-watch', screening: watch(99, { score_eligible: false }).screening }),
  ];
  const ranked = contract.rankSnapshotRows(rows);
  assert.deepEqual(ranked.map((item) => item.record.token_address), [
    'high', 'tie-first', 'low', 'incomplete', 'bad-watch',
  ]);
  assert.deepEqual(ranked.map((item) => item.classification), [
    'WATCH', 'WATCH', 'WATCH', 'INCOMPLETE', 'UNRANKED',
  ]);
});

test('snapshot adapter unwraps record_json.record and retains provenance metadata', () => {
  const input = row(12, { token_address: 'mint-a', screening: { status: 'INCOMPLETE', score: null } }, 'dexscreener');
  const normalized = contract.rankSnapshotRows([input])[0];
  assert.equal(normalized.record.token_address, 'mint-a');
  assert.equal(normalized.snapshot.provider, 'dexscreener');
  assert.equal(normalized.snapshot.dataset, 'market_candidates');
  assert.equal(normalized.snapshot.record_index, 12);
});

test('summary is derived from visible snapshot rows without coercing invalid scores', () => {
  const counts = contract.summarizeRows([
    row(0, watch(88)),
    row(1, { screening: { status: 'INCOMPLETE', score: null } }),
    row(2, watch(0, { evidence_complete: false })),
  ]);
  assert.deepEqual(counts, {
    total_candidates: 3,
    eligible_watch_candidates: 1,
    incomplete_candidates: 1,
    unranked_candidates: 1,
  });
});

test('run summary reads the persisted market_screening_summary object', () => {
  const summary = contract.runSummary({ result_json: { market_screening_summary: { formula_version: 'izi_market_v2', total_candidates: 3 } } });
  assert.equal(summary.formula_version, 'izi_market_v2');
  assert.equal(summary.total_candidates, 3);
});
