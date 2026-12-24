import { getOperatorDashboard, type EvaluationRun } from "../lib/operator-api";

export const dynamic = "force-dynamic";

function display(value: string | null | undefined) {
  return value ? new Date(value).toLocaleString() : "Not recorded";
}

function metric(values: Record<string, unknown>, key: string) {
  const value = values[key];
  return typeof value === "number" ? value.toFixed(3) : "Not recorded";
}

function RunCard({ run }: { run: EvaluationRun }) {
  const label = run.provider_kind === "hosted" ? "Hosted-model evaluation" : "Deterministic or retrieval-only evaluation";
  return <article className="run-card">
    <h3>{label}</h3><p className="muted">Run {run.id} · {display(run.completed_at ?? run.started_at)}</p>
    <dl>
      <dt>Dataset</dt><dd>{run.dataset_version}</dd><dt>Corpus snapshot</dt><dd className="mono">{run.corpus_snapshot_hash}</dd>
      <dt>Recall@5</dt><dd>{metric(run.aggregate, "recall_at_5")}</dd><dt>MRR</dt><dd>{metric(run.aggregate, "mrr")}</dd>
      <dt>Latency p50 / p95</dt><dd>{metric(run.aggregate, "latency_p50_ms")} / {metric(run.aggregate, "latency_p95_ms")} ms</dd>
      <dt>Failures</dt><dd>{run.failures?.length ?? 0}</dd>
    </dl>
    {(run.failures?.length ?? 0) > 0 && <details><summary>Show failed cases</summary><ul className="failures">
      {run.failures?.map((failure) => <li key={`${failure.mode}-${failure.case_id}`}><strong>{failure.case_id}</strong> ({failure.mode}): {failure.question ?? "Unlabelled case"}{failure.failure_code ? ` — ${failure.failure_code}` : ""}</li>)}
    </ul></details>}
  </article>;
}

export default async function HomePage() {
  const dashboard = await getOperatorDashboard();
  if (dashboard.state !== "ready") {
    const detail = dashboard.state === "unconfigured" ? "Set CHANGE_PULSE_OPERATOR_TOKEN in the server runtime; it is never sent to browser JavaScript." : dashboard.message;
    return <main><header><p className="eyebrow">ChangePulse operator</p><h1>Reporting unavailable</h1><p className="summary">{detail}</p></header></main>;
  }
  const { counts } = dashboard.sources;
  return <main>
    <header><p className="eyebrow">ChangePulse operator</p><h1>Public knowledge reliability</h1><p className="summary">Live, read-only PostgreSQL reporting. Deterministic smoke results are not hosted-model quality results.</p></header>
    <section className="grid" aria-label="Indexed public corpus"><article><h2>Public sources</h2><p className="stat">{counts.source_count}</p></article><article><h2>Current indexed versions</h2><p className="stat">{counts.indexed_version_count}</p></article><article><h2>Searchable chunks</h2><p className="stat">{counts.indexed_chunk_count}</p></article></section>
    <section><h2>Configured source status</h2><div className="table-wrap"><table><thead><tr><th>Source</th><th>Records</th><th>Indexed</th><th>Last observed</th><th>Last indexed</th></tr></thead><tbody>{dashboard.sources.source_groups.map((group) => <tr key={`${group.owner}/${group.collection}/${group.source_type}`}><td>{group.owner}/{group.collection} ({group.source_type})</td><td>{group.source_count}</td><td>{group.indexed_version_count}</td><td>{display(group.last_observed_at)}</td><td>{display(group.last_indexed_at)}</td></tr>)}</tbody></table></div></section>
    <section><h2>Synchronization</h2><div className="table-wrap"><table><thead><tr><th>Source group</th><th>Status</th><th>Last success</th><th>Last attempt</th></tr></thead><tbody>{dashboard.sources.sync_cursors.map((cursor) => <tr key={cursor.source_group}><td>{cursor.source_group}</td><td>{cursor.has_error ? "Error" : cursor.status}</td><td>{display(cursor.last_success_at)}</td><td>{display(cursor.last_attempt_at)}</td></tr>)}</tbody></table></div></section>
    <section><h2>Evaluation history</h2><p className="muted">Each persisted run remains separate by run ID, time, dataset, and corpus snapshot. This includes Phase 05 baseline and audited reruns when they exist in PostgreSQL.</p><div className="runs">{dashboard.runs.map((run) => <RunCard key={run.id} run={run} />)}</div></section>
  </main>;
}
