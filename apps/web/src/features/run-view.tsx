import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { Empty, ErrorNotice, label, Loading, localDate, Pill, StatusPill } from '../components/ui';
import { api, isActive, shortId, write, type EvidenceRef, type Hypothesis, type RunDetail } from '../lib/api';

type OpenEvidence = (id: string) => void;

const errorMessages: Record<string, string> = {
  agent_failed: 'At least one agent returned an invalid result.',
  invalid_agent_output: 'The result did not match the agent schema.',
  invalid_evidence_reference: 'The result cited evidence outside this snapshot.',
  evidence_out_of_scope: 'The tool requested evidence outside this snapshot.',
  tool_not_allowed: 'The role requested an unavailable tool.',
  invalid_tool_arguments: 'The tool arguments were rejected.',
  budget_exceeded: 'The tool call budget was reached.',
  run_timeout: 'The run reached its time limit.',
  lease_expired: 'The previous worker stopped responding.',
  worker_stopped: 'The local worker stopped before this run finished.',
  internal_worker_error: 'The worker encountered an internal error.',
};

function failure(code: string) {
  return errorMessages[code] ?? label(code);
}

export function EvidenceLinks({ ids, evidence, open }: { ids: string[]; evidence: EvidenceRef[]; open: OpenEvidence }) {
  return (
    <span className="refs">
      {ids.map((id) => {
        const item = evidence.find((entry) => entry.id === id);
        return (
          <button type="button" className="ref" key={id} onClick={() => open(id)} title={item?.summary}>
            {item?.public_ref ?? shortId(id)}
          </button>
        );
      })}
    </span>
  );
}

function HypothesisCard({ item, evidence, open }: { item: Hypothesis; evidence: EvidenceRef[]; open: OpenEvidence }) {
  return (
    <article className="hypothesis">
      <div className="hypothesis-heading">
        <h3>{item.title}</h3>
        <div className="tag-row"><Pill tone={item.status === 'supported' ? 'info' : 'neutral'}>{label(item.status)}</Pill>
          <span className="small mute">{label(item.confidence)} confidence</span></div>
      </div>
      <p>{item.rationale}</p>
      <div className="cite-grid">
        <div><h4>Supporting evidence</h4>{item.supporting_evidence_ids.length
          ? <EvidenceLinks ids={item.supporting_evidence_ids} evidence={evidence} open={open} />
          : <p className="mute small">None in snapshot</p>}</div>
        <div><h4>Counterevidence</h4>{item.contradicting_evidence_ids.length
          ? <EvidenceLinks ids={item.contradicting_evidence_ids} evidence={evidence} open={open} />
          : <p className="mute small">None in snapshot</p>}</div>
      </div>
      {item.missing_evidence.length > 0 && <p className="small"><strong>Missing</strong> <span className="mute">{item.missing_evidence.join(' · ')}</span></p>}
      <p className="next-test"><strong>Next test</strong> {item.next_test}</p>
    </article>
  );
}

function Inspection({ detail, open }: { detail: RunDetail; open: OpenEvidence }) {
  return (
    <>
      <section className="panel">
        <div className="panel-heading"><h2>Evidence snapshot</h2><span className="count">{detail.snapshot.evidence.length}</span></div>
        <div className="panel-body">
          <dl className="details">
            <dt>Run ID</dt><dd className="mono break">{detail.id}</dd>
            <dt>Snapshot ID</dt><dd className="mono break">{detail.snapshot.id}</dd>
            <dt>Captured</dt><dd><time dateTime={detail.snapshot.created_at}>{localDate(detail.snapshot.created_at)}</time></dd>
            <dt>Digest</dt><dd className="mono break">{detail.snapshot.sha256}</dd>
            <dt>Rule version</dt><dd className="mono">{detail.prompt_version}</dd>
          </dl>
          {detail.snapshot.evidence.length > 0
            ? <EvidenceLinks ids={detail.snapshot.evidence.map((item) => item.id)} evidence={detail.snapshot.evidence} open={open} />
            : <p className="mute">This snapshot has no evidence.</p>}
        </div>
      </section>
      <section className="panel">
        <div className="panel-heading"><h2>Tool trace</h2><span className="count">{detail.trace.length}</span></div>
        {detail.trace.length === 0 && <Empty title="No tool calls recorded" />}
        {detail.trace.length > 0 && <ol className="trace-list">
          {detail.trace.map((event) => (
            <li key={event.id}>
              <details>
                <summary>
                  <span className="mono">{event.name}</span>
                  <span className="mute small">{label(event.role)} · {event.duration_ms} ms</span>
                  <Pill tone={event.status === 'rejected' ? 'critical' : 'neutral'}>{label(event.status)}</Pill>
                </summary>
                <div className="trace-detail">
                  {event.error_code && <p className="notice notice-error">{failure(event.error_code)}</p>}
                  <pre className="evidence-original">{JSON.stringify(event.args, null, 2)}</pre>
                  <EvidenceLinks ids={event.evidence_ids} evidence={detail.snapshot.evidence} open={open} />
                </div>
              </details>
            </li>
          ))}
        </ol>}
      </section>
    </>
  );
}

export function AnalysisRun({ incidentId, runId, inspect, open }: {
  incidentId: string; runId: string; inspect: boolean; open: OpenEvidence;
}) {
  const client = useQueryClient();
  const path = '/incidents/' + incidentId + '/runs/' + runId;
  const key = ['incident', incidentId, 'run', runId];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api<RunDetail>(path, { signal }),
    refetchInterval: (entry) => entry.state.data && isActive(entry.state.data) ? 800 : false,
  });
  const cancel = useMutation({
    mutationFn: () => write<RunDetail>(path + '/cancel', 'POST', undefined),
    onSuccess: (run) => {
      client.setQueryData(key, run);
      void client.invalidateQueries({ queryKey: ['incident', incidentId, 'workspace'] });
    },
    onError: () => { void query.refetch(); },
  });
  const run = query.data;
  return (
    <div className="analysis-stack">
      {query.isPending && <Loading text="Opening analysis run…" />}
      <ErrorNotice error={query.error} retry={() => void query.refetch()} />
      <ErrorNotice error={cancel.error} />
      {run && <>
        <section className="panel run-summary">
          <div className="panel-heading">
            <div className="heading-with-label"><h2>Analysis run</h2><span className="mono mute">{shortId(run.id)}</span></div>
            {isActive(run) ? <button className="button button-small" disabled={cancel.isPending} onClick={() => cancel.mutate()}>Cancel run</button>
              : !inspect && <Link className="button button-small" to={path}>Run inspector <span aria-hidden="true">↗</span></Link>}
          </div>
          <div className="panel-body run-summary-body">
            <div className="tag-row">
              <span role="status"><StatusPill status={run.status} /></span>
              <Pill tone="copper">Mock</Pill>
              {run.stale && <Pill tone="copper">Outdated snapshot</Pill>}
            </div>
            <dl className="inline-details">
              <div><dt>Rule set</dt><dd className="mono">{run.model}</dd></div>
              <div><dt>Duration</dt><dd>{run.duration_ms === null ? '—' : run.duration_ms + ' ms'}</dd></div>
              <div><dt>Snapshot</dt><dd className="mono">{shortId(run.snapshot_id)} · v{run.incident_version}</dd></div>
              <div><dt>Started</dt><dd>{run.started_at ? localDate(run.started_at) : 'Waiting for worker'}</dd></div>
            </dl>
            {run.stale && <p className="notice">This result describes an earlier version of the incident. Run a new analysis to include subsequent changes.</p>}
            {run.error_code && <p className="notice notice-error">{failure(run.error_code)}</p>}
            <div className="agent-phases">
              {(['diagnostic', 'coordination'] as const).map((role) => {
                const result = run.agents.find((item) => item.role === role);
                const state = result?.status ?? (run.active_role === role ? 'running' : isActive(run) ? 'queued' : null);
                return (
                  <div key={role} className="phase">
                    <span>{label(role)}</span>
                    {state ? <StatusPill status={state} /> : <small className="mute">Skipped</small>}
                  </div>
                );
              })}
            </div>
          </div>
        </section>
        {run.agents.map((agent) => {
          if (!agent.output) return (
            <section key={agent.role} className="notice notice-error"><strong>{label(agent.role)}:</strong> {failure(agent.error_code ?? 'agent_failed')}</section>
          );
          if (agent.role === 'diagnostic') return (
            <section key={agent.role} className="panel">
              <div className="panel-heading"><h2>Hypotheses</h2><span className="count">{agent.output.hypotheses.length}</span></div>
              <div className="hypotheses">
                {agent.output.hypotheses.length === 0 && <Empty title="No hypotheses for this evidence" />}
                {agent.output.hypotheses.map((item) => (
                  <HypothesisCard key={item.title} item={item} evidence={run.snapshot.evidence} open={open} />
                ))}
                {agent.output.evidence_gaps.map((gap) => <p className="notice" key={gap}>{gap}</p>)}
              </div>
            </section>
          );
          return (
            <section key={agent.role} className="panel">
              <div className="panel-heading"><h2>Proposed actions</h2><Pill>Operator review</Pill></div>
              <div className="hypotheses">
                {agent.output.proposed_actions.map((item) => (
                  <article className="hypothesis" key={item.title}>
                    <div className="hypothesis-heading"><h3>{item.title}</h3><span className="small mute">{label(item.priority)} priority</span></div>
                    <p>{item.description}</p>
                    <EvidenceLinks ids={item.evidence_ids} evidence={run.snapshot.evidence} open={open} />
                  </article>
                ))}
                {agent.output.open_decisions.length > 0 && (
                  <div className="notice"><div><strong>Open decisions</strong>
                    <ul>{agent.output.open_decisions.map((decision) => <li key={decision}>{decision}</li>)}</ul>
                  </div></div>
                )}
              </div>
            </section>
          );
        })}
        {inspect && <Inspection detail={run} open={open} />}
      </>}
    </div>
  );
}
