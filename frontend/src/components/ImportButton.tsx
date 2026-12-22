import { Upload } from "lucide-react";
import { Link } from "react-router-dom";

/** The small way into importing from a catalogue page (the big one is on the home page). */
export function ImportButton({ to, label, onDark }: { to: string; label: string; onDark?: boolean }) {
  return (
    <Link to={to} className={onDark
      ? "inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3.5 py-1.5 text-sm font-medium text-white ring-1 ring-white/25 hover:bg-white/20 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"
      : "inline-flex items-center gap-1.5 rounded-full border border-paper-line bg-paper px-3 py-1.5 text-sm font-medium text-ink-soft hover:border-accent-500 hover:text-ink"}>
      <Upload className="h-3.5 w-3.5" />{label}
    </Link>
  );
}
