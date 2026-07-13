const BASE = '/api';

export async function cleanupTasks() {
  const res = await fetch(`${BASE}/tasks/cleanup`, { method: 'POST' });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<{ removed: number }>;
}

export async function uploadFile(file: File, customFilename: string, codeBase: string) {
  const form = new FormData();
  form.append('file', file);
  form.append('custom_filename', customFilename);
  form.append('code_base', codeBase);
  const res = await fetch(`${BASE}/upload`, { method: 'POST', body: form });
  if (res.status === 429) {
    // Auto-cleanup finished tasks and retry once
    await cleanupTasks();
    const retry = await fetch(`${BASE}/upload`, { method: 'POST', body: form });
    if (!retry.ok) throw new Error(await retry.text());
    return retry.json();
  }
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function startTask(taskId: string, preRunInstruction?: string, customFilename?: string) {
  const res = await fetch(`${BASE}/start/${taskId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      pre_run_instruction: preRunInstruction || null,
      custom_filename: customFilename || null,
    }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function cancelTask(taskId: string) {
  const res = await fetch(`${BASE}/cancel/${taskId}`, { method: 'POST' });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function deleteTask(taskId: string) {
  const res = await fetch(`${BASE}/tasks/${taskId}`, { method: 'DELETE' });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function getStatus(taskId: string, logFrom = 0) {
  const res = await fetch(`${BASE}/status/${taskId}?log_from=${logFrom}`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function listTasks(): Promise<any[]> {
  const res = await fetch(`${BASE}/tasks`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export function getDownloadUrl(taskId: string) {
  return `${BASE}/download/${taskId}`;
}

export function getDownloadVersionUrl(taskId: string, version: number) {
  return `${BASE}/download/${taskId}/v/${version}`;
}

export async function previewFile(taskId: string, version = 0) {
  const res = await fetch(`${BASE}/preview/${taskId}?version=${version}`);
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<{ headers: string[]; rows: Record<string, string>[]; version: number; filename?: string }>;
}

export async function getTaskVersions(taskId: string) {
  const res = await fetch(`${BASE}/followup/context/${taskId}`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export function getStreamUrl(taskId: string) {
  return `${BASE}/stream/${taskId}`;
}

// Follow-up endpoints
export async function followupChat(sessionId: string, message: string, taskId?: string) {
  const res = await fetch(`${BASE}/followup/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, message, task_id: taskId }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function followupExecute(sessionId: string, skillName: string, params: Record<string, unknown>) {
  const res = await fetch(`${BASE}/followup/execute`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, skill: skillName, params }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function getFollowupContext(sessionId: string) {
  const res = await fetch(`${BASE}/followup/context?session_id=${sessionId}`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function approvePlan(sessionId: string, planId: string, approved: boolean) {
  const res = await fetch(`${BASE}/followup/plan/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, plan_id: planId, approved }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function healthCheck() {
  const res = await fetch(`${BASE}/health`);
  return res.json();
}
