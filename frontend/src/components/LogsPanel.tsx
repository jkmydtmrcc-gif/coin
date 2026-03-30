import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export type LogRow = { id: number; level: string; message: string; created_at: string };

export function LogsPanel({
  rows,
  level,
  onLevelChange,
}: {
  rows: LogRow[];
  level: string;
  onLevelChange: (l: string) => void;
}) {
  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <CardTitle>Logs</CardTitle>
          <p className="text-xs text-foreground/55">Pump WS, rug layer, smart exits, Jupiter, SQLite.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs text-foreground/50">Filter</label>
          <select
            value={level}
            onChange={(e) => onLevelChange(e.target.value)}
            className="rounded-lg border border-border bg-card px-2 py-1.5 text-xs outline-none ring-primary/30 focus:ring-2"
          >
            <option value="">All levels</option>
            <option value="INFO">INFO</option>
            <option value="WARN">WARN</option>
            <option value="ERROR">ERROR</option>
          </select>
        </div>
      </CardHeader>
      <CardContent>
        <div className="max-h-72 space-y-2 overflow-y-auto rounded-lg border border-border bg-muted/20 p-3 font-mono text-xs">
          {rows.length === 0 ? (
            <div className="text-foreground/50">No logs yet</div>
          ) : (
            rows.map((l) => (
              <div key={l.id} className="flex gap-2">
                <span className="shrink-0 text-foreground/45">{new Date(l.created_at).toLocaleTimeString()}</span>
                <span
                  className={cn(
                    "shrink-0 font-semibold uppercase",
                    l.level === "ERROR" && "text-rose-400",
                    l.level === "WARN" && "text-amber-300",
                    l.level === "INFO" && "text-emerald-300"
                  )}
                >
                  {l.level}
                </span>
                <span className="text-foreground/85">{l.message}</span>
              </div>
            ))
          )}
        </div>
      </CardContent>
    </Card>
  );
}
