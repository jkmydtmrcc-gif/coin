import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export type StatsBucket = {
  trades: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  avg_win_sol: number;
  avg_loss_sol: number;
  total_realized_pnl_sol: number;
  roi_pct: number;
};

export function StatsStrip({ paper, live, all }: { paper: StatsBucket; live: StatsBucket; all: StatsBucket }) {
  const Cell = ({ label, s }: { label: string; s: StatsBucket }) => (
    <div className="rounded-xl border border-border bg-muted/15 p-4">
      <div className="text-xs font-medium text-foreground/50">{label}</div>
      <div className={cn("mt-1 text-xl font-semibold", s.total_realized_pnl_sol >= 0 ? "text-emerald-400" : "text-rose-400")}>
        {s.total_realized_pnl_sol >= 0 ? "+" : ""}
        {s.total_realized_pnl_sol.toFixed(4)} SOL
      </div>
      <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-foreground/65">
        <span>Trades</span>
        <span className="text-right">{s.trades}</span>
        <span>Win rate</span>
        <span className="text-right">{s.win_rate_pct.toFixed(1)}%</span>
        <span>Avg W / L</span>
        <span className="text-right">
          {s.avg_win_sol.toFixed(3)} / {s.avg_loss_sol.toFixed(3)}
        </span>
        <span>ROI</span>
        <span className="text-right">{s.roi_pct >= 0 ? "+" : ""}
          {s.roi_pct.toFixed(2)}%</span>
      </div>
    </div>
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle>Performance stats — realized only</CardTitle>
        <p className="text-xs text-foreground/55">Lifetime buckets from SQLite closed trades (SIM separated from LIVE).</p>
      </CardHeader>
      <CardContent className="grid gap-4 md:grid-cols-3">
        <Cell label="Paper (sim)" s={paper} />
        <Cell label="Live (wallet)" s={live} />
        <Cell label="Total combined" s={all} />
      </CardContent>
    </Card>
  );
}
