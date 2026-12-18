import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import {
  api,
  type GovernanceResponse,
  type IndicatorsResponse,
  type TelemetryResponse,
} from "@/lib/api";
import {
  SPRING_CRITICALLY_DAMPED,
  SPRING_MOMENTUM,
  projectMomentum,
  rubberband,
} from "@/lib/physics";
import { AssistantWorkspace } from "@/components/AssistantWorkspace";
import { IndicatorsWorkspace } from "@/components/IndicatorsWorkspace";
import { SecurityTelemetryWorkspace } from "@/components/SecurityTelemetryWorkspace";
import { SegmentedControl, StatusChip } from "@/components/ui/primitives";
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
  shortLabel: string;
  desc: string;
  Icon: typeof IconMessageSquareText;
}[] = [
  {
    id: "assistant",
    label: "Asisten & Governance",
    shortLabel: "Asisten",
    desc: "Tanya-jawab, sitasi, as-of",
    Icon: IconMessageSquareText,
  },
  {
    id: "indicators",
    label: "Indikator & Outbox",
    shortLabel: "Indikator",
    desc: "Decimal I1-I5 & :8099 sync",
    Icon: IconCalculator,
  },
  {
    id: "security",
    label: "Keamanan & Telemetri",
    shortLabel: "Keamanan",
    desc: "Probe 401, RSS, TTFT, log",
    Icon: IconShieldCheck,
  },
];

const DRAWER_WIDTH = 264;

export function App() {
  const [activeTab, setActiveTab] = useState<WorkspaceId>("assistant");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  // 1:1 Pointer-driven mobile drawer tracking (Apple §2, §5, §6, §9)
  const [dragOffsetX, setDragOffsetX] = useState<number | null>(null);
  const pointerTrackerRef = useRef<{
    startX: number;
    lastX: number;
    lastTime: number;
    velocityPxPerSec: number;
  } | null>(null);

  const [governance, setGovernance] = useState<GovernanceResponse | null>(null);
  const [indicators, setIndicators] = useState<IndicatorsResponse | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const mobileTriggerRef = useRef<HTMLButtonElement | null>(null);

  const refreshGovernance = useCallback(async () => {
    try {
      setGovernance(await api.governance());
      setLoadError(null);
    } catch (err) {
      setLoadError(
        err instanceof Error
          ? `Gagal memuat registri dokumen: ${err.message}`
          : "Gagal menghubungi backend :8001."
      );
    }
  }, []);

  const refreshIndicators = useCallback(async () => {
    try {
      setIndicators(await api.indicators());
      setLoadError(null);
    } catch (err) {
      setLoadError(
        err instanceof Error
          ? `Gagal memuat data indikator: ${err.message}`
          : "Gagal menghubungi backend :8001."
      );
    }
  }, []);

  const refreshTelemetry = useCallback(async () => {
    try {
      setTelemetry(await api.telemetry());
    } catch (err) {
      setLoadError(
        err instanceof Error
          ? `Gagal memuat telemetri: ${err.message}`
          : "Gagal menghubungi backend :8001."
      );
    }
  }, []);

  useEffect(() => {
    if (!mobileNavOpen) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setMobileNavOpen(false);
        mobileTriggerRef.current?.focus();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen]);

  useEffect(() => {
    void refreshGovernance();
    void refreshIndicators();
    void refreshTelemetry();
    const timer = window.setInterval(() => {
      void refreshTelemetry();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [refreshGovernance, refreshIndicators, refreshTelemetry]);

  function handleDrawerPointerDown(e: React.PointerEvent<HTMLElement>) {
    e.currentTarget.setPointerCapture(e.pointerId);
    const now = performance.now();
    pointerTrackerRef.current = {
      startX: e.clientX,
      lastX: e.clientX,
      lastTime: now,
      velocityPxPerSec: 0,
    };
    setDragOffsetX(0);
  }

  function handleDrawerPointerMove(e: React.PointerEvent<HTMLElement>) {
    const tracker = pointerTrackerRef.current;
    if (!tracker) return;
    const now = performance.now();
    const dt = Math.max(1, now - tracker.lastTime);
    const instVel = ((e.clientX - tracker.lastX) / dt) * 1000;
    tracker.velocityPxPerSec = tracker.velocityPxPerSec * 0.4 + instVel * 0.6;
    tracker.lastX = e.clientX;
    tracker.lastTime = now;

    const rawDelta = e.clientX - tracker.startX;
    // Rubber-band past the open edge (right), 1:1 tracking toward close edge (left)
    const offset = rawDelta > 0 ? rubberband(rawDelta, DRAWER_WIDTH) : Math.max(-DRAWER_WIDTH, rawDelta);
    setDragOffsetX(offset);
  }

  function handleDrawerPointerUp() {
    const tracker = pointerTrackerRef.current;
    if (!tracker) return;
    const current = dragOffsetX ?? 0;
    const projected = current + projectMomentum(tracker.velocityPxPerSec, 0.992);
    pointerTrackerRef.current = null;
    setDragOffsetX(null);
    if (projected < -DRAWER_WIDTH * 0.42 || tracker.velocityPxPerSec < -450) {
      setMobileNavOpen(false);
    }
  }

  const portBadges = [
    { key: "llama_chat", label: ":8081 Chat", ok: telemetry?.ports?.llama_chat?.ok ?? false },
    { key: "llama_embed", label: ":8082 Embed", ok: telemetry?.ports?.llama_embed?.ok ?? false },
    { key: "gateway", label: ":8000 Gateway", ok: telemetry?.ports?.gateway?.ok ?? false },
    { key: "api_tiruan", label: ":8099 Mock API", ok: telemetry?.ports?.api_tiruan?.ok ?? false },
  ];

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen bg-[#F5F5F7] text-[#1D1D1F] flex flex-col">
        {/* Floating Translucent Chrome Top Bar (52px sticky, content scrolls underneath) */}
        <header className="apple-chrome-bar sticky top-0 z-30 h-[52px] px-4 lg:px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              ref={mobileTriggerRef}
              type="button"
              onClick={() => setMobileNavOpen((v) => !v)}
              aria-label="Toggle navigasi"
              aria-expanded={mobileNavOpen}
              className="apple-pressable lg:hidden min-h-[44px] min-w-[44px] inline-flex items-center justify-center rounded-[8px] border border-black/[0.08] bg-white/80 text-[#57534E] hover:bg-white cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E]"
            >
              {mobileNavOpen ? <IconX className="h-4 w-4" /> : <IconMenu className="h-4 w-4" />}
            </button>
            <div className="flex items-center gap-2 min-w-0">
              <IconActivity className="h-4 w-4 text-[#0F766E] shrink-0" />
              <span className="truncate text-sm font-semibold tracking-[-0.01em] text-[#1D1D1F]">
                Tata Private AI Server
              </span>
              <span className="hidden sm:inline apple-caption tabular-nums-ledger text-[#6E6E73]">
                :8001
              </span>
            </div>
          </div>

          <div className="hidden xl:block">
            <SegmentedControl
              value={activeTab}
              onChange={setActiveTab}
              options={NAV_ITEMS.map((item) => ({ id: item.id, label: item.shortLabel }))}
            />
          </div>

          <div className="flex items-center gap-2 overflow-x-auto">
            <div className="hidden md:flex items-center gap-1.5">
              {portBadges.map((p) => (
                <span
                  key={p.key}
                  className="inline-flex items-center gap-1.5 rounded-[7px] border border-black/[0.08] bg-white/70 px-2 py-0.5 apple-caption tabular-nums-ledger text-[#57534E]"
                >
                  <span
                    className={cn(
                      "h-2 w-2 rounded-full transition-colors",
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
          {/* Desktop Translucent Source List Sidebar */}
          <aside className="apple-chrome-sidebar hidden lg:flex w-[252px] shrink-0 flex-col justify-between p-4 sticky top-[52px] h-[calc(100vh-52px)]">
            <nav aria-label="Ruang Kerja Utama" className="space-y-1">
              {NAV_ITEMS.map(({ id, label, desc, Icon }) => {
                const active = activeTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setActiveTab(id)}
                    className={cn(
                      "apple-pressable relative w-full rounded-[10px] px-3 py-2.5 text-left flex items-start gap-2.5 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E]",
                      active ? "text-[#0F766E]" : "text-[#1D1D1F] hover:bg-black/[0.04]"
                    )}
                  >
                    {active && (
                      <motion.span
                        layoutId="sidebar-active-pill"
                        transition={SPRING_CRITICALLY_DAMPED}
                        className="absolute inset-0 -z-10 rounded-[10px] border border-[#99F6E4] bg-white shadow-[0_1px_3px_rgba(0,0,0,0.05)]"
                      />
                    )}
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
                          active ? "font-semibold text-[#0F766E]" : "font-medium text-[#1D1D1F]"
                        )}
                      >
                        {label}
                      </span>
                      <span className="block apple-caption text-[#57534E]">{desc}</span>
                    </span>
                  </button>
                );
              })}
            </nav>

            <div className="border-t border-black/[0.08] pt-4 apple-caption text-[#6E6E73] space-y-1">
              <div className="font-medium text-[#57534E]">Batas Keamanan Lokal</div>
              <p className="leading-relaxed">
                Kunci <code className="text-[11px]">app_dokumen</code> disimpan ketat di backend{" "}
                <code className="text-[11px]">:8001</code> dan tidak pernah dikirim ke browser.
              </p>
            </div>
          </aside>

          {/* Mobile 1:1 Pointer-Draggable Drawer */}
          <AnimatePresence>
            {mobileNavOpen && (
              <>
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.18 }}
                  onClick={() => {
                    setMobileNavOpen(false);
                    mobileTriggerRef.current?.focus();
                  }}
                  className="fixed inset-0 top-[52px] z-20 bg-black/20 lg:hidden"
                />
                <motion.aside
                  initial={{ x: -DRAWER_WIDTH }}
                  animate={{ x: dragOffsetX ?? 0 }}
                  exit={{ x: -DRAWER_WIDTH }}
                  transition={dragOffsetX !== null ? { duration: 0 } : SPRING_MOMENTUM}
                  onPointerDown={handleDrawerPointerDown}
                  onPointerMove={handleDrawerPointerMove}
                  onPointerUp={handleDrawerPointerUp}
                  onPointerCancel={handleDrawerPointerUp}
                  style={{ touchAction: "pan-y", width: DRAWER_WIDTH }}
                  className="apple-chrome-sidebar fixed inset-y-[52px] left-0 z-30 p-4 shadow-2xl lg:hidden"
                >
                  <nav aria-label="Navigasi Mobile" className="space-y-1.5">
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
                            "apple-pressable w-full rounded-[10px] px-3 py-2.5 text-left flex items-start gap-2.5 cursor-pointer",
                            active
                              ? "border border-[#99F6E4] bg-white text-[#0F766E] shadow-xs"
                              : "text-[#1D1D1F] hover:bg-black/[0.04]"
                          )}
                        >
                          <Icon className="mt-0.5 h-4 w-4 shrink-0" />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium">{label}</span>
                            <span className="block apple-caption text-[#57534E]">{desc}</span>
                          </span>
                        </button>
                      );
                    })}
                  </nav>
                </motion.aside>
              </>
            )}
          </AnimatePresence>

          {/* Active Workspace with Critically Damped Cross-Fade */}
          <main className="flex-1 min-w-0 p-5 lg:p-8 max-w-[1360px]">
            {loadError && (
              <div
                role="alert"
                className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[#FDA4AF] bg-[#FFE4E6]/80 px-4 py-2.5 text-sm text-[#BE123C]"
              >
                <span>{loadError}</span>
                <button
                  type="button"
                  onClick={() => {
                    void refreshGovernance();
                    void refreshIndicators();
                    void refreshTelemetry();
                  }}
                  className="rounded-[7px] border border-[#FDA4AF] bg-white px-3 py-1 text-xs font-medium text-[#BE123C] hover:bg-[#FFE4E6]"
                >
                  Coba Lagi
                </button>
              </div>
            )}
            <AnimatePresence mode="wait">
              <motion.div
                key={activeTab}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -3 }}
                transition={SPRING_CRITICALLY_DAMPED}
              >
                {activeTab === "assistant" && (
                  <AssistantWorkspace
                    governance={governance}
                    onRefreshGovernance={refreshGovernance}
                  />
                )}
                {activeTab === "indicators" && (
                  <IndicatorsWorkspace data={indicators} onRefresh={refreshIndicators} />
                )}
                {activeTab === "security" && (
                  <SecurityTelemetryWorkspace
                    telemetry={telemetry}
                    onRefreshTelemetry={refreshTelemetry}
                  />
                )}
              </motion.div>
            </AnimatePresence>
          </main>
        </div>
      </div>
    </MotionConfig>
  );
}

export default App;
