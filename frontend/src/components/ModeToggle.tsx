import { Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type ExecMode = "auto" | "alert";
type BookMode = "paper" | "live";

export function ModeToggle({
  mode,
  onChange,
  disabled,
}: {
  mode: ExecMode;
  onChange: (m: ExecMode) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="text-sm font-medium text-foreground/90">Execution mode</p>
        <p className="text-xs text-foreground/55">Auto fires entries when risk gates pass; Alert Only broadcasts.</p>
      </div>
      <div
        className={cn(
          "grid w-full max-w-md grid-cols-2 gap-1 rounded-xl border border-border bg-muted/40 p-1 sm:w-auto",
          disabled && "opacity-60"
        )}
      >
        <button
          type="button"
          disabled={disabled}
          onClick={() => onChange("alert")}
          className={cn(
            "rounded-lg px-3 py-2 text-sm font-semibold transition-colors",
            mode === "alert" ? "bg-card text-foreground shadow-sm" : "text-foreground/60 hover:text-foreground"
          )}
        >
          Alert Only
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onChange("auto")}
          className={cn(
            "rounded-lg px-3 py-2 text-sm font-semibold transition-colors",
            mode === "auto" ? "bg-primary text-white shadow-sm" : "text-foreground/60 hover:text-foreground"
          )}
        >
          Auto Mode
        </button>
      </div>
    </div>
  );
}

export function PaperLiveToggle({
  mode,
  onChange,
  disabled,
}: {
  mode: BookMode;
  onChange: (m: BookMode) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="text-sm font-medium text-foreground/90">Book mode</p>
        <p className="text-xs text-foreground/55">
          Paper simulates 0.5 SOL (or your cap) fills with Dex marks — no wallet txs. Live uses Jupiter.
        </p>
      </div>
      <div
        className={cn(
          "grid w-full max-w-md grid-cols-2 gap-1 rounded-xl border border-amber-500/20 bg-amber-500/5 p-1 sm:w-auto",
          disabled && "opacity-60"
        )}
      >
        <button
          type="button"
          disabled={disabled}
          onClick={() => onChange("paper")}
          className={cn(
            "rounded-lg px-3 py-2 text-sm font-semibold transition-colors",
            mode === "paper" ? "bg-amber-500/25 text-amber-100 shadow-sm ring-1 ring-amber-500/40" : "text-foreground/60 hover:text-foreground"
          )}
        >
          Paper
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onChange("live")}
          className={cn(
            "rounded-lg px-3 py-2 text-sm font-semibold transition-colors",
            mode === "live" ? "bg-rose-500/30 text-rose-100 shadow-sm ring-1 ring-rose-400/40" : "text-foreground/60 hover:text-foreground"
          )}
        >
          Live
        </button>
      </div>
    </div>
  );
}

export function ThemeToggle({ dark, onToggle }: { dark: boolean; onToggle: () => void }) {
  return (
    <Button variant="outline" size="sm" type="button" onClick={onToggle} aria-label="Toggle theme">
      {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </Button>
  );
}
