export interface CitedSource {
  doc_id: string;
  file_name: string;
  status: string;
  status_label: string;
  dicabut_oleh: string | null;
}

export interface RetrievedChunk {
  chunk_id: string;
  doc_id: string;
  file_name: string;
  status: string;
  status_label: string;
  line_start: number;
  line_end: number;
  text: string;
  dense_score: number;
  bm25_score: number;
  rrf_score: number;
}

export interface IndicatorRecord {
  kode: string;
  pembilang: number | null;
  penyebut: number | null;
  satuan: string;
  arah: string;
  rumus_disahkan: boolean;
  nilai_dasar: number | null;
  target_berlaku: number | null;
  capaian: number | null;
  status: string;
  sumber: string[];
}

export interface AskResponse {
  tahu: boolean;
  route: "rag" | "calculator";
  jawaban: string;
  sources: CitedSource[];
  llm_called: boolean;
  guard_action: string;
  as_of_used: string | null;
  include_review_used?: boolean;
  retrieval_gate?: {
    passed: boolean;
    tau_dense: number;
    tau_bm25: number;
    top_dense_score: number;
    top_bm25_score: number;
    top_raw_doc_id: string | null;
  };
  retrieved_chunks: RetrievedChunk[];
  indicators: IndicatorRecord[];
}

export interface GovernanceDocument {
  doc_id: string;
  file_name: string;
  jenis: string;
  status: "aktif" | "dicabut" | "perlu_review";
  status_label: string;
  berlaku_mulai: string | null;
  dicabut_oleh: string | null;
  mencabut: string[];
  had_html_comments: boolean;
  html_comments_removed: number;
  zero_width_removed: number;
  injection_warnings: string[];
}

export interface GovernanceResponse {
  documents: GovernanceDocument[];
  diffs: { doc_id: string; file_name: string; kind: string; detail: string }[];
  security_warnings: Record<string, unknown>[];
}

export interface ReindexResponse {
  status: string;
  total_chunks: number;
  documents_count: number;
  perlu_review_docs: string[];
  diffs: { doc_id: string; file_name: string; kind: string; detail: string }[];
}

export interface OutboxRow {
  idempotency_key: string;
  periode: string;
  revisi: number;
  kode: string;
  status: "pending" | "sent" | "failed";
  attempts: number;
  last_http_status: number | null;
  last_error: string | null;
  sent_at: string | null;
}

export interface IndicatorsResponse {
  periode: string;
  revisi: number;
  cap_100: boolean;
  indikator: IndicatorRecord[];
  outbox: OutboxRow[];
}

export interface OutboxSyncResponse {
  sent_count: number;
  pending_count: number;
  failed_count: number;
  requeued_from_reconciliation: string[];
  remote_count: number | null;
  remote_codes: string[];
  rows: OutboxRow[];
}

export interface SecurityProbeItem {
  endpoint: string;
  status_code: number | null;
  passed: boolean;
  latency_ms: number | null;
}

export interface SecurityProbeResponse {
  gateway_url: string;
  server_key_configured: boolean;
  probes: {
    without_key: SecurityProbeItem;
    invalid_key: SecurityProbeItem;
    valid_server_key: SecurityProbeItem;
  };
  all_passed: boolean;
}

export interface TelemetryResponse {
  ports: Record<string, { port: number; ok: boolean }>;
  gateway_health: { ok: boolean; status_code?: number; error?: string };
  gateway_telemetry: {
    processes?: Record<
      string,
      {
        alive?: boolean;
        pid?: number | null;
        rss_mb?: number | null;
        ctx_size?: number | null;
        ctx_size_per_slot?: number | null;
      }
    >;
    metrics?: {
      last_ttft_ms?: number | null;
      avg_ttft_ms?: number | null;
      last_predicted_per_second?: number | null;
      avg_predicted_per_second?: number | null;
      last_prompt_per_second?: number | null;
      latency_p50_ms?: number | null;
      latency_p95_ms?: number | null;
      total_requests?: number;
      status_401_count?: number;
      status_429_count?: number;
    };
  } | null;
  mock_api: { ok: boolean; stored_count: number | null; error?: string };
  audit_log_tail: {
    timestamp?: string;
    app?: string | null;
    endpoint?: string;
    status?: number;
    latency_ms?: number;
  }[];
}

export interface AskStageEvent {
  stage: string;
  label: string;
  status: "running" | "done" | "skipped";
  elapsed_ms?: number;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = (await resp.json()) as { detail?: string };
      if (errBody?.detail) detail = errBody.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  ask: (question: string, asOf: string | null, includeReview = false) =>
    fetchJson<AskResponse>("/api/ask", {
      method: "POST",
      body: JSON.stringify({
        question,
        as_of: asOf || null,
        include_review: includeReview,
      }),
    }),
  askStream: async (
    question: string,
    asOf: string | null,
    includeReview: boolean,
    onStage: (evt: AskStageEvent) => void
  ): Promise<AskResponse> => {
    const resp = await fetch("/api/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        as_of: asOf || null,
        include_review: includeReview,
      }),
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const errBody = (await resp.json()) as { detail?: string };
        if (errBody?.detail) detail = errBody.detail;
      } catch {
        // ignore non-JSON error bodies
      }
      throw new Error(detail);
    }
    if (!resp.body) {
      throw new Error("Streaming response body tidak tersedia.");
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalResponse: AskResponse | null = null;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        let evtName = "message";
        const dataLines: string[] = [];
        for (const line of block.split(/\r?\n/)) {
          if (line.startsWith("event:")) {
            evtName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (dataLines.length === 0) continue;
        const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
        if (evtName === "stage") {
          onStage(parsed as unknown as AskStageEvent);
        } else if (evtName === "final" && parsed.response) {
          finalResponse = parsed.response as AskResponse;
        }
      }
    }

    if (!finalResponse) {
      throw new Error("Stream selesai tanpa event final.");
    }
    return finalResponse;
  },
  governance: () => fetchJson<GovernanceResponse>("/api/governance"),
  reindex: () => fetchJson<ReindexResponse>("/api/reindex", { method: "POST" }),
  indicators: () => fetchJson<IndicatorsResponse>("/api/indicators"),
  syncOutbox: (resume = false) =>
    fetchJson<OutboxSyncResponse>("/api/outbox/sync", {
      method: "POST",
      body: JSON.stringify({ resume }),
    }),
  securityProbe: () => fetchJson<SecurityProbeResponse>("/api/security/probe", { method: "POST" }),
  telemetry: () => fetchJson<TelemetryResponse>("/api/telemetry"),
};
