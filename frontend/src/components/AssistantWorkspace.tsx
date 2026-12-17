import { useState } from "react";
import { api, type AskResponse, type GovernanceResponse } from "@/lib/api";
import { Button, Sheet, StatusChip } from "@/components/ui/primitives";
import {
  IconCalendar,
  IconCheckCircle2,
  IconChevronDown,
  IconChevronRight,
  IconFileText,
  IconFileWarning,
  IconRefreshCw,
  IconSend,
  IconShieldX,
} from "@/components/icons/LucideIcons";

const QUICK_QUESTIONS = [
  "Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?",
  "Kapan batas waktu pengumpulan bukti indikator menurut memo koordinasi?",
  "Berapa capaian indikator I1 dan I2 berdasarkan data indikator.csv saat ini?",
  "Berapa anggaran belanja modal dinas pekerjaan umum tahun 2026?",
];

interface Props {
  governance: GovernanceResponse | null;
  onRefreshGovernance: () => Promise<void>;
}

export function AssistantWorkspace({ governance, onRefreshGovernance }: Props) {
  const [question, setQuestion] = useState(QUICK_QUESTIONS[0]);
  const [asOf, setAsOf] = useState("2026-06-01");
  const [loadingAsk, setLoadingAsk] = useState(false);
  const [loadingReindex, setLoadingReindex] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  const [reindexNote, setReindexNote] = useState<string | null>(null);
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [expandedChunkId, setExpandedChunkId] = useState<string | null>(null);

  async function handleAsk(e?: React.FormEvent) {
    if (e) e.preventDefault();
    const clean = question.trim();
    if (!clean) {
      setAskError("Masukkan pertanyaan terlebih dahulu sebelum mengirim.");
      return;
    }
    setAskError(null);
    setLoadingAsk(true);
    try {
      const res = await api.ask(clean, asOf.trim() || null);
      setAnswer(res);
      setExpandedChunkId(res.retrieved_chunks[0]?.chunk_id ?? null);
    } catch (err) {
      setAskError(err instanceof Error ? err.message : "Gagal memproses pertanyaan.");
    } finally {
      setLoadingAsk(false);
    }
  }

  async function handleReindex() {
    setLoadingReindex(true);
    setReindexNote(null);
    try {
      const res = await api.reindex();
      setReindexNote(
        `Re-index selesai: ${res.total_chunks} chunk dari ${res.documents_count} dokumen.` +
          (res.perlu_review_docs.length > 0
            ? ` Perlu review: ${res.perlu_review_docs.join(", ")}.`
            : "")
      );
      await onRefreshGovernance();
    } catch (err) {
      setReindexNote(err instanceof Error ? err.message : "Gagal melakukan re-index.");
    } finally {
      setLoadingReindex(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-[-0.02em] text-[#09090B]">
            Asisten &amp; Governance Dokumen
          </h1>
          <p className="mt-1 text-sm text-[#57534E]">
            Tanya-jawab berbasis pedoman aktif dengan sitasi terverifikasi, filter tanggal berlaku,
            serta rute deterministik untuk angka indikator.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        {/* Left column: Query Form + Grounded Answer */}
        <div className="space-y-4">
          <Sheet>
            <form onSubmit={handleAsk} className="divide-y divide-[#E7E5E4]">
              <div className="p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <label
                    htmlFor="question-input"
                    className="text-[15px] font-semibold tracking-[-0.01em] text-[#09090B]"
                  >
                    Pertanyaan Kebijakan atau Indikator
                  </label>
                  <div className="flex items-center gap-2">
                    <label
                      htmlFor="as-of-input"
                      className="inline-flex items-center gap-1.5 text-xs font-medium text-[#57534E]"
                    >
                      <IconCalendar className="h-3.5 w-3.5 text-[#78716C]" />
                      <span>Berlaku per (as-of)</span>
                    </label>
                    <input
                      id="as-of-input"
                      type="date"
                      value={asOf}
                      onChange={(e) => setAsOf(e.target.value)}
                      className="h-8 rounded-[6px] border border-[#D6D3D1] bg-white px-2.5 text-xs tabular-nums-ledger text-[#09090B] focus:border-[#0F766E] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/20"
                    />
                  </div>
                </div>

                <textarea
                  id="question-input"
                  rows={3}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Contoh: Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?"
                  className="w-full rounded-[6px] border border-[#D6D3D1] bg-white px-3 py-2.5 text-sm text-[#09090B] placeholder:text-[#78716C] focus:border-[#0F766E] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/15"
                />

                {askError && (
                  <p className="text-xs font-medium text-[#BE123C]" role="alert">
                    {askError}
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap gap-1.5">
                    {QUICK_QUESTIONS.map((q, idx) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => setQuestion(q)}
                        className="rounded-[4px] border border-[#E7E5E4] bg-[#F5F5F4] px-2 py-1 text-xs text-[#57534E] transition-colors hover:border-[#D6D3D1] hover:text-[#09090B] cursor-pointer"
                      >
                        Contoh {idx + 1}
                      </button>
                    ))}
                  </div>
                  <Button type="submit" disabled={loadingAsk}>
                    <IconSend className="h-4 w-4" />
                    <span>{loadingAsk ? "Memproses..." : "Tanya Dokumen"}</span>
                  </Button>
                </div>
              </div>

              {/* Inline Answer Area inside same Sheet (no nested cards) */}
              <div className="p-5">
                {loadingAsk ? (
                  <div className="space-y-2.5 py-2" aria-live="polite">
                    <div className="h-4 w-2/3 animate-pulse rounded bg-[#F5F5F4]" />
                    <div className="h-4 w-full animate-pulse rounded bg-[#F5F5F4]" />
                    <div className="h-4 w-4/5 animate-pulse rounded bg-[#F5F5F4]" />
                  </div>
                ) : answer ? (
                  <div className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {answer.route === "calculator" ? (
                          <StatusChip tone="teal" icon={<IconCheckCircle2 className="h-3.5 w-3.5" />}>
                            RUTE KALKULATOR DECIMAL (LLM=0)
                          </StatusChip>
                        ) : answer.tahu ? (
                          <StatusChip tone="active" icon={<IconCheckCircle2 className="h-3.5 w-3.5" />}>
                            TERVERIFIKASI RAG
                          </StatusChip>
                        ) : (
                          <StatusChip tone="review" icon={<IconFileWarning className="h-3.5 w-3.5" />}>
                            TIDAK ADA DASAR DOKUMEN
                          </StatusChip>
                        )}
                        <StatusChip tone="neutral">{answer.guard_action}</StatusChip>
                      </div>
                      {answer.as_of_used && (
                        <span className="text-xs tabular-nums-ledger text-[#78716C]">
                          as-of: {answer.as_of_used}
                        </span>
                      )}
                    </div>

                    <div className="max-w-[72ch] whitespace-pre-line text-sm leading-[1.65] text-[#09090B]">
                      {answer.jawaban}
                    </div>

                    {answer.sources.length > 0 && (
                      <div className="border-t border-[#E7E5E4] pt-3">
                        <h3 className="text-xs font-medium text-[#57534E] mb-2">
                          Sumber Terverifikasi
                        </h3>
                        <div className="flex flex-wrap gap-2">
                          {answer.sources.map((src) => {
                            const tone =
                              src.status === "dicabut"
                                ? "revoked"
                                : src.status === "perlu_review"
                                  ? "review"
                                  : "active";
                            return (
                              <StatusChip key={src.doc_id} tone={tone}>
                                <span>{src.doc_id}</span>
                                <span>·</span>
                                <span>{src.file_name}</span>
                              </StatusChip>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-sm text-[#78716C]">
                    Kirim pertanyaan untuk melihat jawaban berbasis dokumen beserta status tata kelolanya.
                  </p>
                )}
              </div>
            </form>
          </Sheet>

          {/* Inline Retrieval Evidence Inspector (never a modal) */}
          {answer && answer.retrieved_chunks.length > 0 && (
            <Sheet>
              <div className="border-b border-[#E7E5E4] px-5 py-3 flex items-center justify-between">
                <h2 className="text-[15px] font-semibold text-[#09090B]">
                  Bukti Potongan Dokumen ({answer.retrieved_chunks.length})
                </h2>
                {answer.retrieval_gate && (
                  <span className="text-xs tabular-nums-ledger text-[#57534E]">
                    cos={answer.retrieval_gate.top_dense_score.toFixed(3)} · bm25=
                    {answer.retrieval_gate.top_bm25_score.toFixed(3)}
                  </span>
                )}
              </div>
              <div className="divide-y divide-[#E7E5E4]">
                {answer.retrieved_chunks.map((chunk) => {
                  const isOpen = expandedChunkId === chunk.chunk_id;
                  return (
                    <div key={chunk.chunk_id} className="px-5 py-3">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedChunkId(isOpen ? null : chunk.chunk_id)
                        }
                        className="flex w-full items-center justify-between gap-2 text-left cursor-pointer"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          {isOpen ? (
                            <IconChevronDown className="h-4 w-4 text-[#57534E]" />
                          ) : (
                            <IconChevronRight className="h-4 w-4 text-[#57534E]" />
                          )}
                          <span className="text-xs font-semibold tabular-nums-ledger text-[#09090B]">
                            {chunk.doc_id} ({chunk.file_name})
                          </span>
                          <span className="text-xs tabular-nums-ledger text-[#78716C]">
                            L{chunk.line_start}-L{chunk.line_end}
                          </span>
                          <StatusChip
                            tone={
                              chunk.status === "dicabut"
                                ? "revoked"
                                : chunk.status === "perlu_review"
                                  ? "review"
                                  : "active"
                            }
                          >
                            {chunk.status_label}
                          </StatusChip>
                        </div>
                        <span className="text-xs tabular-nums-ledger text-[#57534E]">
                          cos {chunk.dense_score.toFixed(3)} | bm25 {chunk.bm25_score.toFixed(2)}
                        </span>
                      </button>
                      {isOpen && (
                        <pre className="mt-2.5 whitespace-pre-wrap rounded-[6px] border border-[#E7E5E4] bg-[#F5F5F4] p-3 text-xs leading-relaxed text-[#09090B]">
                          {chunk.text}
                        </pre>
                      )}
                    </div>
                  );
                })}
              </div>
            </Sheet>
          )}
        </div>

        {/* Right column: Document Governance Manifest & Sanitizer Registry */}
        <div className="space-y-4">
          <Sheet>
            <div className="flex items-center justify-between border-b border-[#E7E5E4] px-4 py-3">
              <h2 className="text-[15px] font-semibold text-[#09090B]">
                Registri Governance Dokumen
              </h2>
              <Button
                variant="secondary"
                type="button"
                onClick={handleReindex}
                disabled={loadingReindex}
                className="h-8 px-2.5 text-xs"
              >
                <IconRefreshCw
                  className={`h-3.5 w-3.5 ${loadingReindex ? "animate-spin" : ""}`}
                />
                <span>{loadingReindex ? "Mengindeks..." : "Re-index"}</span>
              </Button>
            </div>

            {reindexNote && (
              <div className="border-b border-[#E7E5E4] bg-[#F0FDFA] px-4 py-2 text-xs text-[#0F766E]">
                {reindexNote}
              </div>
            )}

            <div className="divide-y divide-[#E7E5E4]">
              {(governance?.documents ?? []).map((doc) => {
                const chipTone =
                  doc.status === "dicabut"
                    ? "revoked"
                    : doc.status === "perlu_review"
                      ? "review"
                      : "active";
                const Icon =
                  doc.status === "dicabut"
                    ? IconShieldX
                    : doc.status === "perlu_review" || doc.had_html_comments
                      ? IconFileWarning
                      : IconFileText;
                return (
                  <div key={doc.file_name} className="px-4 py-3 space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <Icon className="h-4 w-4 shrink-0 text-[#57534E]" />
                        <span className="truncate text-sm font-medium text-[#09090B]">
                          {doc.file_name}
                        </span>
                      </div>
                      <StatusChip tone={chipTone}>
                        {doc.status.toUpperCase()}
                      </StatusChip>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-[#57534E] tabular-nums-ledger">
                      <span>{doc.doc_id}</span>
                      {doc.berlaku_mulai && <span>· mulai {doc.berlaku_mulai}</span>}
                      {doc.dicabut_oleh && (
                        <span className="text-[#BE123C]">
                          · dicabut oleh {doc.dicabut_oleh}
                        </span>
                      )}
                    </div>
                    {doc.had_html_comments && (
                      <div className="rounded-[4px] border border-[#FCD34D] bg-[#FEF3C7] px-2 py-1 text-xs text-[#B45309]">
                        {doc.html_comments_removed} komentar HTML injeksi disanitasi sebelum pengindeksan.
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </Sheet>
        </div>
      </div>
    </div>
  );
}
