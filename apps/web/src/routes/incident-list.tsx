import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { Empty, ErrorNotice, label, Loading, localDate, SeverityPill, StatusPill } from '../components/ui';
import { IncidentEditor } from '../features/editors';
import { api, pages, SEVERITIES, STATUSES, write, type Incident, type Scenario } from '../lib/api';

const initialFilters = { q: '', severity: '', status: '', sort: 'updated', archived: false };

export function IncidentList() {
  const [filters, setFilters] = useState(initialFilters);
  const [creating, setCreating] = useState(false);
  const client = useQueryClient();
  const navigate = useNavigate();
  const query = new URLSearchParams({ sort: filters.sort });
  if (filters.q.trim()) query.set('q', filters.q.trim());
  if (filters.severity) query.set('severity', filters.severity);
  if (filters.status) query.set('status', filters.status);
  if (filters.archived) query.set('archived', 'true');

  const scenarios = useQuery({
    queryKey: ['scenarios'],
    queryFn: ({ signal }) => api<{ items: Scenario[] }>('/scenarios', { signal }),
  });
  const list = useQuery({
    queryKey: ['incidents', query.toString()],
    queryFn: ({ signal }) => pages<Incident>('/incidents?' + query, signal),
  });

  function open(incident: Incident) {
    setCreating(false);
    void client.invalidateQueries({ queryKey: ['incidents'] });
    void navigate('/incidents/' + incident.id);
  }

  const launch = useMutation({
    mutationFn: (slug: string) => write<Incident>('/scenarios/' + slug + '/start', 'POST', undefined),
    onSuccess: open,
  });
  const hasFilters = Boolean(filters.q || filters.severity || filters.status || filters.archived || filters.sort !== 'updated');

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Incidents</h1>
          <p>Investigate incidents with a shared timeline, source evidence and decision context.</p>
        </div>
        <button className="button button-primary" onClick={() => setCreating(true)}><span aria-hidden="true">+</span> New incident</button>
      </header>

      <ErrorNotice error={scenarios.error} retry={() => void scenarios.refetch()} />
      {scenarios.data?.items.map((scenario) => (
        <section className="scenario-callout" key={scenario.slug} aria-labelledby="demo-heading">
          <span className="scenario-mark" aria-hidden="true"><i /><i /><i /></span>
          <div className="scenario-intro">
            <p className="eyebrow">Synthetic scenario · {scenario.steps.length} steps</p>
            <h2 id="demo-heading">{scenario.title}</h2>
            <p>{scenario.description}</p>
          </div>
          <button className="button button-warm" onClick={() => launch.mutate(scenario.slug)} disabled={launch.isPending}>
            {launch.isPending ? 'Launching…' : 'Launch demo'} <span aria-hidden="true">↗</span>
          </button>
        </section>
      ))}
      <ErrorNotice error={launch.error} />

      <section className="panel" aria-labelledby="incident-register">
        <div className="panel-heading">
          <h2 id="incident-register">{filters.archived ? 'Archived incidents' : 'Active workspace'}</h2>
          {list.data && <span className="count">{list.data.length}</span>}
        </div>
        <div className="filters">
          <label className="filter-search">Search<input type="search" placeholder="Title, service or ID" value={filters.q} maxLength={120}
            onChange={(event) => setFilters({ ...filters, q: event.target.value })} /></label>
          <label>Status<select value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}>
            <option value="">All statuses</option>
            {STATUSES.map((status) => <option value={status} key={status}>{label(status)}</option>)}
          </select></label>
          <label>Severity<select value={filters.severity} onChange={(event) => setFilters({ ...filters, severity: event.target.value })}>
            <option value="">All severities</option>
            {SEVERITIES.map((severity) => <option value={severity} key={severity}>{severity === 'UNKNOWN' ? 'Unknown' : severity}</option>)}
          </select></label>
          <label>Sort by<select value={filters.sort} onChange={(event) => setFilters({ ...filters, sort: event.target.value })}>
            <option value="updated">Recently updated</option><option value="started">Start time</option><option value="severity">Severity</option>
          </select></label>
          <label className="check"><input type="checkbox" checked={filters.archived}
            onChange={(event) => setFilters({ ...filters, archived: event.target.checked })} /> Archived</label>
          {hasFilters && <button className="button button-small button-quiet" onClick={() => setFilters(initialFilters)}>Reset</button>}
        </div>
        <ErrorNotice error={list.error} retry={() => void list.refetch()} />
        {list.isPending && <Loading text="Loading incidents…" />}
        {list.data?.length === 0 && (
          <Empty title={hasFilters ? 'No matching incidents' : 'No incidents yet'}>
            {hasFilters ? 'Adjust the filters to find an incident.' : 'Create an incident or launch the checkout demo.'}
          </Empty>
        )}
        {list.data && list.data.length > 0 && (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Incident register">
            <table>
              <thead><tr><th>Incident</th><th>Status</th><th>Severity</th><th>Service</th><th>Started</th></tr></thead>
              <tbody>{list.data.map((incident) => (
                <tr key={incident.id}>
                  <td><Link className="table-link" to={'/incidents/' + incident.id}>
                    <span className="eyebrow mono">{incident.public_ref}</span>{incident.title}
                  </Link></td>
                  <td><StatusPill status={incident.status} /></td>
                  <td><SeverityPill severity={incident.severity} /></td>
                  <td className="mono">{incident.service}</td>
                  <td><time dateTime={incident.started_at}>{localDate(incident.started_at)}</time></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </section>
      {creating && <IncidentEditor close={() => setCreating(false)} saved={open} />}
    </div>
  );
}
