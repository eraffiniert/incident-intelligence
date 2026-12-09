export const STATUSES = [
  'DETECTED', 'TRIAGED', 'INVESTIGATING', 'MITIGATING', 'MONITORING', 'RESOLVED', 'REVIEW', 'CLOSED',
] as const;
export const SEVERITIES = ['UNKNOWN', 'SEV1', 'SEV2', 'SEV3', 'SEV4'] as const;
export const EVIDENCE_TYPES = [
  'alert', 'metric', 'deployment', 'log', 'statement', 'config', 'recovery', 'note',
] as const;

export type Status = typeof STATUSES[number];
export type Severity = typeof SEVERITIES[number];
export type EvidenceType = typeof EVIDENCE_TYPES[number];

export interface Impact {
  assessment: 'unknown' | 'preliminary' | 'confirmed';
  summary: string;
  region: string;
  source: string;
  affected_users: number | null;
  affected_transactions: number | null;
}

export interface Incident {
  id: string;
  public_ref: string;
  title: string;
  service: string;
  description: string;
  severity: Severity;
  status: Status;
  impact: Impact;
  started_at: string;
  resolved_at: string | null;
  updated_at: string;
  version: number;
  scenario_slug: string | null;
  scenario_step: number | null;
  archived_at: string | null;
  allowed_transitions: Status[];
}

export interface EvidenceRef {
  id: string;
  public_ref: string;
  type: EvidenceType;
  source: string;
  summary: string;
  occurred_at: string;
}

export interface Evidence extends EvidenceRef {
  service: string;
  recorded_at: string;
  created_by: string;
  sha256: string;
  released_step: number | null;
  supersedes_id: string | null;
}

export interface EvidenceOriginal extends Evidence {
  content: string;
}

export interface TimelineEvent {
  id: string;
  type: string;
  actor: string;
  source: string;
  description: string;
  occurred_at: string;
  recorded_at: string;
  evidence_id: string | null;
}

type Role = 'diagnostic' | 'coordination';
export type RunStatus =
  | 'queued' | 'running' | 'completed' | 'partial' | 'failed'
  | 'cancelled' | 'interrupted' | 'budget_exceeded';

export interface Run {
  id: string;
  snapshot_id: string;
  incident_version: number;
  provider: 'mock';
  model: string;
  prompt_version: string;
  status: RunStatus;
  active_role: Role | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  error_code: string | null;
  stale: boolean;
}

export interface Hypothesis {
  title: string;
  rationale: string;
  status: 'open' | 'supported' | 'contradicted';
  confidence: 'low' | 'medium' | 'high';
  supporting_evidence_ids: string[];
  contradicting_evidence_ids: string[];
  missing_evidence: string[];
  next_test: string;
}

interface DiagnosticOutput {
  hypotheses: Hypothesis[];
  evidence_gaps: string[];
}

interface CoordinationOutput {
  proposed_actions: { title: string; description: string; priority: string; evidence_ids: string[] }[];
  open_decisions: string[];
}

type AgentResult = {
  status: 'completed' | 'failed';
  duration_ms: number;
  error_code: string | null;
} & (
  | { role: 'diagnostic'; output: DiagnosticOutput | null }
  | { role: 'coordination'; output: CoordinationOutput | null }
);

export interface RunDetail extends Run {
  snapshot: { id: string; sha256: string; created_at: string; evidence: EvidenceRef[] };
  agents: AgentResult[];
  trace: {
    id: number;
    role: Role;
    name: string;
    args: Record<string, unknown>;
    evidence_ids: string[];
    status: 'completed' | 'rejected';
    error_code: string | null;
    duration_ms: number;
  }[];
}

export interface Scenario {
  slug: string;
  title: string;
  description: string;
  steps: { title: string; minute: number }[];
}

export interface PublicConfig {
  mode: 'mock';
  model: string;
  live_ready: boolean;
  max_run_seconds: number;
  max_tool_calls_per_run: number;
  max_evidence: number;
}

interface ErrorDetail { field: string; message: string }

export class ApiError extends Error {
  readonly code: string;
  readonly details: ErrorDetail[];

  constructor(message: string, code: string, details: ErrorDetail[] = []) {
    super(message);
    this.code = code;
    this.details = details;
  }
}

export async function api<T>(path: string, request?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api/v1' + path, request);
  } catch (error) {
    if (request?.signal?.aborted) throw error;
    throw new ApiError('The local API is unreachable. Start it and try again.', 'offline');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(
      body?.message ?? 'The local API did not accept the request.',
      body?.code ?? 'unavailable',
      body?.details ?? [],
    );
  }
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new ApiError('The local API returned an unexpected response.', 'unavailable');
  }
  return response.json() as Promise<T>;
}

export function write<T>(path: string, method: 'POST' | 'PATCH', body: unknown, key?: string) {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (key) headers['Idempotency-Key'] = key;
  return api<T>(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
}

interface Page<T> { items: T[]; next_cursor: number | null }

export async function pages<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  let cursor: number | null = 0;
  const items: T[] = [];
  while (cursor !== null) {
    const separator = path.includes('?') ? '&' : '?';
    const page: Page<T> = await api(path + separator + 'limit=100&cursor=' + cursor, { signal });
    items.push(...page.items);
    cursor = page.next_cursor;
  }
  return items;
}

export function isActive(run: Run) {
  return run.status === 'queued' || run.status === 'running';
}

export function shortId(id: string) {
  return id.slice(0, 8);
}
