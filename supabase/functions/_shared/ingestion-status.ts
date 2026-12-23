export type IngestionRunStatus = "succeeded" | "partial" | "failed";

export function deriveIngestionRunStatus(input: {
  marketDiscoveryOk: boolean;
  candidatesFound: number;
  failedDatasets: number;
  successfulDatasets: number;
}): IngestionRunStatus {
  if (!input.marketDiscoveryOk && input.candidatesFound === 0) return "failed";
  if (input.failedDatasets === 0) return "succeeded";
  if (input.successfulDatasets > 0) return "partial";
  return "failed";
}
