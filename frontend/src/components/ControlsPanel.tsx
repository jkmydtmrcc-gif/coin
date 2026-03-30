import { ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function ControlsPanel({
  maxSol,
  dailyLoss,
  onSave,
  onKill,
  killSwitch,
  dryRun,
}: {
  maxSol: number;
  dailyLoss: number;
  onSave: (maxSol: number, dailyLoss: number) => void;
  onKill: () => void;
  killSwitch: boolean;
  dryRun: boolean;
}) {
  return (
    <Card className="border-amber-500/25">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ShieldAlert className="h-5 w-5 text-amber-400" />
          Risk controls
        </CardTitle>
        <p className="text-xs text-foreground/55">
          Hard caps: max {maxSol.toFixed(2)} SOL / simulated or live ticket, ≤2 concurrent positions per book mode,
          daily loss trip applies to combined realized PnL.
        </p>
      </CardHeader>
      <CardContent className="grid gap-4 md:grid-cols-2">
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            const fd = new FormData(e.currentTarget);
            const ms = Number(fd.get("maxSol"));
            const dl = Number(fd.get("dailyLoss"));
            onSave(ms, dl);
          }}
        >
          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground/70">Max SOL per trade</label>
            <input
              name="maxSol"
              defaultValue={maxSol}
              step="0.01"
              min="0.01"
              max="100"
              className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm outline-none ring-primary/30 focus:ring-2"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground/70">Daily loss limit (SOL)</label>
            <input
              name="dailyLoss"
              defaultValue={dailyLoss}
              step="0.1"
              min="0.1"
              className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm outline-none ring-primary/30 focus:ring-2"
            />
          </div>
          <Button type="submit" variant="outline" className="w-full md:w-auto">
            Save limits
          </Button>
        </form>
        <div className="flex flex-col justify-between gap-3">
          <div className="rounded-lg border border-border bg-muted/30 p-3 text-xs text-foreground/70">
            {killSwitch ? (
              <span className="font-semibold text-rose-400">Kill switch is ON — close-only / no new entries.</span>
            ) : (
              <span>Instant halt: dashboard button or Telegram command /stopall</span>
            )}
            {dryRun && (
              <div className="mt-2 font-semibold text-amber-300">DRY_RUN_SWAPS enabled — Jupiter txs are simulated.</div>
            )}
          </div>
          <Button variant="destructive" type="button" className="w-full md:ml-auto md:w-auto" onClick={onKill}>
            Kill Switch
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
