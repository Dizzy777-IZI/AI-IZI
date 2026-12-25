"use strict";
const fs = require("node:fs");
const path = require("node:path");
const contract = require("./runtime-config-contract.js");

function buildRuntimeConfig(environment) {
  const result = contract.validateRuntimeConfig({
    environment: environment.IZI_ENVIRONMENT,
    projectRef: environment.IZI_SUPABASE_PROJECT_REF,
    supabaseUrl: environment.IZI_SUPABASE_URL,
    publishableKey: environment.IZI_SUPABASE_PUBLISHABLE_KEY,
  });
  if (!result.ok) throw new Error(result.code);
  return "window.IZI_RUNTIME_CONFIG = Object.freeze(" +
    JSON.stringify(result.config) + ");\n";
}

function main() {
  const outputPath = path.join(__dirname, "runtime-config.js");
  const source = buildRuntimeConfig(process.env);
  fs.writeFileSync(outputPath, source, { encoding: "utf8" });
  const config = contract.validateRuntimeConfig({
    environment: process.env.IZI_ENVIRONMENT,
    projectRef: process.env.IZI_SUPABASE_PROJECT_REF,
    supabaseUrl: process.env.IZI_SUPABASE_URL,
    publishableKey: process.env.IZI_SUPABASE_PUBLISHABLE_KEY,
  }).config;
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

module.exports = { buildRuntimeConfig };
