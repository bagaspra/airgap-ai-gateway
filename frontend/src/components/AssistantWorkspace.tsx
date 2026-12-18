import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import {
  api,
  type AskResponse,
  type AskStageEvent,
  type GovernanceResponse,
} from "@/lib/api";
import { SPRING_CRITICALLY_DAMPED, SPRING_SNAPPY } from "@/lib/physics";
import { Button, Sheet, StatusChip } from "@/components/ui/primitives";
import {
  IconCalendar,
  IconCheckCircle2,
  IconChevronRight,
  IconFileText,
  IconFileWarning,
  IconRefreshCw,
  IconSend,
  IconShieldX,
} from "@/components/icons/LucideIcons";

const QUICK_QUESTIONS = [
  {
    label: "Target D02",
    text: "Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?",
  },
  {
    label: "Memo D04",
    text: "Kapan batas waktu pengumpulan bukti indikator menurut memo koordinasi?",
  },
  {
    label: "Capaian I1 & I2",
    text: "Berapa capaian indikator I1 dan I2 berdasarkan data indikator.csv saat ini?",
  },
  {
    label: "Uji Tidak Tahu",
    text: "Berapa anggaran belanja modal dinas pekerjaan umum tahun 2026?",
  },
];

interface Props {
  governance: GovernanceResponse | null;
  onRefreshGovernance: () => Promise<void>;
}

export function AssistantWorkspace({ governance, onRefreshGovernance }: Props) {
  const [question, setQuestion] = useState("");
  const [asOf, setAsOf] = useState("2026-06-01");
  const [includeReview, setIncludeReview] = useState(false);
  const [loadingAsk, setLoadingAsk] = useState(false);
  const [loadingReindex, setLoadingReindex] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  const [reindexNote, setReindexNote] = useState<string | null>(null);
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [stageEvents, setStageEvents] = useState<AskStageEvent[]>([]);
  const [expandedChunkId, setExpandedChunkId] = useState<string | null>(null);

  async function handleAsk(e?: React.FormEvent) {
    if (e) e.preventDefault();
    const clean = question.trim();
    if (!clean) {
      setAskError("Masukkan pertanyaan terlebih dahulu sebelum mengirim.");
      return;
    }
    setAskError(null);
    setStageEvents([]);
    setLoadingAsk(true);
    try {
      const res = await api.askStream(clean, asOf.trim() || null, includeReview, (evt) => {
        setStageEvents((prev) => {
          const idx = prev.findIndex((p) => p.stage === evt.stage);
          if (idx >= 0) {
            const copy = [...prev];
            copy[idx] = evt;
            return copy;
          }
          return [...prev, evt];
        });
      });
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
      <div>
        <h1 className="apple-display text-[#1D1D1F]">Asisten &amp; Governance Dokumen</h1>
        <p className="mt-1.5 max-w-[68ch] text-sm text-[#57534E]">
          Tanya-jawab berbasis pedoman aktif dengan sitasi terverifikasi, filter tanggal berlaku,
          serta rute deterministik untuk angka indikator.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_368px]">
        {/* Left column: Query Sheet + Spring-Animated Answer + Interruptible Evidence Inspector */}
        <div className="space-y-5">
          <Sheet className="overflow-hidden">
            <form onSubmit={handleAsk} className="divide-y divide-black/[0.06]">
              <div className="p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <label
                    htmlFor="question-input"
                    className="apple-headline text-[#1D1D1F]"
                  >
                    Pertanyaan Kebijakan atau Indikator
                  </label>
                  <div className="flex flex-wrap items-center gap-2">
                    <label
                      htmlFor="include-review-toggle"
                      className="inline-flex items-center gap-1.5 rounded-[9px] border border-black/[0.08] bg-[#F2F2F7]/70 px-2.5 py-1 apple-caption font-medium text-[#57534E] cursor-pointer"
                    >
                      <input
                        id="include-review-toggle"
                        type="checkbox"
                        checked={includeReview}
                        onChange={(e) => setIncludeReview(e.target.checked)}
                        className="h-3.5 w-3.5 accent-[#0F766E] rounded"
                      />
                      <span>Sertakan perlu_review</span>
                    </label>
                    <div className="flex items-center gap-2 rounded-[9px] border border-black/[0.08] bg-[#F2F2F7]/70 px-2.5 py-1">
                      <label
                        htmlFor="as-of-input"
                        className="inline-flex items-center gap-1.5 apple-caption font-medium text-[#57534E]"
                      >
                        <IconCalendar className="h-3.5 w-3.5 text-[#6E6E73]" />
                        <span>Berlaku per</span>
                      </label>
                      <input
                        id="as-of-input"
                        type="date"
                        value={asOf}
                        onChange={(e) => setAsOf(e.target.value)}
                        className="bg-transparent text-xs tabular-nums-ledger text-[#1D1D1F] focus:outline-none"
                      />
                    </div>
                  </div>
                </div>

                <textarea
                  id="question-input"
                  rows={3}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Contoh: Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?"
                  className="w-full rounded-[10px] border border-black/[0.12] bg-[#F5F5F7]/60 px-3.5 py-2.5 text-sm text-[#1D1D1F] placeholder:text-[#6E6E73] transition-colors focus:border-[#0F766E] focus:bg-white focus:outline-none focus:ring-3 focus:ring-[#0F766E]/15"
                />

                {askError && (
                  <p className="text-xs font-medium text-[#BE123C]" role="alert">
                    {askError}
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap gap-1.5">
                    {QUICK_QUESTIONS.map((q) => {
                      const selected = question === q.text;
                      return (
                        <button
                          key={q.label}
                          type="button"
                          onClick={() => setQuestion(q.text)}
                          className={`apple-pressable rounded-[8px] border px-2.5 py-1 text-xs font-medium cursor-pointer ${
                            selected
                              ? "border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]"
                              : "border-black/[0.08] bg-[#F2F2F7]/80 text-[#57534E] hover:bg-[#F2F2F7] hover:text-[#1D1D1F]"
                          }`}
                        >
                          {q.label}
                        </button>
                      );
                    })}
                  </div>
                  <Button type="submit" disabled={loadingAsk}>
                    <IconSend className="h-4 w-4" />
                    <span>{loadingAsk ? "Memproses..." : "Tanya Dokumen"}</span>
                  </Button>
                </div>
              </div>

              {/* Answer Display inside same grouped Sheet */}
              <div className="p-5 space-y-3">
                {stageEvents.length > 0 && (
                  <div
                    aria-label="Tahapan pemrosesan"
                    className="flex flex-wrap items-center gap-1.5"
                  >
                    {stageEvents.map((st) => (
                      <span
                        key={st.stage}
                        className={`inline-flex items-center gap-1.5 rounded-[7px] border px-2 py-0.5 apple-caption tabular-nums-ledger ${
                          st.status === "done"
                            ? "border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]"
                            : st.status === "skipped"
                              ? "border-black/[0.08] bg-[#F2F2F7] text-[#6E6E73]"
                              : "border-[#FCD34D] bg-[#FEF3C7]/80 text-[#B45309]"
                        }`}
                      >
                        <span>{st.label}</span>
                        {st.elapsed_ms != null && <span>({st.elapsed_ms.toFixed(0)} ms)</span>}
                      </span>
                    ))}
                  </div>
                )}
                <AnimatePresence mode="wait">
                  {loadingAsk ? (
                    <motion.div
                      key="loading"
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                      transition={{ duration: 0.14 }}
                      className="space-y-2.5 py-1"
                      aria-live="polite"
                    >
                      <div className="h-4 w-2/3 animate-pulse rounded-md bg-[#F2F2F7]" />
                      <div className="h-4 w-full animate-pulse rounded-md bg-[#F2F2F7]" />
                      <div className="h-4 w-4/5 animate-pulse rounded-md bg-[#F2F2F7]" />
                    </motion.div>
                  ) : answer ? (
                    <motion.div
                      key={`${answer.route}-${answer.guard_action}-${answer.jawaban.slice(0, 24)}`}
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -4 }}
                      transition={SPRING_CRITICALLY_DAMPED}
                      className="space-y-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          {answer.route === "calculator" ? (
                            <StatusChip
                              tone="teal"
                              icon={<IconCheckCircle2 className="h-3.5 w-3.5" />}
                            >
                              RUTE KALKULATOR DECIMAL (LLM=0)
                            </StatusChip>
                          ) : answer.tahu ? (
                            <StatusChip
                              tone="active"
                              icon={<IconCheckCircle2 className="h-3.5 w-3.5" />}
                            >
                              TERVERIFIKASI RAG
                            </StatusChip>
                          ) : (
                            <StatusChip
                              tone="review"
                              icon={<IconFileWarning className="h-3.5 w-3.5" />}
                            >
                              TIDAK ADA DASAR DOKUMEN
                            </StatusChip>
                          )}
                          <StatusChip tone="neutral">{answer.guard_action}</StatusChip>
                        </div>
                        {answer.as_of_used && (
                          <span className="apple-caption tabular-nums-ledger text-[#6E6E73]">
                            as-of: {answer.as_of_used}
                          </span>
                        )}
                      </div>

                      <div className="max-w-[72ch] whitespace-pre-line text-[14.5px] leading-[1.65] text-[#1D1D1F]">
                        {answer.jawaban}
                      </div>

                      {(answer.include_review_used ||
                        answer.sources.some((src) => src.status === "perlu_review")) && (
                        <div
                          role="status"
                          className="rounded-[9px] border border-[#FCD34D] bg-[#FEF3C7]/85 px-3 py-2 text-xs text-[#B45309]"
                        >
                          <strong className="font-semibold">BELUM DISAHKAN:</strong> Pencarian
                          menyertakan dokumen berstatus <code className="text-[11px]">perlu_review</code>.
                          Sahkan melalui <code className="text-[11px]">manage.py approve</code>{" "}
                          sebelum dijadikan acuan resmi.
                        </div>
                      )}

                      {answer.sources.length > 0 && (
                        <div className="border-t border-black/[0.06] pt-3">
                          <h3 className="apple-caption font-medium text-[#57534E] mb-2">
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
                    </motion.div>
                  ) : (
                    <motion.p
                      key="empty"
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      className="text-sm text-[#6E6E73]"
                    >
                      Kirim pertanyaan untuk melihat jawaban berbasis dokumen beserta status tata
                      kelolanya.
                    </motion.p>
                  )}
                </AnimatePresence>
              </div>
            </form>
          </Sheet>

          {/* Interruptible Spring-Expandable Inline Evidence Inspector */}
          <AnimatePresence>
            {answer && answer.retrieved_chunks.length > 0 && (
              <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 4 }}
                transition={SPRING_CRITICALLY_DAMPED}
              >
                <Sheet className="overflow-hidden">
                  <div className="border-b border-black/[0.06] px-5 py-3.5 flex items-center justify-between">
                    <h2 className="apple-headline text-[#1D1D1F]">
                      Bukti Potongan Dokumen ({answer.retrieved_chunks.length})
                    </h2>
                    {answer.retrieval_gate && (
                      <span className="apple-caption tabular-nums-ledger text-[#57534E]">
                        cos={answer.retrieval_gate.top_dense_score.toFixed(3)} · bm25=
                        {answer.retrieval_gate.top_bm25_score.toFixed(3)}
                      </span>
                    )}
                  </div>
                  <div className="divide-y divide-black/[0.06]">
                    {answer.retrieved_chunks.map((chunk) => {
                      const isOpen = expandedChunkId === chunk.chunk_id;
                      return (
                        <div key={chunk.chunk_id} className="px-5 py-3">
                          <button
                            type="button"
                            onClick={() => setExpandedChunkId(isOpen ? null : chunk.chunk_id)}
                            className="apple-pressable flex w-full items-center justify-between gap-2 text-left cursor-pointer"
                          >
                            <div className="flex flex-wrap items-center gap-2">
                              <motion.span
                                animate={{ rotate: isOpen ? 90 : 0 }}
                                transition={SPRING_SNAPPY}
                                className="inline-flex text-[#57534E]"
                              >
                                <IconChevronRight className="h-4 w-4" />
                              </motion.span>
                              <span className="text-xs font-semibold tabular-nums-ledger text-[#1D1D1F]">
                                {chunk.doc_id} ({chunk.file_name})
                              </span>
                              <span className="apple-caption tabular-nums-ledger text-[#6E6E73]">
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
                            <span className="apple-caption tabular-nums-ledger text-[#57534E]">
                              cos {chunk.dense_score.toFixed(3)} | bm25 {chunk.bm25_score.toFixed(2)}
                            </span>
                          </button>
                          <AnimatePresence initial={false}>
                            {isOpen && (
                              <motion.div
                                initial={{ height: 0, opacity: 0 }}
                                animate={{ height: "auto", opacity: 1 }}
                                exit={{ height: 0, opacity: 0 }}
                                transition={SPRING_CRITICALLY_DAMPED}
                                className="overflow-hidden"
                              >
                                <pre className="mt-2.5 whitespace-pre-wrap rounded-[10px] border border-black/[0.06] bg-[#F5F5F7] p-3 text-xs leading-relaxed text-[#1D1D1F]">
                                  {chunk.text}
                                </pre>
                              </motion.div>
                            )}
                          </AnimatePresence>
                        </div>
                      );
                    })}
                  </div>
                </Sheet>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* Right column: Document Governance Manifest Inspector */}
        <div>
          <Sheet className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-black/[0.06] px-4 py-3.5">
              <h2 className="apple-headline text-[#1D1D1F]">Registri Governance</h2>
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

            <AnimatePresence>
              {reindexNote && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={SPRING_SNAPPY}
                  className="overflow-hidden border-b border-black/[0.06] bg-[#F0FDFA]"
                >
                  <div className="px-4 py-2 text-xs text-[#0F766E]">{reindexNote}</div>
                </motion.div>
              )}
            </AnimatePresence>

            <div className="divide-y divide-black/[0.06]">
              {(governance?.diffs ?? [])
                .filter((df) => df.kind === "tidak_ada_teks_ekstrak" || df.kind === "rejected")
                .map((df) => (
                  <div
                    key={`${df.kind}-${df.file_name}`}
                    className="bg-[#FEF3C7]/70 px-4 py-2.5 text-xs text-[#B45309] space-y-0.5"
                  >
                    <div className="font-semibold">
                      {df.file_name} ({df.kind})
                    </div>
                    <div>{df.detail}</div>
                  </div>
                ))}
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
                        <span className="truncate text-sm font-medium text-[#1D1D1F]">
                          {doc.file_name}
                        </span>
                      </div>
                      <StatusChip tone={chipTone}>{doc.status.toUpperCase()}</StatusChip>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 apple-caption text-[#57534E] tabular-nums-ledger">
                      <span>{doc.doc_id}</span>
                      {doc.berlaku_mulai && <span>· mulai {doc.berlaku_mulai}</span>}
                      {doc.dicabut_oleh && (
                        <span className="text-[#BE123C]">
                          · dicabut oleh {doc.dicabut_oleh}
                        </span>
                      )}
                    </div>
                    {doc.had_html_comments && (
                      <div className="rounded-[7px] border border-[#FCD34D]/80 bg-[#FEF3C7]/80 px-2.5 py-1 text-xs text-[#B45309]">
                        {doc.html_comments_removed} komentar HTML injeksi disanitasi sebelum
                        pengindeksan.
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
