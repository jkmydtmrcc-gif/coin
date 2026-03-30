import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

export function SettingsCard({
  totalSolWallet,
  maxSolPerTrade,
  riskPercentPerTrade,
  computedTradeSizeSol,
  onSave,
}: {
  totalSolWallet: number;
  maxSolPerTrade: number;
  riskPercentPerTrade: number;
  computedTradeSizeSol: number;
  onSave: (next: { totalSolWallet: number; maxSolPerTrade: number; riskPercentPerTrade: number }) => void;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Settings</CardTitle>
        <p className="text-xs text-foreground/55">
          Dynamic sizing formula: <code>min(max_per_trade, total_sol * risk% / 100)</code>
        </p>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-3 md:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault();
            const fd = new FormData(e.currentTarget);
            onSave({
              totalSolWallet: Number(fd.get("totalSolWallet") || 10),
              maxSolPerTrade: Number(fd.get("maxSolPerTrade") || 0.5),
              riskPercentPerTrade: Number(fd.get("riskPercentPerTrade") || 5),
            });
          }}
        >
          <div className="space-y-1">
            <label className="text-xs text-foreground/60">Total SOL in wallet</label>
            <input
              name="totalSolWallet"
              type="number"
              step="0.1"
              min="0.1"
              defaultValue={totalSolWallet}
              className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs text-foreground/60">Max SOL per trade</label>
            <input
              name="maxSolPerTrade"
              type="number"
              step="0.01"
              min="0.01"
              max="2"
              defaultValue={maxSolPerTrade}
              className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs text-foreground/60">Risk % per trade (1-5)</label>
            <input
              name="riskPercentPerTrade"
              type="number"
              step="0.1"
              min="1"
              max="5"
              defaultValue={riskPercentPerTrade}
              className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm"
            />
          </div>
          <div className="flex items-end gap-2">
            <Button type="submit" variant="outline" className="h-10">
              Save
            </Button>
            <div className="text-xs text-foreground/60">
              Trade size now: <span className="font-semibold text-foreground">{computedTradeSizeSol.toFixed(4)} SOL</span>
            </div>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

