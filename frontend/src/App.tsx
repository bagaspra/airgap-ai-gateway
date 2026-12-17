import { useCallback, useEffect, useState } from "react";
import {
  api,
  type GovernanceResponse,
  type IndicatorsResponse,
  type TelemetryResponse,
} from "@/lib/api";
import { AssistantWorkspace } from "@/components/AssistantWorkspace";
import { IndicatorsWorkspace } from "@/components/IndicatorsWorkspace";
import { SecurityTelemetryWorkspace } from "@/components/SecurityTelemetryWorkspace";
import { StatusChip } from "@/components/ui/primitives";
import {
  IconActivity,
  IconCalculator,
  IconMenu,
  IconMessageSquareText,
  IconShieldCheck,
  IconX,
} from "@/components/icons/LucideIcons";
import { cn } from "@/lib/utils";

type WorkspaceId = "assistant" | "indicators" | "security";

const NAV_ITEMS: {
  id: WorkspaceId;
  label: string;
  desc: string;
  Icon: typeof IconMessageSquareText;
}[] = [
  {
    id: "assistant",
    label: "Asisten & Governance",
    desc: "Tanya-jawab, sitasi, as-of",
    Icon: IconMessageSquareText,
  },
  {
    id: "indicators",
    label: "Indikator & Outbox",
    desc: "Decimal I1-I5 & :8099 sync",
    Icon: IconCalculator,
  },
  {
    id: "security",
    label: "Keamanan & Telemetri",
    desc: "Probe 401, RSS, TTFT, log",
    Icon: IconShieldCheck,
  },
];

export function App() {
  const [activeTab, setActiveTab] = useState<WorkspaceId>("assistant");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const [governance, setGovernance] = useState<GovernanceResponse | null>(null);
  const [indicators, setIndicators] = useState<IndicatorsResponse | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryResponse | null>(null);

  const refreshGovernance = useCallback(async () => {
    try {
      setGovernance(await api.governance());
    } catch {
      // ignore background refresh error
    }
  }, []);

  const refreshIndicators = useCallback(async () => {
    try {
      setIndicators(await api.indicators());
    } catch {
      // ignore background refresh error
    }
  }, []);

  const refreshTelemetry = useCallback(async () => {
    try {
      setTelemetry(await api.telemetry());
    } catch {
      // ignore background refresh error
    }
  }, []);

  useEffect(() => {
    void refreshGovernance();
    void refreshIndicators();
    void refreshTelemetry();
    const timer = window.setInterval(() => {
      void refreshTelemetry();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [refreshGovernance, refreshIndicators, refreshTelemetry]);

  const portBadges = [
    { key: "llama_chat", label: ":8081 Chat", ok: telemetry?.ports?.llama_chat?.ok ?? false },
    { key: "llama_embed", label: ":8082 Embed", ok: telemetry?.ports?.llama_embed?.ok ?? false },
    { key: "gateway", label: ":8000 Gateway", ok: telemetry?.ports?.gateway?.ok ?? false },
    { key: "api_tiruan", label: ":8099 Mock API", ok: telemetry?.ports?.api_tiruan?.ok ?? false },
  ];

  return (
    <div className="min-h-screen bg-[#FAFAF9] text-[#09090B] flex flex-col">
      {/* Top Live Status Bar (52px sticky) */}
      <header className="sticky top-0 z-30 h-[52px] border-b border-[#E7E5E4] bg-white px-4 lg:px-6 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => setMobileNavOpen((v) => !v)}
            aria-label="Toggle navigasi"
            className="lg:hidden rounded-[6px] border border-[#E7E5E4] p-1.5 text-[#57534E] hover:bg-[#F5F5F4] cursor-pointer"
          >
            {mobileNavOpen ? <IconX className="h-4 w-4" /> : <IconMenu className="h-4 w-4" />}
          </button>
          <div className="flex items-center gap-2 min-w-0">
            <IconActivity className="h-4 w-4 text-[#0F766E] shrink-0" />
            <span className="truncate text-sm font-semibold tracking-[-0.01em] text-[#09090B]">
              Tata Private AI Server
            </span>
            <span className="hidden sm:inline text-xs tabular-nums-ledger text-[#78716C]">
              :8001 Console
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2 overflow-x-auto">
          <div className="hidden md:flex items-center gap-1.5">
            {portBadges.map((p) => (
              <span
                key={p.key}
                className="inline-flex items-center gap-1.5 rounded-[4px] border border-[#E7E5E4] bg-[#FAFAF9] px-2 py-0.5 text-xs tabular-nums-ledger text-[#57534E]"
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full",
                    p.ok ? "bg-[#15803D]" : "bg-[#D6D3D1]"
                  )}
                />
                {p.label}
              </span>
            ))}
          </div>
          <StatusChip tone="teal">OFFLINE AIR-GAPPED</StatusChip>
        </div>
      </header>

      {/* Main App Shell */}
      <div className="flex flex-1 min-h-0">
        {/* Left Navigation Rail (248px desktop, drawer on mobile) */}
        <aside
          className={cn(
            "w-[248px] shrink-0 border-r border-[#E7E5E4] bg-[#FAFAF9] p-4",
            mobileNavOpen
              ? "fixed inset-y-[52px] left-0 z-20 block shadow-lg lg:static lg:shadow-none"
              : "hidden lg:block"
          )}
        >
          <nav aria-label="Ruang Kerja Utama" className="space-y-1.5">
            {NAV_ITEMS.map(({ id, label, desc, Icon }) => {
              const active = activeTab === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setActiveTab(id);
                    setMobileNavOpen(false);
                  }}
                  className={cn(
                    "w-full rounded-[6px] border px-3 py-2.5 text-left transition-colors duration-150 flex items-start gap-2.5 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E]",
                    active
                      ? "border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]"
                      : "border-transparent bg-transparent text-[#09090B] hover:bg-[#F5F5F4]"
                  )}
                >
                  <Icon
                    className={cn(
                      "mt-0.5 h-4 w-4 shrink-0",
                      active ? "text-[#0F766E]" : "text-[#57534E]"
                    )}
                  />
                  <span className="min-w-0">
                    <span
                      className={cn(
                        "block text-sm",
                        active ? "font-semibold text-[#0F766E]" : "font-medium text-[#09090B]"
                      )}
                    >
                      {label}
                    </span>
                    <span className="block text-xs text-[#57534E]">{desc}</span>
                  </span>
                </button>
              );
            })}
          </nav>

          <div className="mt-6 border-t border-[#E7E5E4] pt-4 text-xs text-[#78716C] space-y-1">
            <div className="font-medium text-[#57534E]">Batas Keamanan Lokal</div>
            <p className="leading-relaxed">
              Kunci <code className="text-[11px]">app_dokumen</code> disimpan ketat di backend{" "}
              <code className="text-[11px]">:8001</code> dan tidak pernah dikirim ke browser.
            </p>
          </div>
        </aside>

        {/* Active Workspace */}
        <main className="flex-1 min-w-0 p-5 lg:p-8 max-w-[1360px]">
          {activeTab === "assistant" && (
            <AssistantWorkspace
              governance={governance}
              onRefreshGovernance={refreshGovernance}
            />
          )}
          {activeTab === "indicators" && (
            <IndicatorsWorkspace
              data={indicators}
              onRefresh={refreshIndicators}
            />
          )}
          {activeTab === "security" && (
            <SecurityTelemetryWorkspace
              telemetry={telemetry}
              onRefreshTelemetry={refreshTelemetry}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
