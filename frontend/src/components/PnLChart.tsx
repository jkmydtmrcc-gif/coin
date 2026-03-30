import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export type PnLPoint = { day: string; dayPnl: number; cumulative: number };

export type MergedPnLRow = {
  day: string;
  totalCum: number;
  paperCum: number;
  liveCum: number;
  dayPnl: number;
};

export function PnLChart({
  merged,
  totals,
}: {
  merged: MergedPnLRow[];
  totals: { paper: number; live: number; all: number };
}) {
  return (
    <Card>
      <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <CardTitle>PnL curves (cumulative realized)</CardTitle>
          <p className="text-xs text-foreground/55">Green total, amber simulated, violet live wallet — same calendar window.</p>
        </div>
        <div className="grid grid-cols-3 gap-3 text-right text-[11px]">
          <div>
            <div className="text-foreground/45">Paper</div>
            <div className={totals.paper >= 0 ? "font-semibold text-amber-300" : "font-semibold text-rose-300"}>
              {totals.paper >= 0 ? "+" : ""}
              {totals.paper.toFixed(4)}
            </div>
          </div>
          <div>
            <div className="text-foreground/45">Live</div>
            <div className={totals.live >= 0 ? "font-semibold text-violet-300" : "font-semibold text-rose-300"}>
              {totals.live >= 0 ? "+" : ""}
              {totals.live.toFixed(4)}
            </div>
          </div>
          <div>
            <div className="text-foreground/45">Total</div>
            <div className={totals.all >= 0 ? "font-semibold text-emerald-400" : "font-semibold text-rose-400"}>
              {totals.all >= 0 ? "+" : ""}
              {totals.all.toFixed(4)}
            </div>
          </div>
        </div>
      </CardHeader>
      <CardContent className="h-80">
        {merged.length === 0 ? (
          <div className="flex h-full items-center justify-center text-sm text-foreground/50">No closed trades in window</div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={merged} margin={{ left: 6, right: 12, top: 8, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="hsl(217 20% 18% / 0.5)" />
              <XAxis dataKey="day" tick={{ fill: "hsl(210 20% 70%)", fontSize: 11 }} />
              <YAxis tick={{ fill: "hsl(210 20% 70%)", fontSize: 11 }} width={52} />
              <Tooltip
                contentStyle={{
                  background: "hsl(222 40% 9%)",
                  border: "1px solid hsl(217 20% 18%)",
                  borderRadius: 8,
                  fontSize: 12,
                }}
              />
              <Legend />
              <Line type="monotone" dataKey="totalCum" name="Total SOL" stroke="hsl(154 65% 45%)" dot={false} strokeWidth={2} />
              <Line type="monotone" dataKey="paperCum" name="Paper SOL" stroke="hsl(38 92% 50%)" dot={false} strokeWidth={1.5} />
              <Line type="monotone" dataKey="liveCum" name="Live SOL" stroke="hsl(263 70% 60%)" dot={false} strokeWidth={1.5} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </CardContent>
    </Card>
  );
}
