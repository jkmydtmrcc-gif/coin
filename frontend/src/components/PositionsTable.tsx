import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export type PositionRow = {
  id: number;
  mint: string;
  symbol: string;
  entry_sol: number;
  entry_price_usd: number;
  current_price_usd: number;
  unrealized_pnl_sol: number;
  unrealized_pct: number;
  sold_fraction: number;
  opened_at: string;
  is_paper?: boolean;
};

export function PositionsTable({ rows }: { rows: PositionRow[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Active Positions</CardTitle>
        <p className="text-xs text-foreground/55">
          Unrealized PnL is a linear mark on Dex spot price (not path-dependent).
        </p>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="w-full min-w-[840px] text-left text-sm">
          <thead>
            <tr className="border-b border-border text-xs uppercase tracking-wide text-foreground/50">
              <th className="pb-2 pr-3">Book</th>
              <th className="pb-2 pr-3">Symbol</th>
              <th className="pb-2 pr-3">Entry SOL</th>
              <th className="pb-2 pr-3">Entry $</th>
              <th className="pb-2 pr-3">Mark $</th>
              <th className="pb-2 pr-3">uPnL SOL</th>
              <th className="pb-2 pr-3">uPnL %</th>
              <th className="pb-2">Sold %</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-8 text-center text-foreground/50">
                  No open positions
                </td>
              </tr>
            ) : (
              rows.map((r) => (
                <tr key={r.id} className="border-b border-border/60 align-middle">
                  <td className="py-3 pr-3">
                    <span
                      className={
                        r.is_paper
                          ? "rounded-md bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-300"
                          : "rounded-md bg-violet-500/15 px-2 py-0.5 text-[10px] font-bold uppercase text-violet-300"
                      }
                    >
                      {r.is_paper ? "SIM" : "LIVE"}
                    </span>
                  </td>
                  <td className="py-3 pr-3">
                    <div className="font-semibold">{r.symbol}</div>
                    <div className="font-mono text-[11px] text-foreground/55">{r.mint}</div>
                  </td>
                  <td className="py-3 pr-3">{r.entry_sol.toFixed(3)}</td>
                  <td className="py-3 pr-3">{r.entry_price_usd.toPrecision(4)}</td>
                  <td className="py-3 pr-3">{r.current_price_usd.toPrecision(4)}</td>
                  <td className={cn("py-3 pr-3 font-mono", r.unrealized_pnl_sol >= 0 ? "text-emerald-400" : "text-rose-400")}>
                    {r.unrealized_pnl_sol >= 0 ? "+" : ""}
                    {r.unrealized_pnl_sol.toFixed(4)}
                  </td>
                  <td className={cn("py-3 pr-3", r.unrealized_pct >= 0 ? "text-emerald-400" : "text-rose-400")}>
                    {r.unrealized_pct >= 0 ? "+" : ""}
                    {r.unrealized_pct.toFixed(1)}%
                  </td>
                  <td className="py-3">{(r.sold_fraction * 100).toFixed(1)}%</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}
