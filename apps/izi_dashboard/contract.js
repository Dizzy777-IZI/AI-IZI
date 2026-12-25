(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.IZIContract = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const FORMULA_VERSION = "izi_market_v2";

  function objectOrEmpty(value) {
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  }

  function recordFromSnapshot(row) {
    const source = objectOrEmpty(row);
    const wrapper = objectOrEmpty(source.record_json);
    const record = objectOrEmpty(wrapper.record);
    return Object.keys(record).length > 0 ? record : objectOrEmpty(source.record);
  }

  function isEligibleWatch(candidate) {
    const screening = objectOrEmpty(objectOrEmpty(candidate).screening);
    const score = screening.score;
    return screening.status === "WATCH" &&
      screening.score_eligible === true &&
      screening.evidence_complete === true &&
      screening.formula_version === FORMULA_VERSION &&
      typeof score === "number" && Number.isFinite(score) &&
      score >= 0 && score <= 100;
  }

  function classifyCandidate(candidate) {
    if (isEligibleWatch(candidate)) return "WATCH";
    const screening = objectOrEmpty(objectOrEmpty(candidate).screening);
    return screening.status === "INCOMPLETE" ? "INCOMPLETE" : "UNRANKED";
  }

  function rankSnapshotRows(rows) {
    const normalized = (Array.isArray(rows) ? rows : []).map((row, index) => {
      const source = objectOrEmpty(row);
      const record = recordFromSnapshot(source);
      return {
        record,
        classification: classifyCandidate(record),
        snapshot: {
          provider: typeof source.provider === "string" ? source.provider : null,
          dataset: typeof source.dataset === "string" ? source.dataset : null,
          record_index: Number.isSafeInteger(source.record_index) ? source.record_index : null,
          observed_at_epoch_s: Number.isSafeInteger(source.observed_at_epoch_s) ? source.observed_at_epoch_s : null,
          captured_at: typeof source.captured_at === "string" ? source.captured_at : null,
        },
        index,
      };
    });

    normalized.sort((left, right) => {
      const leftWatch = left.classification === "WATCH";
      const rightWatch = right.classification === "WATCH";
      if (leftWatch !== rightWatch) return leftWatch ? -1 : 1;
      if (leftWatch && rightWatch) {
        return right.record.screening.score - left.record.screening.score || left.index - right.index;
      }
      return left.index - right.index;
    });

    return normalized.map(({ index: _index, ...item }) => item);
  }

  function summarizeRows(rows) {
    const ranked = rankSnapshotRows(rows);
    return {
      total_candidates: ranked.length,
      eligible_watch_candidates: ranked.filter((item) => item.classification === "WATCH").length,
      incomplete_candidates: ranked.filter((item) => item.classification === "INCOMPLETE").length,
      unranked_candidates: ranked.filter((item) => item.classification === "UNRANKED").length,
    };
  }

  function runSummary(run) {
    const result = objectOrEmpty(objectOrEmpty(run).result_json);
    return objectOrEmpty(result.market_screening_summary);
  }

  return Object.freeze({
    FORMULA_VERSION,
    recordFromSnapshot,
    isEligibleWatch,
    classifyCandidate,
    rankSnapshotRows,
    summarizeRows,
    runSummary,
  });
});
