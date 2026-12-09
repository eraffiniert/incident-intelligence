import { useMutation, useQuery } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import {
  api, EVIDENCE_TYPES, SEVERITIES, write,
  type Evidence, type EvidenceOriginal, type Incident, type Status,
} from '../lib/api';
import { Dialog, ErrorNotice, label, Loading, localDate, localInput, Pill } from '../components/ui';

type Finish = () => void;
const pathFor = (incident: Incident) => '/incidents/' + incident.id;
const value = (form: FormData, key: string) => String(form.get(key) ?? '');
const numberOrNull = (form: FormData, key: string) => value(form, key) ? Number(value(form, key)) : null;
const timestamp = (form: FormData, key: string) => new Date(value(form, key)).toISOString();

function EditForm<T>({ children, save, done, close, action, danger = false }: {
  children: ReactNode;
  save: (form: FormData) => Promise<T>;
  done: (result: T) => void;
  close: () => void;
  action: string;
  danger?: boolean;
}) {
  const mutation = useMutation({ mutationFn: save, onSuccess: done });
  return (
    <form className="editor" onSubmit={(event) => {
      event.preventDefault();
      mutation.mutate(new FormData(event.currentTarget));
    }}>
      <fieldset disabled={mutation.isPending}>{children}</fieldset>
      <ErrorNotice error={mutation.error} />
      <div className="dialog-actions">
        <button type="button" className="button" onClick={close}>Cancel</button>
        <button className={'button ' + (danger ? 'button-danger' : 'button-primary')} disabled={mutation.isPending}>
          {mutation.isPending ? 'Saving…' : action}
        </button>
      </div>
    </form>
  );
}

export function IncidentEditor({ incident, close, saved }: {
  incident?: Incident;
  close: Finish;
  saved: (incident: Incident) => void;
}) {
  const initialTime = localInput(incident?.started_at);
  return (
    <Dialog title={incident ? 'Edit incident' : 'New incident'} close={close}>
      <EditForm
        action={incident ? 'Save changes' : 'Create incident'}
        close={close}
        done={saved}
        save={(form) => {
          const fields = {
            title: value(form, 'title'), service: value(form, 'service'),
            description: value(form, 'description'), severity: value(form, 'severity'),
            started_at: incident && value(form, 'started_at') === initialTime
              ? incident.started_at : timestamp(form, 'started_at'),
            impact: {
              assessment: value(form, 'assessment'), summary: value(form, 'summary'),
              source: value(form, 'source'), region: value(form, 'region'),
              affected_users: numberOrNull(form, 'affected_users'),
              affected_transactions: numberOrNull(form, 'affected_transactions'),
            },
          };
          return incident
            ? write<Incident>(pathFor(incident), 'PATCH', { ...fields, expected_version: incident.version })
            : write<Incident>('/incidents', 'POST', fields);
        }}
      >
        <label>Incident title<input name="title" required maxLength={120} defaultValue={incident?.title} /></label>
        <div className="form-grid">
          <label>Service<input name="service" required maxLength={120} defaultValue={incident?.service} /></label>
          <label>Severity<select name="severity" defaultValue={incident?.severity ?? 'UNKNOWN'}>
            {SEVERITIES.map((option) => <option key={option} value={option}>{option === 'UNKNOWN' ? 'Unknown' : option}</option>)}
          </select></label>
        </div>
        <label>Started at (local time)<input type="datetime-local" name="started_at" required defaultValue={initialTime} /></label>
        <label>Description<textarea name="description" rows={2} maxLength={4000} defaultValue={incident?.description} /></label>
        <details className="form-details" open={Boolean(incident?.impact.summary) || undefined}>
          <summary>Impact assessment</summary>
          <div className="form-grid">
            <label>Assessment<select name="assessment" defaultValue={incident?.impact.assessment ?? 'unknown'}>
              <option value="unknown">Unknown</option><option value="preliminary">Preliminary</option>
              <option value="confirmed">Confirmed</option>
            </select></label>
            <label>Region<input name="region" maxLength={120} defaultValue={incident?.impact.region} /></label>
            <label>Estimated users<input type="number" min={0} step={1} name="affected_users" defaultValue={incident?.impact.affected_users ?? ''} /></label>
            <label>Estimated transactions<input type="number" min={0} step={1} name="affected_transactions" defaultValue={incident?.impact.affected_transactions ?? ''} /></label>
          </div>
          <label>Impact description<textarea name="summary" rows={2} maxLength={1000} defaultValue={incident?.impact.summary} /></label>
          <label>Impact source<input name="source" maxLength={120} defaultValue={incident?.impact.source} /></label>
        </details>
      </EditForm>
    </Dialog>
  );
}

export function StatusEditor({ incident, evidence, close, done }: {
  incident: Incident; evidence: Evidence[]; close: Finish; done: Finish;
}) {
  const [next, setNext] = useState<Status>(incident.allowed_transitions[0] ?? incident.status);
  const recovery = next === 'RESOLVED';
  return (
    <Dialog title="Update incident status" close={close}>
      <p className="mute">Current status: {label(incident.status)}. Your decision is recorded in the timeline.</p>
      <EditForm action="Confirm status change" close={close} done={done} save={(form) => write(
        pathFor(incident) + '/transitions', 'POST', {
          expected_version: incident.version, from_status: incident.status,
          to_status: next, reason: value(form, 'reason'),
          evidence_ids: value(form, 'evidence_id') ? [value(form, 'evidence_id')] : [],
        },
      )}>
        <label>New status<select value={next} onChange={(event) => setNext(event.target.value as Status)}>
          {incident.allowed_transitions.map((status) => <option key={status} value={status}>{label(status)}</option>)}
        </select></label>
        <label>Reason<textarea name="reason" required maxLength={1000} rows={3} /></label>
        <EvidenceSelect evidence={recovery ? evidence.filter((item) => item.type === 'recovery') : evidence}
          required={recovery} title={recovery ? 'Recovery evidence' : 'Supporting evidence'} />
        {recovery && !evidence.some((item) => item.type === 'recovery') && (
          <p className="notice">Record an observation of sustained recovery before resolving this incident.</p>
        )}
      </EditForm>
    </Dialog>
  );
}

export function ArchiveEditor({ incident, close, done }: {
  incident: Incident; close: Finish; done: Finish;
}) {
  return (
    <Dialog title="Archive incident" close={close}>
      <p className="mute">Archived incidents can be opened from the incident list and are read-only.</p>
      <EditForm action="Archive incident" danger close={close} done={done} save={(form) => write(
        pathFor(incident) + '/archive', 'POST', { expected_version: incident.version, reason: value(form, 'reason') },
      )}>
        <label>Reason<textarea name="reason" required rows={3} maxLength={1000} /></label>
      </EditForm>
    </Dialog>
  );
}

function EvidenceSelect({ evidence, title, required = false, name = 'evidence_id' }: {
  evidence: Evidence[]; title: string; required?: boolean; name?: string;
}) {
  return (
    <label>{title}<select name={name} defaultValue="" required={required}>
      <option value="">{required ? 'Select an item' : 'None'}</option>
      {evidence.map((item) => <option key={item.id} value={item.id}>{item.public_ref} · {item.summary}</option>)}
    </select></label>
  );
}

export function EvidenceEditor({ incident, evidence, close, done }: {
  incident: Incident; evidence: Evidence[]; close: Finish; done: Finish;
}) {
  return (
    <Dialog title="Add evidence" close={close}>
      <EditForm action="Save evidence" close={close} done={done} save={(form) => write(
        pathFor(incident) + '/evidence', 'POST', {
          expected_version: incident.version, type: value(form, 'type'), service: value(form, 'service'),
          source: value(form, 'source'), summary: value(form, 'summary'), content: value(form, 'content'),
          occurred_at: timestamp(form, 'occurred_at'), supersedes_id: value(form, 'supersedes_id') || null,
        },
      )}>
        <label>Summary<input name="summary" required maxLength={240} /></label>
        <div className="form-grid">
          <label>Type<select name="type" defaultValue="note">
            {EVIDENCE_TYPES.map((kind) => <option key={kind} value={kind}>{label(kind)}</option>)}
          </select></label>
          <label>Service<input name="service" required maxLength={120} defaultValue={incident.service} /></label>
          <label>Source<input name="source" required maxLength={120} /></label>
          <label>Occurred at (local time)<input name="occurred_at" type="datetime-local" required defaultValue={localInput()} /></label>
        </div>
        <label>Original content<textarea name="content" required rows={5} maxLength={16384} /></label>
        <EvidenceSelect title="Supersedes" name="supersedes_id" evidence={evidence} />
      </EditForm>
    </Dialog>
  );
}

export function ImportEditor({ incident, close, done }: { incident: Incident; close: Finish; done: Finish }) {
  return (
    <Dialog title="Import evidence" close={close}>
      <p className="mute">Paste a JSON array with type, service, source, summary, content and occurred_at for each item.</p>
      <EditForm action="Import evidence" close={close} done={done} save={(form) => {
        let items: unknown;
        try { items = JSON.parse(value(form, 'json')); }
        catch { throw new Error('Enter valid JSON before importing.'); }
        if (!Array.isArray(items)) throw new Error('Evidence must be a JSON array.');
        return write(pathFor(incident) + '/evidence/import', 'POST', { items, expected_version: incident.version });
      }}>
        <label>Evidence JSON<textarea name="json" className="mono" rows={9} required maxLength={1_048_576}
          placeholder={'[\n  { "type": "note", "service": "checkout-api", … }\n]'} /></label>
      </EditForm>
    </Dialog>
  );
}

export function TimelineEditor({ incident, evidence, close, done }: {
  incident: Incident; evidence: Evidence[]; close: Finish; done: Finish;
}) {
  return (
    <Dialog title="Add timeline event" close={close}>
      <EditForm action="Save event" close={close} done={done} save={(form) => write(
        pathFor(incident) + '/timeline', 'POST', {
          type: value(form, 'type'), description: value(form, 'description'),
          source: value(form, 'source'), occurred_at: timestamp(form, 'occurred_at'),
          expected_version: incident.version, evidence_id: value(form, 'evidence_id') || null,
        },
      )}>
        <div className="form-grid">
          <label>Type<select name="type"><option value="observation">Observation</option>
            <option value="decision">Decision</option><option value="handoff">Handoff</option></select></label>
          <label>Occurred at (local time)<input name="occurred_at" type="datetime-local" required defaultValue={localInput()} /></label>
        </div>
        <label>Source<input name="source" required maxLength={120} /></label>
        <label>Description<textarea name="description" rows={3} required maxLength={1000} /></label>
        <EvidenceSelect evidence={evidence} title="Linked evidence" />
      </EditForm>
    </Dialog>
  );
}

export function EvidenceDrawer({ incidentId, evidenceId, close, open, known }: {
  incidentId: string; evidenceId: string; close: Finish;
  open: (id: string) => void; known: Evidence[];
}) {
  const evidence = useQuery({
    queryKey: ['incident', incidentId, 'evidence', evidenceId],
    queryFn: ({ signal }) => api<EvidenceOriginal>('/incidents/' + incidentId + '/evidence/' + evidenceId, { signal }),
  });
  const data = evidence.data;
  return (
    <Dialog title={data?.public_ref ?? 'Evidence inspector'} meta={<p className="eyebrow">Evidence inspector</p>} close={close} drawer>
      {evidence.isPending && <Loading text="Opening evidence…" />}
      <ErrorNotice error={evidence.error} retry={() => void evidence.refetch()} />
      {data && <>
        <Pill>{label(data.type)}</Pill>
        <p className="drawer-title">{data.summary}</p>
        <dl className="details">
          <dt>Service</dt><dd className="mono">{data.service}</dd>
          <dt>Source</dt><dd>{data.source}</dd>
          <dt>Occurred</dt><dd><time dateTime={data.occurred_at}>{localDate(data.occurred_at)}</time></dd>
          <dt>Recorded</dt><dd><time dateTime={data.recorded_at}>{localDate(data.recorded_at)}</time> · {data.created_by}</dd>
        </dl>
        <h3>Original content</h3>
        <pre className="evidence-original">{data.content}</pre>
        {data.supersedes_id && <button className="ref" onClick={() => open(data.supersedes_id!)}>
          Supersedes {known.find((item) => item.id === data.supersedes_id)?.public_ref ?? 'earlier evidence'}
        </button>}
        <details className="hash-details">
          <summary>Provenance</summary>
          <dl className="details"><dt>Evidence ID</dt><dd className="mono break">{data.id}</dd>
            <dt>SHA-256</dt><dd className="mono break">{data.sha256}</dd></dl>
        </details>
      </>}
    </Dialog>
  );
}
