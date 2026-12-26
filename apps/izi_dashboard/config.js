(() => {
  "use strict";
  const contract = window.IZI_RUNTIME_CONFIG_CONTRACT;
  const result = contract && typeof contract.validateRuntimeConfig === "function"
    ? contract.validateRuntimeConfig(window.IZI_RUNTIME_CONFIG)
    : { ok: false, code: "RUNTIME_CONFIG_VALIDATOR_MISSING" };
  window.IZI_CONFIG = result.ok ? result.config : null;
  window.IZI_CONFIG_ERROR = result.ok ? null : result.code;
})();
