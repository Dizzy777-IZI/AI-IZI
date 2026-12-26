import { assertEquals } from "jsr:@std/assert@1";
import { deriveIngestionRunStatus } from "./ingestion-status.ts";

Deno.test("marks total market discovery failure with no candidates as failed", () => {
  assertEquals(deriveIngestionRunStatus({
    marketDiscoveryOk: false,
    candidatesFound: 0,
    failedDatasets: 1,
    successfulDatasets: 2,
  }), "failed");
});

Deno.test("marks partial discovery with usable candidates as partial", () => {
  assertEquals(deriveIngestionRunStatus({
    marketDiscoveryOk: false,
    candidatesFound: 3,
    failedDatasets: 1,
    successfulDatasets: 2,
  }), "partial");
});

Deno.test("does not treat optional wallet waiting as a provider failure", () => {
  assertEquals(deriveIngestionRunStatus({
    marketDiscoveryOk: true,
    candidatesFound: 0,
    failedDatasets: 0,
    successfulDatasets: 3,
  }), "succeeded");
});

Deno.test("marks an otherwise empty and failed run as failed", () => {
  assertEquals(deriveIngestionRunStatus({
    marketDiscoveryOk: true,
    candidatesFound: 0,
    failedDatasets: 3,
    successfulDatasets: 0,
  }), "failed");
});
