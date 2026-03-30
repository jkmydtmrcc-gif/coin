import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export type AlertRow = {
  id: number;
  mint: string;
  symbol: string;
  message: string;
  created_at: string;
  payload?: {
    simulation?: {
      simulated_entry_sol?: number;
      would_have_earned_sol?: number | null;
    };
  };
};

export function AlertsTable({ rows }: { rows: AlertRow[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Live Alerts</CardTitle>
        <p className="text-xs text-foreground/55">Tokens that passed MemeGuard filters</p>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="w-full min-w-[860px] text-left text-sm">
          <thead>
            <tr className="border-b border-border text-xs uppercase tracking-wide text-foreground/50">
              <th className="pb-2 pr-3">Time</th>
              <th className="pb-2 pr-3">Symbol</th>
              <th className="pb-2 pr-3">Mint</th>
              <th className="pb-2 pr-3">Simulated PnL</th>
              <th className="pb-2">Details</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-8 text-center text-foreground/50">
                  Waiting for PumpPortal events…
                </td>
              </tr>
            ) : (
              rows.map((r) => (
                <tr key={r.id} className="border-b border-border/60 align-top">
                  <td className="py-3 pr-3 font-mono text-xs text-foreground/70">
                    {new Date(r.created_at).toLocaleString()}
                  </td>
                  <td className="py-3 pr-3 font-semibold">{r.symbol}</td>
                  <td className="py-3 pr-3 font-mono text-xs text-foreground/70">{r.mint}</td>
                  <td className="py-3 pr-3 text-xs text-foreground/70">
                    {r.payload?.simulation?.would_have_earned_sol != null ? (
                      <span>{r.payload.simulation.would_have_earned_sol.toFixed(4)} SOL</span>
                    ) : (
                      <span>
                        tracking @ {Number(r.payload?.simulation?.simulated_entry_sol || 0).toFixed(3)} SOL
                      </span>
                    )}
                  </td>
                  <td className="py-3 text-xs text-foreground/80">{r.message}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}
