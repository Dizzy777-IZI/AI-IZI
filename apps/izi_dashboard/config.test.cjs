const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const contract = require("./runtime-config-contract.js");
const { buildRuntimeConfig, writeRuntimeConfig } = require("./build-config.cjs");

const KEY = "sb_publishable_test_key_0123456789abcdef";
const DEV_REF = "devprojectref1234567";
const STAGING_REF = "stagingref1234567890";
const PROD_REF = "productionref1234567";

function env(environment, projectRef, supabaseUrl, publishableKey = KEY) {
  return {
    IZI_ENVIRONMENT: environment,
    IZI_SUPABASE_PROJECT_REF: projectRef,
    IZI_SUPABASE_URL: supabaseUrl,
    IZI_SUPABASE_PUBLISHABLE_KEY: publishableKey,
  };
}

function candidate(environment, projectRef, supabaseUrl, publishableKey = KEY) {
  return { environment, projectRef, supabaseUrl, publishableKey };
}

test("development accepts the explicit local Supabase endpoint only", () => {
  const output = buildRuntimeConfig(env("development", "local", "http://127.0.0.1:54321"));
  assert.match(output, /"environment":"development"/);
  assert.match(output, /"projectRef":"local"/);
  assert.match(output, /"supabaseUrl":"http:\/\/127\.0\.0\.1:54321"/);
});

test("development, staging, and production configurations are independent", () => {
  const outputs = [
    buildRuntimeConfig(env("development", DEV_REF, "https://" + DEV_REF + ".supabase.co")),
    buildRuntimeConfig(env("staging", STAGING_REF, "https://" + STAGING_REF + ".supabase.co")),
    buildRuntimeConfig(env("production", PROD_REF, "https://" + PROD_REF + ".supabase.co")),
  ];
  assert.match(outputs[0], /"environment":"development"/);
  assert.match(outputs[1], /"environment":"staging"/);
  assert.match(outputs[2], /"environment":"production"/);
  assert.doesNotMatch(outputs[0], new RegExp(STAGING_REF));
  assert.doesNotMatch(outputs[1], new RegExp(PROD_REF));
  assert.doesNotMatch(outputs[2], new RegExp(DEV_REF));
});

test("missing or unknown environment values fail closed", () => {
  assert.throws(() => buildRuntimeConfig({}), /RUNTIME_ENVIRONMENT_INVALID/);
  assert.throws(() => buildRuntimeConfig(env("preview", DEV_REF, "https://" + DEV_REF + ".supabase.co")), /RUNTIME_ENVIRONMENT_INVALID/);
  assert.throws(() => buildRuntimeConfig(env("staging", "", "https://example.com")), /RUNTIME_PROJECT_IDENTITY_MISMATCH/);
});

test("URL and expected project reference must identify the same Supabase project", () => {
  assert.equal(contract.validateRuntimeConfig(candidate("staging", STAGING_REF, "https://" + PROD_REF + ".supabase.co")).code, "RUNTIME_PROJECT_IDENTITY_MISMATCH");
  assert.equal(contract.validateRuntimeConfig(candidate("production", PROD_REF, "http://" + PROD_REF + ".supabase.co")).code, "RUNTIME_PROJECT_IDENTITY_MISMATCH");
});

test("non-publishable and secret API keys are rejected", () => {
  assert.equal(contract.validateRuntimeConfig(candidate("production", PROD_REF, "https://" + PROD_REF + ".supabase.co", "sb_secret_do_not_use_this")).code, "RUNTIME_PUBLISHABLE_KEY_INVALID");
  assert.equal(contract.validateRuntimeConfig(candidate("production", PROD_REF, "https://" + PROD_REF + ".supabase.co", "service_role")).code, "RUNTIME_PUBLISHABLE_KEY_INVALID");
});

test("arbitrary hosts and non-loopback HTTP development URLs are rejected", () => {
  assert.equal(contract.validateRuntimeConfig(candidate("staging", STAGING_REF, "https://example.com")).code, "RUNTIME_PROJECT_IDENTITY_MISMATCH");
  assert.equal(contract.validateRuntimeConfig(candidate("development", "local", "http://192.168.1.10:54321")).code, "RUNTIME_PROJECT_IDENTITY_MISMATCH");
});

test("dashboard runtime config never falls back to a committed project", () => {
  assert.equal(contract.validateRuntimeConfig(undefined).code, "RUNTIME_CONFIG_MISSING");
});


test("failed environment rebuild removes a stale previously generated runtime file", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "izi-runtime-config-"));
  const outputPath = path.join(directory, "runtime-config.js");
  try {
    fs.writeFileSync(outputPath, "window.IZI_RUNTIME_CONFIG = { projectRef: 'old-target' };\n");
    assert.throws(() => writeRuntimeConfig({}, outputPath), /RUNTIME_ENVIRONMENT_INVALID/);
    assert.equal(fs.existsSync(outputPath), false);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
