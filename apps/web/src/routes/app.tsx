import { useQuery } from '@tanstack/react-query';
import { Link, NavLink, Route, Routes, useMatch, useSearchParams } from 'react-router';
import { Empty, ErrorNotice, Loading, Pill } from '../components/ui';
import { api, type PublicConfig } from '../lib/api';
import { IncidentList } from './incident-list';
import { Workspace } from './workspace';

export const views = ['overview', 'timeline', 'evidence', 'intelligence', 'runs'] as const;
export type View = typeof views[number];
const viewLabels: Record<View, string> = {
  overview: 'Overview', timeline: 'Timeline', evidence: 'Evidence', intelligence: 'Intelligence', runs: 'Runs',
};

function Navigation() {
  const match = useMatch('/incidents/:incidentId/*');
  const [query] = useSearchParams();
  const id = match?.params.incidentId;
  const active = match?.params['*']?.startsWith('runs/') ? 'runs' : query.get('view') ?? 'overview';
  return (
    <aside className="sidebar">
      <nav aria-label="Workspace navigation">
        <NavLink end className="nav-link" to="/"><span className="nav-symbol" aria-hidden="true">▤</span>Incidents</NavLink>
        {id && <div className="incident-nav">
          <p className="nav-caption">Incident workspace</p>
          {views.map((view) => (
            <Link key={view} className={'nav-link' + (active === view ? ' active' : '')}
              aria-current={active === view ? 'page' : undefined}
              to={'/incidents/' + id + (view === 'overview' ? '' : '?view=' + view)}>
              {viewLabels[view]}
            </Link>
          ))}
        </div>}
      </nav>
      <nav className="nav-footer" aria-label="Preferences">
        <NavLink className="nav-link" to="/settings">Settings</NavLink>
        <NavLink className="nav-link" to="/about">About</NavLink>
      </nav>
    </aside>
  );
}

function Settings() {
  const config = useQuery({
    queryKey: ['public-config'],
    queryFn: ({ signal }) => api<PublicConfig>('/config/public', { signal }),
  });
  const status = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => api<{ status: string }>('/health', { signal }),
  });
  return (
    <div className="page">
      <header className="page-header"><div><h1>Settings</h1><p>Local runtime and analysis limits.</p></div></header>
      <section className="panel">
        <div className="panel-heading"><h2>Analysis runtime</h2><Pill tone="copper">Mock mode</Pill></div>
        <div className="panel-body">
          {config.isPending && <Loading />}
          <ErrorNotice error={config.error || status.error} retry={() => { void config.refetch(); void status.refetch(); }} />
          {config.data && <dl className="details">
            <dt>Rule set</dt><dd className="mono">{config.data.model}</dd>
            <dt>Worker</dt><dd>{status.data?.status === 'ready' ? 'Ready' : 'Unavailable'}</dd>
            <dt>Run timeout</dt><dd>{config.data.max_run_seconds} s</dd>
            <dt>Tool calls per run</dt><dd>{config.data.max_tool_calls_per_run}</dd>
            <dt>Evidence per incident</dt><dd>{config.data.max_evidence}</dd>
          </dl>}
        </div>
      </section>
    </div>
  );
}

function About() {
  return (
    <div className="page">
      <header className="page-header"><div><h1>About</h1><p>Incident Intelligence · Local workspace</p></div></header>
      <section className="panel panel-body prose">
        <h2>Evidence and human decisions</h2>
        <p>Incident Intelligence keeps observations, competing explanations and operator decisions in one workspace.</p>
        <p>The checkout demo uses synthetic observations. Its deterministic mock rules produce proposed next steps. An operator records any lifecycle change.</p>
        <Link className="button" to="/">Open incidents</Link>
      </section>
    </div>
  );
}

function NotFound() {
  return <div className="page"><Empty title="Page not found"><Link to="/">Return to incidents</Link></Empty></div>;
}

export function App() {
  return (
    <>
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="app-header">
        <Link to="/" className="brand"><span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          <span>Incident Intelligence</span>
        </Link>
        <div className="header-status"><span className="local-label">Local workspace</span><Pill tone="copper">Mock mode</Pill></div>
      </header>
      <div className="app-layout">
        <Navigation />
        <main id="main">
          <Routes>
            <Route path="/" element={<IncidentList />} />
            <Route path="/incidents/:incidentId" element={<Workspace />} />
            <Route path="/incidents/:incidentId/runs/:runId" element={<Workspace />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/about" element={<About />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </main>
      </div>
    </>
  );
}
