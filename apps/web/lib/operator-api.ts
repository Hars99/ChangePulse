import "server-only";

export type EvaluationFailure = { case_id: string; question: string | null; category: string | null; mode: string; recall_at_5: number | null; reciprocal_rank: number | null; citation_valid: boolean | null; citation_support: boolean | null; abstained: boolean | null; failure_code: string | null; latency_ms: number; retrieved_source_version_ids: string[] };
export type EvaluationRun = { id: string; dataset_version: string; dataset_hash: string; corpus_snapshot_hash: string; status: string; configuration: Record<string, unknown>; provider_kind: "deterministic" | "hosted"; aggregate: Record<string, unknown>; started_at: string; completed_at: string | null; failures?: EvaluationFailure[] };
export type SourcesReport = { counts: Record<string, number>; source_groups: Array<{ owner: string; collection: string; source_type: string; source_count: number; indexed_version_count: number; last_observed_at: string | null; last_indexed_at: string | null }>; sync_cursors: Array<{ source_group: string; status: string; last_attempt_at: string | null; last_success_at: string | null; has_error: boolean }> };
export type OperatorDashboard = { state: "unconfigured" } | { state: "unavailable"; message: string } | { state: "ready"; sources: SourcesReport; runs: EvaluationRun[] };

const baseUrl = process.env.CHANGE_PULSE_API_BASE_URL ?? "http://127.0.0.1:8000";

async function apiGet<T>(path: string, token: string): Promise<T> {
  const response = await fetch(`${baseUrl}${path}`, { cache: "no-store", headers: { "X-ChangePulse-Operator-Token": token } });
  if (!response.ok) throw new Error(`operator API returned HTTP ${response.status}`);
  return (await response.json()) as T;
}

/** Get only redacted persisted reporting data for a local operator dashboard. */
export async function getOperatorDashboard(): Promise<OperatorDashboard> {
  const token = process.env.CHANGE_PULSE_OPERATOR_TOKEN;
  if (!token) return { state: "unconfigured" };
  try {
    const [sources, runsResponse] = await Promise.all([apiGet<SourcesReport>("/api/v1/sources", token), apiGet<{ runs: EvaluationRun[] }>("/api/v1/evals/runs", token)]);
    const runs = await Promise.all(runsResponse.runs.map(async (run) => apiGet<EvaluationRun>(`/api/v1/evals/runs/${run.id}`, token)));
    return { state: "ready", sources, runs };
  } catch { return { state: "unavailable", message: "The local operator API could not be reached." }; }
}
