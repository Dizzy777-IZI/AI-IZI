"use strict";
const fs = require("node:fs");
const path = require("node:path");
const contract = require("./runtime-config-contract.js");

function resolveEnvironmentConfig(environment) {
  const result = contract.validateRuntimeConfig({
    environment: environment.IZI_ENVIRONMENT,
    projectRef: environment.IZI_SUPABASE_PROJECT_REF,
    supabaseUrl: environment.IZI_SUPABASE_URL,
    publishableKey: environment.IZI_SUPABASE_PUBLISHABLE_KEY,
  });
  if (!result.ok) throw new Error(result.code);
  return result.config;
}

function buildRuntimeConfig(environment) {
  const config = resolveEnvironmentConfig(environment);
  return "window.IZI_RUNTIME_CONFIG = Object.freeze(" +
    JSON.stringify(config) + ");\n";
}

function writeRuntimeConfig(environment, outputPath) {
  try {
    const config = resolveEnvironmentConfig(environment);
    const source = "window.IZI_RUNTIME_CONFIG = Object.freeze(" +
      JSON.stringify(config) + ");\n";
    fs.writeFileSync(outputPath, source, { encoding: "utf8" });
    return config;
  } catch (error) {
    // A failed environment switch must not leave a previous project's config usable.
    try { fs.rmSync(outputPath, { force: true }); } catch { /* preserve the validation/write error */ }
    throw error;
  }
}

function main() {
  const outputPath = path.join(__dirname, "runtime-config.js");
  const config = writeRuntimeConfig(process.env, outputPath);
  process.stdout.write("Generated runtime-config.js for " + config.environment +
    " environment (" + config.projectRef + "). Publishable key is not printed.\n");
}

if (require.main === module) {
  try { main(); }
  catch (error) {
    process.stderr.write("Dashboard configuration rejected: " +
      (error && error.message ? error.message : "INVALID_CONFIGURATION") + "\n");
    process.exitCode = 1;
  }
}

module.exports = { buildRuntimeConfig, writeRuntimeConfig };
