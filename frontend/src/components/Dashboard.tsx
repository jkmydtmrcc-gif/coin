import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, Download, Radio } from "lucide-react";
import { AlertsTable, type AlertRow } from "@/components/AlertsTable";
import { ControlsPanel } from "@/components/ControlsPanel";
import { LogsPanel, type LogRow } from "@/components/LogsPanel";
import { ModeToggle, PaperLiveToggle, ThemeToggle } from "@/components/ModeToggle";
import { PnLChart, type MergedPnLRow } from "@/components/PnLChart";
import { PositionsTable, type PositionRow } from "@/components/PositionsTable";
import { SettingsCard } from "@/components/SettingsCard";
import { StatsStrip, type StatsBucket } from "@/components/StatsStrip";
import { Card, CardContent } from "@/components/ui/card";
import { useDashboardSocket } from "@/hooks/useWebSocket";
import { apiBase } from "@/lib/utils";

type DashboardState = {
  auto_mode: boolean;
  alert_only_mode: boolean;
  kill_switch: boolean;
  paper_mode: boolean;
  total_sol_wallet: number;
  max_sol_per_trade: number;
  risk_percent_per_trade: number;
  computed_trade_size_sol: number;
  daily_loss_limit_sol: number;
  daily_realized_pnl_sol: number;
  open_positions: number;
  dry_run_swaps: boolean;
};

type ChartBoth = {
  series: { day: string; dayPnl: number; cumulative: number }[];
  cumulative_total: number;
  paper: { series: { day: string; dayPnl: number; cumulative: number }[]; cumulative_total: number };
  live: { series: { day: string; dayPnl: number; cumulative: number }[]; cumulative_total: number };
  mode: string;
};

const emptyStats: StatsBucket = {
  trades: 0,
  wins: 0,
  losses: 0,
  win_rate_pct: 0,
  avg_win_sol: 0,
  avg_loss_sol: 0,
  total_realized_pnl_sol: 0,
  roi_pct: 0,
};

function mergeChart(ch: ChartBoth): { merged: MergedPnLRow[]; totals: { paper: number; live: number; all: number } } {
  const n = ch.series.length;
  const merged: MergedPnLRow[] = [];
  for (let i = 0; i < n; i++) {
    merged.push({
      day: ch.series[i].day,
      dayPnl: ch.series[i].dayPnl,
      totalCum: ch.series[i].cumulative,
      paperCum: ch.paper.series[i]?.cumulative ?? 0,
      liveCum: ch.live.series[i]?.cumulative ?? 0,
    });
  }
  return {
    merged,
    totals: {
      paper: ch.paper.cumulative_total,
      live: ch.live.cumulative_total,
      all: ch.cumulative_total,
    },
  };
}

async function j<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${apiBase()}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<T>;
}

export function Dashboard({ dark, onToggleTheme }: { dark: boolean; onToggleTheme: () => void }) {
  const [state, setState] = useState<DashboardState | null>(null);
  const [alerts, setAlerts] = useState<AlertRow[]>([]);
  const [positions, setPositions] = useState<PositionRow[]>([]);
  const [logs, setLogs] = useState<LogRow[]>([]);
  const [logLevel, setLogLevel] = useState("");
  const [stats, setStats] = useState<{ paper: StatsBucket; live: StatsBucket; all: StatsBucket }>({
    paper: emptyStats,
    live: emptyStats,
    all: emptyStats,
  });
  const [chart, setChart] = useState<{ merged: MergedPnLRow[]; totals: { paper: number; live: number; all: number } }>(
    {
      merged: [],
      totals: { paper: 0, live: 0, all: 0 },
    }
  );

  const refresh = useCallback(async () => {
    const logQ = logLevel ? `&level=${encodeURIComponent(logLevel)}` : "";
    const [st, al, pos, lg, ch, stt] = await Promise.all([
      j<DashboardState>("/api/state"),
      j<AlertRow[]>("/api/alerts?limit=80"),
      j<PositionRow[]>("/api/positions?mode=current"),
      j<LogRow[]>(`/api/logs?limit=200${logQ}`),
      j<ChartBoth>("/api/pnl_chart?days=30&mode=both"),
      j<{ paper: StatsBucket; live: StatsBucket; all: StatsBucket }>("/api/stats"),
    ]);
    setState(st);
    setAlerts(al);
    setPositions(pos);
    setLogs(lg);
    setChart(mergeChart(ch));
    setStats(stt);
  }, [logLevel]);

  useEffect(() => {
    refresh().catch(console.error);
    const id = window.setInterval(() => refresh().catch(console.error), 8000);
    return () => window.clearInterval(id);
  }, [refresh]);

  const onWs = useCallback(
    (msg: Record<string, unknown>) => {
      if (msg.type === "hello" && msg.state && typeof msg.state === "object") {
        setState(msg.state as DashboardState);
        return;
      }
      if (
        msg.type === "alert" ||
        msg.type === "log" ||
        msg.type === "state_patch" ||
        msg.type === "rug_reject" ||
        msg.type === "position_open"
      ) {
        refresh().catch(console.error);
      }
    },
    [refresh]
  );

  const { connected } = useDashboardSocket(onWs, true);

  const execMode: "auto" | "alert" = useMemo(() => (state?.auto_mode ? "auto" : "alert"), [state?.auto_mode]);
  const bookMode: "paper" | "live" = useMemo(() => (state?.paper_mode ? "paper" : "live"), [state?.paper_mode]);

  const setExecMode = async (m: "auto" | "alert") => {
    await j("/api/state", {
      method: "PATCH",
      body: JSON.stringify({
        auto_mode: m === "auto",
        alert_only_mode: m === "alert",
      }),
    });
    await refresh();
  };

  const setBookMode = async (m: "paper" | "live") => {
    await j("/api/state", {
      method: "PATCH",
      body: JSON.stringify({ paper_mode: m === "paper" }),
    });
    await refresh();
  };

  const saveLimits = async (maxSol: number, dailyLoss: number) => {
    await j("/api/state", {
      method: "PATCH",
      body: JSON.stringify({ max_sol_per_trade: maxSol, daily_loss_limit_sol: dailyLoss }),
    });
    await refresh();
  };

  const saveSettings = async (next: {
    totalSolWallet: number;
    maxSolPerTrade: number;
    riskPercentPerTrade: number;
  }) => {
    await j("/api/state", {
      method: "PATCH",
      body: JSON.stringify({
        total_sol_wallet: next.totalSolWallet,
        max_sol_per_trade: Math.min(2.0, next.maxSolPerTrade),
        risk_percent_per_trade: Math.max(1.0, Math.min(5.0, next.riskPercentPerTrade)),
      }),
    });
    await refresh();
  };

  const kill = async () => {
    await j("/api/kill_switch", { method: "POST" });
    await refresh();
  };

  const csvHref = `${apiBase()}/api/export/trades.csv?scope=all`;

  const realized = state?.daily_realized_pnl_sol ?? 0;
  const unrealizedSum = positions.reduce((a, p) => a + p.unrealized_pnl_sol, 0);

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-card/60 px-3 py-1 text-xs text-foreground/60">
            <Activity className="h-3.5 w-3.5 text-primary" />
            MemeGuard Sniper Pro · Pro Paper Engine
          </div>
          <h1 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">Command center</h1>
          <p className="mt-2 max-w-2xl text-sm text-foreground/65">
            PumpPortal, MemeGuard + rug layers, smart microstructure exits, Jupiter (Live), SQLite ledger, CSV export,
            Telegram.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            href={csvHref}
            className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-card px-3 text-xs font-medium text-foreground hover:bg-muted/80"
          >
            <Download className="h-4 w-4" />
            Export CSV
          </a>
          <div
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs ${
              connected
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                : "border-rose-500/30 bg-rose-500/10 text-rose-300"
            }`}
          >
            <Radio className="h-3.5 w-3.5" />
            WS {connected ? "live" : "…"}
          </div>
          <ThemeToggle dark={dark} onToggle={onToggleTheme} />
        </div>
      </header>

      <StatsStrip paper={stats.paper} live={stats.live} all={stats.all} />

      <SettingsCard
        totalSolWallet={state?.total_sol_wallet ?? 10}
        maxSolPerTrade={state?.max_sol_per_trade ?? 0.5}
        riskPercentPerTrade={state?.risk_percent_per_trade ?? 5}
        computedTradeSizeSol={state?.computed_trade_size_sol ?? 0.5}
        onSave={saveSettings}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardContent className="space-y-5 p-5">
            <PaperLiveToggle mode={bookMode} onChange={setBookMode} disabled={state?.kill_switch} />
            <ModeToggle mode={execMode} onChange={setExecMode} disabled={state?.kill_switch} />
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-border bg-muted/20 p-4">
                <div className="text-xs text-foreground/50">Open ({bookMode})</div>
                <div className="mt-1 text-2xl font-semibold">{state?.open_positions ?? "—"}</div>
              </div>
              <div className="rounded-xl border border-border bg-muted/20 p-4">
                <div className="text-xs text-foreground/50">Daily realized (combined)</div>
                <div className={`mt-1 text-2xl font-semibold ${realized >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {realized >= 0 ? "+" : ""}
                  {realized.toFixed(4)} SOL
                </div>
              </div>
              <div className="rounded-xl border border-border bg-muted/20 p-4">
                <div className="text-xs text-foreground/50">Unrealized (active book)</div>
                <div className={`mt-1 text-2xl font-semibold ${unrealizedSum >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {unrealizedSum >= 0 ? "+" : ""}
                  {unrealizedSum.toFixed(4)} SOL
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
        <ControlsPanel
          maxSol={state?.max_sol_per_trade ?? 0.5}
          dailyLoss={state?.daily_loss_limit_sol ?? 2.5}
          onSave={saveLimits}
          onKill={kill}
          killSwitch={state?.kill_switch ?? false}
          dryRun={state?.dry_run_swaps ?? false}
        />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <AlertsTable rows={alerts} />
        <PositionsTable rows={positions} />
      </div>

      <PnLChart merged={chart.merged} totals={chart.totals} />
      <LogsPanel rows={logs} level={logLevel} onLevelChange={setLogLevel} />
    </div>
  );
}
