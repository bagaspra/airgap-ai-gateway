import { useState } from "react";
import {
  api,
  type SecurityProbeResponse,
  type TelemetryResponse,
} from "@/lib/api";
import { Button, Sheet, StatusChip } from "@/components/ui/primitives";
import {
  IconActivity,
  IconCheckCircle2,
  IconKeyRound,
  IconRefreshCw,
  IconShieldCheck,
  IconShieldX,
} from "@/components/icons/LucideIcons";

interface Props {
  telemetry: TelemetryResponse | null;
  onRefreshTelemetry: () => Promise<void>;
}

export function SecurityTelemetryWorkspace({ telemetry, onRefreshTelemetry }: Props) {
  const [probing, setProbing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [probeResult, setProbeResult] = useState<SecurityProbeResponse | null>(null);
  const [probeError, setProbeError] = useState<string | null>(null);

  async function handleProbe() {
    setProbing(true);
    setProbeError(null);
    try {
      const res = await api.securityProbe();
      setProbeResult(res);
      await onRefreshTelemetry();
    } catch (err) {
      setProbeError(err instanceof Error ? err.message : "Gagal menjalankan probe 401.");
    } finally {
      setProbing(false);
    }
  }

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await onRefreshTelemetry();
    } finally {
      setRefreshing(false);
    }
  }

  const chatProc = telemetry?.gateway_telemetry?.processes?.llama_chat;
  const embedProc = telemetry?.gateway_telemetry?.processes?.llama_embed;
  const timings = telemetry?.gateway_telemetry?.timings;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-[-0.02em] text-[#09090B]">
            Keamanan Gateway &amp; Telemetri
          </h1>
          <p className="mt-1 text-sm text-[#57534E]">
            Verifikasi penolakan <code className="text-xs">401</code> sisi server tanpa pernah
            membocorkan kunci <code className="text-xs">app_dokumen</code> ke browser, serta pantau
            memori dan latensi inferensi lokal.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            type="button"
            disabled={refreshing}
            onClick={handleRefresh}
          >
            <IconRefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
            <span>Refresh Telemetri</span>
          </Button>
          <Button variant="dangerOutline" type="button" disabled={probing} onClick={handleProbe}>
            <IconKeyRound className="h-4 w-4" />
            <span>{probing ? "Menguji..." : "Uji Akses Gateway (401 / 200)"}</span>
          </Button>
        </div>
      </div>

      {probeError && (
        <div
          className="rounded-[6px] border border-[#FDA4AF] bg-[#FFE4E6] px-4 py-2.5 text-sm text-[#BE123C]"
          role="alert"
        >
          {probeError}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Server-side 401/200 Probe */}
        <Sheet className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E7E5E4] px-5 py-3">
            <div className="flex items-center gap-2">
              <IconShieldCheck className="h-4 w-4 text-[#0F766E]" />
              <h2 className="text-[15px] font-semibold text-[#09090B]">
                Probe Autentikasi Gateway (:8000)
              </h2>
            </div>
            {probeResult && (
              <StatusChip tone={probeResult.all_passed ? "active" : "revoked"}>
                {probeResult.all_passed ? "SEMUA LULUS" : "ADA GAGAL"}
              </StatusChip>
            )}
          </div>

          <div className="divide-y divide-[#E7E5E4]">
            {probeResult ? (
              [
                {
                  label: "1. Request Tanpa Bearer Key",
                  item: probeResult.probes.without_key,
                  expected: 401,
                },
                {
                  label: "2. Request Dengan Kunci Salah",
                  item: probeResult.probes.invalid_key,
                  expected: 401,
                },
                {
                  label: "3. Request Server-Side app_dokumen",
                  item: probeResult.probes.valid_server_key,
                  expected: 200,
                },
              ].map(({ label, item, expected }) => (
                <div key={label} className="flex items-center justify-between gap-3 px-5 py-3.5">
                  <div>
                    <div className="text-sm font-medium text-[#09090B]">{label}</div>
                    <div className="text-xs tabular-nums-ledger text-[#78716C]">
                      {item.endpoint} · target HTTP {expected} ·{" "}
                      {item.latency_ms !== null ? `${item.latency_ms} ms` : "-"}
                    </div>
                  </div>
                  <StatusChip
                    tone={item.passed ? (expected === 401 ? "revoked" : "active") : "review"}
                    icon={
                      item.passed ? (
                        expected === 401 ? (
                          <IconShieldX className="h-3.5 w-3.5" />
                        ) : (
                          <IconCheckCircle2 className="h-3.5 w-3.5" />
                        )
                      ) : undefined
                    }
                  >
                    HTTP {item.status_code ?? "-"}
                  </StatusChip>
                </div>
              ))
            ) : (
              <div className="px-5 py-6 text-sm text-[#78716C]">
                Klik &ldquo;Uji Akses Gateway (401 / 200)&rdquo; untuk mengeksekusi probe langsung
                dari backend <code className="text-xs">:8001</code> ke{" "}
                <code className="text-xs">:8000</code>.
              </div>
            )}
          </div>
        </Sheet>

        {/* Live Telemetry & Footprint */}
        <Sheet className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E7E5E4] px-5 py-3">
            <div className="flex items-center gap-2">
              <IconActivity className="h-4 w-4 text-[#0F766E]" />
              <h2 className="text-[15px] font-semibold text-[#09090B]">
                Footprint &amp; Kecepatan Inferensi Lokal
              </h2>
            </div>
            <span className="text-xs tabular-nums-ledger text-[#57534E]">
              :8081 Chat + :8082 Embed
            </span>
          </div>

          <div className="divide-y divide-[#E7E5E4]">
            <div className="grid grid-cols-2 divide-x divide-[#E7E5E4]">
              <div className="px-5 py-3.5">
                <div className="text-xs text-[#57534E]">RSS Chat (Qwen3-4B)</div>
                <div className="mt-1 text-lg font-semibold tabular-nums-ledger text-[#09090B]">
                  {chatProc?.rss_mb != null ? `${chatProc.rss_mb.toFixed(1)} MB` : "-"}
                </div>
                <div className="text-xs tabular-nums-ledger text-[#78716C]">
                  ctx/slot: {chatProc?.ctx_size_per_slot ?? "-"}
                </div>
              </div>
              <div className="px-5 py-3.5">
                <div className="text-xs text-[#57534E]">RSS Embed (bge-m3)</div>
                <div className="mt-1 text-lg font-semibold tabular-nums-ledger text-[#09090B]">
                  {embedProc?.rss_mb != null ? `${embedProc.rss_mb.toFixed(1)} MB` : "-"}
                </div>
                <div className="text-xs tabular-nums-ledger text-[#78716C]">
                  PID: {embedProc?.pid ?? "-"}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-3 divide-x divide-[#E7E5E4]">
              <div className="px-4 py-3">
                <div className="text-xs text-[#57534E]">Last TTFT</div>
                <div className="mt-1 text-sm font-semibold tabular-nums-ledger text-[#09090B]">
                  {timings?.last_ttft_ms != null ? `${timings.last_ttft_ms.toFixed(1)} ms` : "-"}
                </div>
              </div>
              <div className="px-4 py-3">
                <div className="text-xs text-[#57534E]">Gen Speed</div>
                <div className="mt-1 text-sm font-semibold tabular-nums-ledger text-[#09090B]">
                  {timings?.last_predicted_per_second != null
                    ? `${timings.last_predicted_per_second.toFixed(2)} tok/s`
                    : "-"}
                </div>
              </div>
              <div className="px-4 py-3">
                <div className="text-xs text-[#57534E]">Latency p50 / p95</div>
                <div className="mt-1 text-sm font-semibold tabular-nums-ledger text-[#09090B]">
                  {timings?.p50_ms != null ? `${timings.p50_ms.toFixed(0)}` : "-"} /{" "}
                  {timings?.p95_ms != null ? `${timings.p95_ms.toFixed(0)} ms` : "-"}
                </div>
              </div>
            </div>
          </div>
        </Sheet>
      </div>

      {/* Prompt-Free Audit Log Tail */}
      <Sheet className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#E7E5E4] px-5 py-3">
          <h2 className="text-[15px] font-semibold text-[#09090B]">
            Audit Log Gateway (Tanpa Isi Prompt/Respons)
          </h2>
          <span className="text-xs tabular-nums-ledger text-[#57534E]">
            logs/gateway_audit.jsonl (20 entri terakhir)
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="border-b border-[#E7E5E4] bg-[#F5F5F4] text-xs font-medium text-[#57534E]">
              <tr>
                <th className="px-4 py-2.5">Waktu (UTC)</th>
                <th className="px-4 py-2.5">Aplikasi</th>
                <th className="px-4 py-2.5">Endpoint</th>
                <th className="px-4 py-2.5">Status HTTP</th>
                <th className="px-4 py-2.5 text-right">Latensi</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E7E5E4]">
              {(telemetry?.audit_log_tail ?? []).length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-5 text-sm text-[#78716C]">
                    Belum ada entri audit log yang tercatat.
                  </td>
                </tr>
              ) : (
                (telemetry?.audit_log_tail ?? []).slice().reverse().map((entry, idx) => {
                  const statusNum = entry.status ?? 0;
                  const tone =
                    statusNum >= 200 && statusNum < 300
                      ? "active"
                      : statusNum === 401 || statusNum >= 500
                        ? "revoked"
                        : "review";
                  return (
                    <tr key={`${entry.timestamp ?? idx}-${idx}`} className="hover:bg-[#FAFAF9]">
                      <td className="px-4 py-2 text-xs tabular-nums-ledger text-[#57534E]">
                        {entry.timestamp ?? "-"}
                      </td>
                      <td className="px-4 py-2 text-xs tabular-nums-ledger text-[#09090B]">
                        {entry.app ?? "anonim"}
                      </td>
                      <td className="px-4 py-2 text-xs tabular-nums-ledger text-[#57534E]">
                        {entry.endpoint ?? "-"}
                      </td>
                      <td className="px-4 py-2">
                        <StatusChip tone={tone}>{statusNum}</StatusChip>
                      </td>
                      <td className="px-4 py-2 text-right text-xs tabular-nums-ledger text-[#57534E]">
                        {entry.latency_ms != null ? `${entry.latency_ms.toFixed(1)} ms` : "-"}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </Sheet>
    </div>
  );
}
