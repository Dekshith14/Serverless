import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Boxes,
  Gauge,
  ListChecks,
  Menu,
  Moon,
  Sun,
  X,
} from "lucide-react";
import { api } from "./api";
import { BenchmarksView } from "./components/BenchmarksView";
import { ExecutionsView } from "./components/ExecutionsView";
import { FunctionsView } from "./components/FunctionsView";
import { OverviewView } from "./components/OverviewView";
import type {
  ExecutionRecord,
  RuntimeCapabilitiesResponse,
  ServerlessFunction,
  SystemMetrics,
} from "./types";

type NavTab = "overview" | "functions" | "benchmarks" | "executions";

export function App() {
  const [tab, setTab] = useState<NavTab>("overview");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">(() => {
    const saved = localStorage.getItem("serverless_theme");
    return saved === "light" ? "light" : "dark";
  });
  const [functions, setFunctions] = useState<ServerlessFunction[]>([]);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove("dark", "light");
    root.classList.add(theme);
    localStorage.setItem("serverless_theme", theme);
  }, [theme]);

  const logoSrc =
    theme === "dark"
      ? "/serverless-lockup-dark.svg"
      : "/serverless-lockup-light.svg";
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null);
  const [capabilities, setCapabilities] =
    useState<RuntimeCapabilitiesResponse | null>(null);
  const [recentExecutions, setRecentExecutions] = useState<ExecutionRecord[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [fnList, sysMetrics, caps, execs] = await Promise.all([
        api.listFunctions(),
        api.getSystemMetrics(),
        api.getRuntimes(),
        api.getExecutions({ limit: 12 }),
      ]);
      setFunctions(fnList);
      setMetrics(sysMetrics);
      setCapabilities(caps);
      setRecentExecutions(execs.items);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to reach backend API"
      );
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const navItems: Array<{
    id: NavTab;
    label: string;
    icon: typeof Activity;
  }> = [
    { id: "overview", label: "Overview", icon: Activity },
    { id: "functions", label: "Functions", icon: Boxes },
    { id: "benchmarks", label: "Benchmarks", icon: Gauge },
    { id: "executions", label: "Executions", icon: ListChecks },
  ];

  const availableCount = capabilities
    ? Object.values(capabilities.runtimes).filter((r) => r.available).length
    : 0;

  return (
    <div className="min-h-screen flex bg-canvas text-ink-primary">
      {/* Mobile top bar */}
      <div className="lg:hidden fixed top-0 inset-x-0 z-30 h-14 bg-sidebar hairline-b px-4 flex items-center justify-between">
        <img
          src={logoSrc}
          alt="Serverless"
          className="h-8 w-auto"
        />
        <button
          onClick={() => setMobileNavOpen(!mobileNavOpen)}
          className="btn-secondary h-9 w-9 rounded-[8px] flex items-center justify-center"
          aria-label="Toggle navigation"
        >
          {mobileNavOpen ? <X size={16} /> : <Menu size={16} />}
        </button>
      </div>

      {/* Sidebar */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-20 h-screen w-[248px] shrink-0 bg-sidebar hairline-r flex flex-col justify-between p-4 transition-transform duration-200 ease-instrument ${
          mobileNavOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        }`}
      >
        <div>
          <div className="h-10 px-1 flex items-center">
            <img
              src={logoSrc}
              alt="Serverless"
              className="h-9 w-auto"
            />
          </div>

          <div className="mt-6">
            <div className="px-3 mb-2 text-[12px] text-ink-muted">
              Workspace
            </div>
            <nav className="space-y-1">
              {navItems.map((item) => {
                const Icon = item.icon;
                const active = tab === item.id;
                return (
                  <button
                    key={item.id}
                    onClick={() => {
                      setTab(item.id);
                      setMobileNavOpen(false);
                    }}
                    className={`w-full h-9 px-3 rounded-[8px] flex items-center gap-2.5 text-[14px] transition-colors ${
                      active
                        ? "bg-raised text-ink-primary font-medium shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
                        : "text-ink-secondary hover:text-ink-primary hover:bg-raised/40"
                    }`}
                  >
                    <span className="w-5 h-5 flex items-center justify-center shrink-0">
                      <Icon
                        size={16}
                        strokeWidth={1.5}
                        className={active ? "text-accent" : "text-ink-muted"}
                      />
                    </span>
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </nav>
          </div>
        </div>

        {/* Footer telemetry summary */}
        <div className="p-3 rounded-[10px] bg-card hairline space-y-2">
          <div className="flex items-center justify-between text-[12px]">
            <span className="text-ink-secondary">Runtimes ready</span>
            <span className="font-mono tabular-nums text-ink-primary">
              {availableCount}/3
            </span>
          </div>
          <div className="flex items-center justify-between text-[12px]">
            <span className="text-ink-secondary">API docs</span>
            <a
              href="/docs"
              target="_blank"
              rel="noreferrer"
              className="font-mono text-accent hover:underline"
            >
              /docs
            </a>
          </div>
          <div className="pt-2 hairline-t flex items-center justify-between text-[12px]">
            <span className="text-ink-secondary">Theme</span>
            <button
              type="button"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              className="btn-secondary h-7 px-2.5 rounded-[6px] text-[12px] inline-flex items-center gap-1.5"
            >
              {theme === "dark" ? (
                <>
                  <Sun size={13} strokeWidth={1.5} />
                  <span>Light</span>
                </>
              ) : (
                <>
                  <Moon size={13} strokeWidth={1.5} />
                  <span>Dark</span>
                </>
              )}
            </button>
          </div>
        </div>
      </aside>

      {/* Main fluid column */}
      <main className="flex-1 min-w-0 pt-14 lg:pt-0">
        <div className="max-w-[1440px] mx-auto px-6 lg:px-8 py-6 lg:py-8">
          {error && (
            <div className="mb-6 p-4 rounded-[10px] bg-negative/10 hairline text-[13px] text-negative">
              {error}
            </div>
          )}

          {tab === "overview" && (
            <OverviewView
              metrics={metrics}
              capabilities={capabilities}
              recentExecutions={recentExecutions}
              onNavigate={(next) => setTab(next)}
            />
          )}

          {tab === "functions" && (
            <FunctionsView
              functions={functions}
              capabilities={capabilities}
              onRefresh={refreshAll}
            />
          )}

          {tab === "benchmarks" && (
            <BenchmarksView
              functions={functions}
              capabilities={capabilities}
            />
          )}

          {tab === "executions" && <ExecutionsView functions={functions} />}
        </div>
      </main>
    </div>
  );
}

export default App;
