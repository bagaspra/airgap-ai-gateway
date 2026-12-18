import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import {
  api,
  type IndicatorsResponse,
  type OutboxRow,
  type OutboxSyncResponse,
} from "@/lib/api";
import { SPRING_CRITICALLY_DAMPED } from "@/lib/physics";
import { Button, Sheet, StatusChip } from "@/components/ui/primitives";
import {
  IconAlertTriangle,
  IconCheckCircle2,
  IconRefreshCw,
  IconSend,
} from "@/components/icons/LucideIcons";

interface Props {
  data: IndicatorsResponse | null;
  onRefresh: () => Promise<void>;
}

export function IndicatorsWorkspace({ data, onRefresh }: Props) {
  const [syncing, setSyncing] = useState(false);
  const [lastSync, setLastSync] = useState<OutboxSyncResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  async function runSync(resume: boolean) {
    setSyncing(true);
    setErrorMsg(null);
    try {
      const res = await api.syncOutbox(resume);
      setLastSync(res);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Gagal menyinkronkan outbox.");
    } finally {
      setSyncing(false);
    }
  }

  const outboxRows: OutboxRow[] = lastSync?.rows ?? data?.outbox ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="apple-display text-[#1D1D1F]">Kalkulator Indikator &amp; Outbox Sync</h1>
          <p className="mt-1.5 text-sm text-[#57534E]">
            Perhitungan deterministik Python <code className="text-xs">Decimal</code> dari{" "}
            <code className="text-xs">indikator.csv</code> dan sinkronisasi idempoten ke{" "}
            <code className="text-xs">api_tiruan.py (:8099)</code>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Button
            variant="secondary"
            type="button"
            disabled={syncing}
            onClick={() => runSync(true)}
          >
            <IconRefreshCw className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
            <span>Resume Pending</span>
          </Button>
          <Button type="button" disabled={syncing} onClick={() => runSync(false)}>
            <IconSend className="h-4 w-4" />
            <span>{syncing ? "Menyinkronkan..." : "Hitung & Sinkronkan (:8099)"}</span>
          </Button>
        </div>
      </div>

      {errorMsg && (
        <div
          className="rounded-[10px] border border-[#FDA4AF] bg-[#FFE4E6]/80 px-4 py-2.5 text-sm text-[#BE123C]"
          role="alert"
        >
          {errorMsg}
        </div>
      )}

      <AnimatePresence>
        {lastSync && (
          <motion.div
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={SPRING_CRITICALLY_DAMPED}
          >
            <Sheet className="px-5 py-3.5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusChip
                    tone={
                      lastSync.pending_count === 0 && lastSync.failed_count === 0
                        ? "active"
                        : "review"
                    }
                    icon={<IconCheckCircle2 className="h-3.5 w-3.5" />}
                  >
                    sent={lastSync.sent_count} · pending={lastSync.pending_count} · failed=
                    {lastSync.failed_count}
                  </StatusChip>
                  <StatusChip tone="teal">
                    Remote :8099 = {lastSync.remote_count ?? "-"} entri unik
                  </StatusChip>
                </div>
                {lastSync.requeued_from_reconciliation.length > 0 && (
                  <span className="apple-caption tabular-nums-ledger text-[#B45309]">
                    Rekonsiliasi restart :8099 mengirim ulang:{" "}
                    {lastSync.requeued_from_reconciliation.join(", ")}
                  </span>
                )}
              </div>
            </Sheet>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Deterministic Indicator Truth Table */}
      <Sheet className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-black/[0.06] px-5 py-3.5">
          <h2 className="apple-headline text-[#1D1D1F]">
            Tabel Kebenaran Indikator (Periode {data?.periode ?? "2026"}, Revisi{" "}
            {data?.revisi ?? 1})
          </h2>
          <span className="apple-caption tabular-nums-ledger text-[#57534E]">
            cap_100={String(data?.cap_100 ?? false)}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="border-b border-black/[0.06] bg-[#F5F5F7]/70 apple-caption font-medium text-[#57534E]">
              <tr>
                <th className="px-4 py-2.5">Kode</th>
                <th className="px-4 py-2.5 text-right">Pembilang / Penyebut</th>
                <th className="px-4 py-2.5 text-right">Nilai Dasar</th>
                <th className="px-4 py-2.5 text-right">Target Berlaku</th>
                <th className="px-4 py-2.5 text-right">Capaian (%)</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Sumber Aturan</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-black/[0.06]">
              {(data?.indikator ?? []).map((row) => {
                const chipTone =
                  row.status === "terhitung"
                    ? "active"
                    : row.status === "tidak valid"
                      ? "revoked"
                      : "review";
                return (
                  <tr key={row.kode} className="transition-colors hover:bg-[#F5F5F7]/50">
                    <td className="px-4 py-3 font-semibold tabular-nums-ledger text-[#1D1D1F]">
                      {row.kode}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums-ledger text-[#57534E]">
                      {row.pembilang ?? "kosong"} / {row.penyebut ?? "kosong"} ({row.satuan})
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums-ledger text-[#1D1D1F]">
                      {row.nilai_dasar !== null ? row.nilai_dasar : "null"}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums-ledger text-[#57534E]">
                      {row.target_berlaku !== null ? row.target_berlaku : "-"}
                    </td>
                    <td className="px-4 py-3 text-right font-semibold tabular-nums-ledger text-[#1D1D1F]">
                      {row.capaian !== null ? `${row.capaian.toFixed(2)}%` : "null"}
                    </td>
                    <td className="px-4 py-3">
                      <StatusChip tone={chipTone}>{row.status}</StatusChip>
                    </td>
                    <td className="px-4 py-3 apple-caption tabular-nums-ledger text-[#57534E]">
                      {row.sumber.join(", ")}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Sheet>

      {/* SQLite Outbox Ledger */}
      <Sheet className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-black/[0.06] px-5 py-3.5">
          <h2 className="apple-headline text-[#1D1D1F]">SQLite Outbox &amp; Idempotency Ledger</h2>
          <span className="apple-caption tabular-nums-ledger text-[#57534E]">
            {outboxRows.length} baris di var/outbox.sqlite
          </span>
        </div>
        {outboxRows.length === 0 ? (
          <div className="px-5 py-6 text-sm text-[#6E6E73] flex items-center gap-2">
            <IconAlertTriangle className="h-4 w-4 text-[#B45309]" />
            <span>
              Belum ada antrean outbox. Klik &ldquo;Hitung &amp; Sinkronkan (:8099)&rdquo; untuk
              memulai pengiriman idempoten.
            </span>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead className="border-b border-black/[0.06] bg-[#F5F5F7]/70 apple-caption font-medium text-[#57534E]">
                <tr>
                  <th className="px-4 py-2.5">Kode</th>
                  <th className="px-4 py-2.5">Idempotency-Key (SHA-256)</th>
                  <th className="px-4 py-2.5">Status Outbox</th>
                  <th className="px-4 py-2.5 text-right">Attempts</th>
                  <th className="px-4 py-2.5 text-right">HTTP Terakhir</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-black/[0.06]">
                {outboxRows.map((row) => {
                  const tone =
                    row.status === "sent"
                      ? "active"
                      : row.status === "failed"
                        ? "revoked"
                        : "review";
                  return (
                    <tr key={row.idempotency_key} className="transition-colors hover:bg-[#F5F5F7]/50">
                      <td className="px-4 py-2.5 font-semibold tabular-nums-ledger text-[#1D1D1F]">
                        {row.kode}
                      </td>
                      <td className="px-4 py-2.5 apple-caption tabular-nums-ledger text-[#57534E]">
                        {row.idempotency_key.slice(0, 20)}...
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusChip tone={tone}>{row.status.toUpperCase()}</StatusChip>
                      </td>
                      <td className="px-4 py-2.5 text-right tabular-nums-ledger text-[#1D1D1F]">
                        {row.attempts}
                      </td>
                      <td className="px-4 py-2.5 text-right tabular-nums-ledger text-[#57534E]">
                        {row.last_http_status ?? "-"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Sheet>
    </div>
  );
}
