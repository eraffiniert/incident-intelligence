import { useEffect, useId, useRef, type ReactNode } from 'react';
import { ApiError, type RunStatus, type Severity, type Status } from '../lib/api';

export function label(value: string) {
  return value ? value[0]!.toUpperCase() + value.slice(1).toLowerCase().replaceAll('_', ' ') : '';
}

export function clock(value: string) {
  return new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', hour12: false }).format(
    new Date(value),
  );
}

export function localDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(value),
  );
}

export function localInput(value = new Date().toISOString()) {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

export function Pill({ children, tone = 'neutral' }: {
  children: ReactNode;
  tone?: 'neutral' | 'copper' | 'critical' | 'success' | 'info';
}) {
  return <span className={'pill pill-' + tone}><span className="pill-dot" aria-hidden="true" />{children}</span>;
}

export function SeverityPill({ severity }: { severity: Severity }) {
  const tone = severity === 'SEV1' ? 'critical' : severity === 'SEV2' ? 'copper' : 'neutral';
  return <Pill tone={tone}>{severity === 'UNKNOWN' ? 'Severity unknown' : severity}</Pill>;
}

export function StatusPill({ status }: { status: Status | RunStatus }) {
  const value = status.toLowerCase();
  const tone =
    ['completed', 'resolved', 'closed'].includes(value) ? 'success'
      : ['failed', 'budget_exceeded', 'interrupted'].includes(value) ? 'critical'
      : ['running', 'partial', 'investigating', 'mitigating'].includes(value) ? 'copper'
      : value === 'monitoring' ? 'info' : 'neutral';
  return <Pill tone={tone}>{label(status)}</Pill>;
}

export function ErrorNotice({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  const details = error instanceof ApiError ? error.details : [];
  return (
    <div className="notice notice-error" role="alert">
      <div>
        <strong>{error instanceof Error ? error.message : 'Something went wrong.'}</strong>
        {details.length > 0 && (
          <ul>{details.map((detail, index) => (
            <li key={index}>{detail.field.replace(/^body\.?/, '').replaceAll('_', ' ')} {detail.message}</li>
          ))}</ul>
        )}
      </div>
      {retry && <button className="button button-small" onClick={retry}>Retry</button>}
    </div>
  );
}

export function Loading({ text = 'Loading workspace…' }: { text?: string }) {
  return <p className="loading mute" role="status"><span className="spinner" aria-hidden="true" />{text}</p>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-mark" aria-hidden="true" />
      <strong>{title}</strong>
      {children && <div className="mute">{children}</div>}
    </div>
  );
}

export function Dialog({
  title, meta, drawer = false, close, children,
}: {
  title: string;
  meta?: ReactNode;
  drawer?: boolean;
  close: () => void;
  children: ReactNode;
}) {
  const id = useId();
  const node = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = node.current;
    const opener = document.activeElement;
    dialog?.showModal();
    return () => {
      dialog?.close();
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, []);

  return (
    <dialog
      ref={node}
      className={drawer ? 'dialog drawer' : 'dialog'}
      aria-labelledby={id}
      onCancel={(event) => { event.preventDefault(); close(); }}
    >
      <div className="dialog-heading">
        <div>{meta}<h2 id={id}>{title}</h2></div>
        <button className="icon-button" aria-label="Close dialog" onClick={close}>×</button>
      </div>
      <div className="dialog-body">{children}</div>
    </dialog>
  );
}
