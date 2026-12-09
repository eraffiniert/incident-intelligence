import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { Empty, ErrorNotice, label, Loading, clock, localDate, Pill, SeverityPill, StatusPill } from '../components/ui';
import {
  ArchiveEditor, EvidenceDrawer, EvidenceEditor, ImportEditor, IncidentEditor, StatusEditor, TimelineEditor,
} from '../features/editors';
import { AnalysisRun, EvidenceLinks } from '../features/run-view';
import {
  api, ApiError, EVIDENCE_TYPES, isActive, pages, shortId, write,
  type Evidence, type Incident, type Run, type Scenario, type TimelineEvent,
} from '../lib/api';

type Editor = 'incident' | 'status' | 'evidence' | 'import' | 'timeline' | 'archive';
type OpenEvidence = (id: string) => void;

function Timeline({ items, evidence, preview, open }: {
  items: TimelineEvent[]; evidence: Evidence[]; preview?: boolean; open: OpenEvidence;
}) {
  if (!items.length) return <Empty title="No timeline events" />;
  return (
    <ol className="timeline">
      {items.map((event) => (
        <li key={event.id}>
          <div className="timeline-time mono">
            <time dateTime={event.occurred_at} title={localDate(event.occurred_at)}>{clock(event.occurred_at)}</time>
          </div>
          <div className="timeline-item">
            <p className="timeline-title">{event.description}</p>
            <div className="timeline-meta">
              <span>{label(event.type)} · {event.source}</span>
              {event.evidence_id && <EvidenceLinks ids={[event.evidence_id]} evidence={evidence} open={open} />}
            </div>
            {!preview && <p className="small mute">Occurred {localDate(event.occurred_at)} · recorded {localDate(event.recorded_at)} by {event.actor}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}

function EvidenceView({ evidence, open, edit, writable }: {
  evidence: Evidence[]; open: OpenEvidence; edit: (editor: Editor) => void; writable: boolean;
}) {
  const [type, setType] = useState('');
  const [service, setService] = useState('');
  const services = [...new Set(evidence.map((item) => item.service))].sort();
  const filtered = evidence.filter((item) => (!type || item.type === type) && (!service || item.service === service));
  return (
    <section className="panel">
      <div className="panel-heading">
        <div className="heading-with-label"><h2>Evidence</h2><span className="count">{filtered.length}</span></div>
        {writable && <div className="actions">
          <button className="button button-small" onClick={() => edit('import')}>Import JSON</button>
          <button className="button button-small button-primary" onClick={() => edit('evidence')}>Add evidence</button>
        </div>}
      </div>
      <div className="filters evidence-filters">
        <label>Type<select value={type} onChange={(event) => setType(event.target.value)}>
          <option value="">All types</option>
          {EVIDENCE_TYPES.map((kind) => <option value={kind} key={kind}>{label(kind)}</option>)}
        </select></label>
        <label>Service<select value={service} onChange={(event) => setService(event.target.value)}>
          <option value="">All services</option>
          {services.map((name) => <option value={name} key={name}>{name}</option>)}
        </select></label>
        {(service || type) && <button className="button button-small button-quiet" onClick={() => { setService(''); setType(''); }}>Reset</button>}
      </div>
      {filtered.length === 0
        ? <Empty title={evidence.length ? 'No matching evidence' : 'No evidence yet'} />
        : <div className="table-scroll" tabIndex={0} role="region" aria-label="Evidence register">
          <table>
            <thead><tr><th>Observation</th><th>Type</th><th>Source</th><th>Occurred</th></tr></thead>
            <tbody>{filtered.map((item) => (
              <tr key={item.id}>
                <td><button className="table-link button-link" onClick={() => open(item.id)}>
                  <span className="eyebrow mono">{item.public_ref}</span>{item.summary}
                </button></td>
                <td>{label(item.type)}</td><td>{item.source}</td>
                <td><time dateTime={item.occurred_at}>{localDate(item.occurred_at)}</time></td>
              </tr>
            ))}</tbody>
          </table>
        </div>}
    </section>
  );
}

function Replay({ scenario, incident, count, pending, advance }: {
  scenario: Scenario; incident: Incident; count: number; pending: boolean; advance: () => void;
}) {
  const index = incident.scenario_step ?? 0;
  const step = scenario.steps[index];
  if (!step) return null;
  const complete = index >= scenario.steps.length - 1;
  return (
    <section className="panel replay" aria-labelledby="replay-title">
      <div className="panel-heading">
        <div>
          <h2 id="replay-title">Evidence replay</h2>
          <p className="small mute">Step {index + 1} of {scenario.steps.length} · {count} observations released</p>
        </div>
        {complete ? <Pill tone="success">Replay complete</Pill> : !incident.archived_at &&
          <button className="button button-warm" onClick={advance} disabled={pending}>
            {pending ? 'Releasing…' : 'Release next evidence'} <span aria-hidden="true">→</span>
          </button>}
      </div>
      <ol className="steps" aria-label="Scenario steps">
        {scenario.steps.map((item, position) => (
          <li key={item.minute} aria-current={position === index ? 'step' : undefined}
            className={position < index ? 'step-past' : position === index ? 'step-current' : ''}>
            <span className="step-track" aria-hidden="true" />
            <span className="mono small">T+{String(item.minute).padStart(2, '0')}m</span>
            <span className="step-title">{item.title}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function RunHistory({ incidentId, runs }: { incidentId: string; runs: Run[] }) {
  return (
    <section className="panel">
      <div className="panel-heading"><h2>Run history</h2><span className="count">{runs.length}</span></div>
      {runs.length === 0 ? <Empty title="No analysis runs yet">Start an analysis from the incident header.</Empty> :
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Run history">
          <table>
            <thead><tr><th>Run</th><th>Status</th><th>Snapshot</th><th>Duration</th><th>Created</th></tr></thead>
            <tbody>{runs.map((run) => (
              <tr key={run.id}>
                <td><Link className="table-link mono" to={'/incidents/' + incidentId + '/runs/' + run.id}>{shortId(run.id)}</Link></td>
                <td><StatusPill status={run.status} /></td>
                <td className="mono">v{run.incident_version} {run.stale && <Pill tone="copper">Outdated</Pill>}</td>
                <td className="mono">{run.duration_ms === null ? '—' : run.duration_ms + ' ms'}</td>
                <td><time dateTime={run.created_at}>{localDate(run.created_at)}</time></td>
              </tr>
            ))}</tbody>
          </table>
        </div>}
    </section>
  );
}

function Overview({ incident, evidence, timeline, runs, open, edit, replay }: {
  incident: Incident; evidence: Evidence[]; timeline: TimelineEvent[]; runs: Run[];
  open: OpenEvidence; edit: (editor: Editor) => void; replay: React.ReactNode;
}) {
  const prefix = '/incidents/' + incident.id;
  return (
    <>
      <div className="metrics" aria-label="Workspace totals">
        <Link className="metric" to={prefix + '?view=evidence'}><span>Evidence items</span><strong>{evidence.length}</strong><i aria-hidden="true">↗</i></Link>
        <Link className="metric" to={prefix + '?view=timeline'}><span>Timeline events</span><strong>{timeline.length}</strong><i aria-hidden="true">↗</i></Link>
        <Link className="metric" to={prefix + '?view=runs'}><span>Analysis runs</span><strong>{runs.length}</strong><i aria-hidden="true">↗</i></Link>
      </div>
      {replay}
      <div className="overview-grid">
        <section className="panel">
          <div className="panel-heading"><h2>Timeline</h2><Link className="text-link" to={prefix + '?view=timeline'}>All events <span aria-hidden="true">↗</span></Link></div>
          <Timeline items={timeline.slice(-4)} evidence={evidence} open={open} preview />
        </section>
        <section className="panel">
          <div className="panel-heading"><h2>Incident details</h2>{!incident.archived_at && <button className="button button-small button-quiet" onClick={() => edit('incident')}>Edit</button>}</div>
          <div className="panel-body">
            <dl className="details">
              <dt>Service</dt><dd className="mono">{incident.service}</dd>
              <dt>Started</dt><dd><time dateTime={incident.started_at}>{localDate(incident.started_at)}</time></dd>
              <dt>Impact</dt><dd>{label(incident.impact.assessment)}</dd>
              {incident.impact.region && <><dt>Region</dt><dd>{incident.impact.region}</dd></>}
              {incident.impact.source && <><dt>Source</dt><dd>{incident.impact.source}</dd></>}
              <dt>Estimated users</dt><dd>{incident.impact.affected_users ?? 'Unknown'}</dd>
              {incident.impact.affected_transactions !== null && <><dt>Est. transactions</dt><dd>{incident.impact.affected_transactions}</dd></>}
              {incident.resolved_at && <><dt>Resolved</dt><dd>{localDate(incident.resolved_at)}</dd></>}
            </dl>
            {incident.description && <p className="small mute">{incident.description}</p>}
            {!incident.archived_at && <button className="button button-small button-quiet" onClick={() => edit('archive')}>Archive incident</button>}
          </div>
        </section>
      </div>
    </>
  );
}

function IncidentWorkspace({ incidentId, runId }: { incidentId: string; runId?: string }) {
  const [params] = useSearchParams();
  const [editor, setEditor] = useState<Editor | null>(null);
  const [evidenceId, setEvidenceId] = useState<string | null>(null);
  const retryKey = useRef<{ key: string; version: number } | null>(null);
  const navigate = useNavigate();
  const client = useQueryClient();
  const base = '/incidents/' + incidentId;
  const view = runId ? 'inspect' : params.get('view') ?? 'overview';
  const workspace = useQuery({
    queryKey: ['incident', incidentId, 'workspace'],
    queryFn: async ({ signal }) => {
      const [incident, timeline, evidence, runs] = await Promise.all([
        api<Incident>(base, { signal }), pages<TimelineEvent>(base + '/timeline', signal),
        pages<Evidence>(base + '/evidence', signal), pages<Run>(base + '/runs', signal),
      ]);
      return { incident, timeline, evidence, runs };
    },
    refetchInterval: (entry) => entry.state.data?.runs.some(isActive) ? 800 : false,
  });
  const slug = workspace.data?.incident.scenario_slug;
  const scenarios = useQuery({
    queryKey: ['scenarios'],
    queryFn: ({ signal }) => api<{ items: Scenario[] }>('/scenarios', { signal }),
    enabled: Boolean(slug),
  });

  async function refresh() {
    await Promise.all([
      client.invalidateQueries({ queryKey: ['incident', incidentId] }),
      client.invalidateQueries({ queryKey: ['incidents'] }),
    ]);
  }
  function close() { setEditor(null); }
  function done() { close(); void refresh(); }

  const advance = useMutation({
    mutationFn: (version: number) => write<Incident>(base + '/scenario/advance', 'POST', { expected_version: version }),
    onSuccess: refresh,
    onError: refresh,
  });
  const start = useMutation({
    mutationFn: (version: number) => {
      if (retryKey.current?.version !== version) retryKey.current = { version, key: crypto.randomUUID() };
      return write<{ run_id: string }>(base + '/runs', 'POST', { expected_version: version }, retryKey.current.key);
    },
    onSuccess: ({ run_id }) => {
      retryKey.current = null;
      void refresh();
      void navigate(base + '/runs/' + run_id);
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code !== 'offline') retryKey.current = null;
      void refresh();
    },
  });

  if (!workspace.data) return <div className="page">
    <Link className="text-link" to="/">← All incidents</Link>
    {workspace.isPending && <Loading />}
    <ErrorNotice error={workspace.error} retry={() => void workspace.refetch()} />
  </div>;
  const { incident, timeline, evidence, runs } = workspace.data;
  const scenario = scenarios.data?.items.find((item) => item.slug === slug);
  const inFlight = runs.find(isActive);
  const latest = runs[0];
  const writable = !incident.archived_at;
  return (
    <div className="page workspace">
      <div className="breadcrumb">
        <Link to="/">All incidents</Link><span aria-hidden="true">/</span><span className="mono">{incident.public_ref}</span>
        {view === 'inspect' && <><span aria-hidden="true">/</span><Link to={base + '?view=runs'}>Runs</Link></>}
      </div>
      <header className="workspace-header">
        <div className="workspace-headline">
          <div className="tag-row"><SeverityPill severity={incident.severity} /><StatusPill status={incident.status} />
            {incident.archived_at && <Pill>Archived</Pill>}
            {slug && <Pill>Synthetic scenario</Pill>}
          </div>
          <h1>{incident.title}</h1>
          <p>{incident.impact.summary || 'Impact is unknown.'}</p>
        </div>
        {writable && <div className="actions workspace-actions">
          {incident.allowed_transitions.length > 0 &&
            <button className="button" onClick={() => setEditor('status')}>Update status</button>}
          {inFlight
            ? <Link className="button button-primary" to={base + '/runs/' + inFlight.id}>View active run</Link>
            : <button className="button button-primary" disabled={start.isPending} onClick={() => start.mutate(incident.version)}>
              <span aria-hidden="true">▷</span> {start.isPending ? 'Queuing…' : 'Run analysis'}
            </button>}
        </div>}
      </header>
      <ErrorNotice error={workspace.error} retry={() => void workspace.refetch()} />
      <ErrorNotice error={start.error || advance.error} />
      {view === 'overview' || !['evidence', 'timeline', 'runs', 'intelligence', 'inspect'].includes(view) ?
        <>
          {slug && <ErrorNotice error={scenarios.error} retry={() => void scenarios.refetch()} />}
          <Overview incident={incident} evidence={evidence} timeline={timeline} runs={runs} open={setEvidenceId} edit={setEditor}
            replay={scenario && <Replay scenario={scenario} incident={incident}
              count={evidence.filter((item) => item.released_step !== null).length}
              pending={advance.isPending} advance={() => advance.mutate(incident.version)} />} />
        </> : null}
      {view === 'evidence' && <EvidenceView evidence={evidence} writable={writable} open={setEvidenceId} edit={setEditor} />}
      {view === 'timeline' && <section className="panel">
        <div className="panel-heading">
          <div className="heading-with-label"><h2>Timeline</h2><span className="count">{timeline.length}</span></div>
          {writable && <button className="button button-primary button-small" onClick={() => setEditor('timeline')}>Add event</button>}
        </div>
        <Timeline items={timeline} evidence={evidence} open={setEvidenceId} />
      </section>}
      {view === 'runs' && <RunHistory incidentId={incidentId} runs={runs} />}
      {view === 'intelligence' && (latest
        ? <AnalysisRun key={latest.id} incidentId={incidentId} runId={latest.id} open={setEvidenceId} inspect={false} />
        : <section className="panel"><Empty title="No analysis yet">Run an analysis to test hypotheses against this incident's evidence.</Empty></section>)}
      {view === 'inspect' && runId && <AnalysisRun key={runId} incidentId={incidentId} runId={runId} open={setEvidenceId} inspect />}

      {editor === 'incident' && <IncidentEditor incident={incident} close={close} saved={done} />}
      {editor === 'status' && <StatusEditor incident={incident} evidence={evidence} close={close} done={done} />}
      {editor === 'archive' && <ArchiveEditor incident={incident} close={close} done={done} />}
      {editor === 'evidence' && <EvidenceEditor incident={incident} evidence={evidence} close={close} done={done} />}
      {editor === 'import' && <ImportEditor incident={incident} close={close} done={done} />}
      {editor === 'timeline' && <TimelineEditor incident={incident} evidence={evidence} close={close} done={done} />}
      {evidenceId && <EvidenceDrawer evidenceId={evidenceId} incidentId={incidentId} known={evidence}
        close={() => setEvidenceId(null)} open={setEvidenceId} />}
    </div>
  );
}

export function Workspace() {
  const { incidentId, runId } = useParams();
  return incidentId ? <IncidentWorkspace key={incidentId} incidentId={incidentId} runId={runId} /> : null;
}
