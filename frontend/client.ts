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
type GraphPath = {
  reason: string;
  query_clause: string;
  steps: { from: string; to: string; relation: string; forward: boolean; memory_id: string;
    version: number; source_message_id: string | null }[];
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
  graph_paths?: GraphPath[];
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
  graph?: { status: "used" | "unavailable" | "skipped" | "no_matches"; queries: number;
    evidence_count: number; elapsed_ms: number; pending_jobs?: number };
};
export type ChatReply = {
  conversation_id: string;
  message_id: string;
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

export type Conversation = { id: string; title: string; created: string; updated: string };
export type Message = { id: string; role: "user" | "assistant"; content: string; created: string };
export type ConversationDetail = Conversation & { messages: Message[] };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", data?: unknown): Promise<T> {
  const response = await fetch("/api/v1/" + path, {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      ...(data !== undefined && { "Content-Type": "application/json" }),
      ...(method !== "GET" && { "X-ContextForge-CSRF": "1" }),
    },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}).`);
  }
  if (body === null) throw new Error("The backend returned an invalid response.");
  return body;
}

export async function listConversations() {
  const conversations: Conversation[] = [];
  const limit = 100;
  for (let offset = 0; ; offset += limit) {
    const page = await api<Conversation[]>(`conversations?limit=${limit}&offset=${offset}`);
    conversations.push(...page);
    if (page.length < limit) return conversations;
  }
}

export async function readConversation(id: string) {
  const path = "conversations/" + encodeURIComponent(id);
  const result = await api<ConversationDetail>(path);
  const limit = 100;
  for (let offset = limit; result.messages.length === offset; offset += limit) {
    const page = await api<ConversationDetail>(`${path}?limit=${limit}&offset=${offset}`);
    result.messages.push(...page.messages);
  }
  return result;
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
