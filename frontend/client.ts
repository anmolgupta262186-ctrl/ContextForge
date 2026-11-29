export const memoryKinds = ["fact", "project", "preference", "episode"] as const;
export type MemoryKind = (typeof memoryKinds)[number];

export type Memory = {
  id: string;
  content: string;
  kind: MemoryKind;
  importance: number;
  status: string;
  updated: string;
  version: number;
  source: string | null;
  subject: string;
  attribute: string;
};
export type Revision = {
  snapshot: Memory;
  reason: string;
  created: string;
};
export type Candidate = Memory & {
  reason: string;
  score: number;
  relevance?: number;
  recency?: number;
  frequency_score?: number;
  cosine?: number | null;
  bm25?: number | null;
  rrf?: number;
};
export type Trace = {
  candidates: Candidate[];
  selected: string[];
  memory_tokens: number;
  budget: number;
  input_tokens: number;
  output_reserve: number;
  limit: number;
  count_method: string;
  pending_index_jobs?: number;
};
export type ChatReply = {
  conversation_id: string;
  answer: string;
  trace: Trace | null;
  warnings: string[];
  metrics: {
    elapsed_seconds: number;
    generation?: { input_tokens?: number; output_tokens?: number } | null;
  };
};
export type BenchmarkResult = {
  suite?: string;
  record_count?: number;
  retrieval_p50?: number;
  retrieval_p95?: number;
  elapsed_seconds?: number;
  failures?: number;
  model?: string;
  rows?: Record<string, unknown>[];
  detail?: string;
};
export type Run = {
  id: string;
  status: string;
  created: string | null;
  result: BenchmarkResult | null;
};
export type Health = { storage: string; provider: string; configured_model: string };
export type Settings = { model: string; provider: string };

export function workspaceToken() {
  return sessionStorage.getItem("workspace") || "";
}

export async function api<T>(path: string, method = "GET", data?: unknown, token = workspaceToken()): Promise<T> {
  const response = await fetch("/api/v1/" + path, {
    method,
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}).`);
  }
  if (body === null) throw new Error("The backend returned an invalid response.");
  return body;
}

export async function listMemories() {
  const memories: Memory[] = [];
  const limit = 200;
  for (let offset = 0; ; offset += limit) {
    const page = await api<Memory[]>(`memories?limit=${limit}&offset=${offset}`);
    memories.push(...page);
    if (page.length < limit) return memories;
  }
}
