import { ArrowUp, Check, ChevronDown, Copy, Database, Download, FileSpreadsheet, Loader2, PanelLeftClose, PanelLeftOpen, Plus, SquarePen, Trash2, X } from "lucide-react";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { inr } from "@/lib/api";
import { useCity } from "@/lib/useCity";
import { cn } from "@/components/ui";

/** Canon Intelligence: a chat over Canon's own supplier data, for TBO's inventory and supplier teams. */

type Table = { type: "table"; title: string; columns: string[]; rows: (string | number | null)[][]; format: Record<string, string>; note?: string | null };
type Chart = { type: "chart"; kind: "bar"; title: string; labels: string[]; series: { name: string; values: number[] }[]; format: string };
type DownloadB = { type: "download"; label: string; href: string; mime: string };
type Email = { type: "email"; subject: string; body: string };
type Sql = { type: "sql"; sql: string; error?: string };
type Block = Table | Chart | DownloadB | Email | Sql;
type Source = { label: string; detail: string };
type Msg = { role: "user" | "assistant"; text: string; blocks?: Block[]; sources?: Source[]; followups?: string[]; attachment?: string | null;
  mode?: string; status?: string; streaming?: boolean; error?: string };
type ChatSummary = { id: string; title: string; updated: string; n: number };
type Chat = { id: string; title: string; messages: Msg[]; attachment: { filename: string } | null };

const EXAMPLES = [
  "Suggest hotel + sightseeing packages for 2 guests, 3 nights",
  "Suggest sightseeing bundles",
  "Which suppliers are consistently overpriced?",
  "Where can TBO negotiate better rates?",
  "Compare Mynah and Kestrel",
  "Which hotels have become more expensive since last month?",
  "Analyze Stork's latest rate sheet",
  "Generate a supplier performance and negotiation report",
  "Draft an email requesting better rates from Hornbill",
];

const BG = { background: "radial-gradient(900px 520px at 50% -10%, #cfe0fb 0%, rgba(207,224,251,0) 70%), radial-gradient(700px 500px at 100% 100%, #dde9fb 0%, rgba(221,233,251,0) 70%), linear-gradient(180deg, #eef4fd 0%, #f6f9fe 55%, #edf3fc 100%)" };

async function j<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  const b = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(b.detail ?? `${r.status} ${r.statusText}`);
  return b as T;
}

/* ------------------------------------------------------------------ formatting */
function fmt(v: string | number | null, f?: string) {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v !== "number") return String(v);
  if (f === "inr") return inr(v);
  if (f === "pct") return `${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`;
  if (f === "pct0") return `${Math.round(v * 100)}%`;
  return Number.isInteger(v) ? v.toLocaleString("en-IN") : v.toLocaleString("en-IN", { maximumFractionDigits: 2 });
}

function inline(s: string) {
  return s.split(/(\*\*[^*]+\*\*)/g).map((p, i) => p.startsWith("**") && p.endsWith("**") ? <strong key={i} className="font-semibold text-ink">{p.slice(2, -2)}</strong> : <Fragment key={i}>{p}</Fragment>);
}

/** Just enough Markdown for answers: paragraphs, bullets, headings, bold. */
function Prose({ text }: { text: string }) {
  const out: JSX.Element[] = [];
  let list: string[] = [];
  const flush = () => { if (list.length) { out.push(<ul key={out.length} className="my-2 list-disc space-y-1 pl-5">{list.map((l, i) => <li key={i}>{inline(l)}</li>)}</ul>); list = []; } };
  text.split("\n").forEach((line) => {
    const t = line.trim();
    if (/^[-*] /.test(t)) { list.push(t.slice(2)); return; }
    flush();
    if (!t) return;
    const h = t.match(/^#{1,3} (.*)/);
    out.push(h ? <p key={out.length} className="mt-3 font-semibold text-ink">{inline(h[1])}</p> : <p key={out.length} className="my-2">{inline(t)}</p>);
  });
  flush();
  return <div className="text-[15px] leading-relaxed text-ink-soft">{out}</div>;
}

/* ------------------------------------------------------------------ blocks */
function TableBlock({ b }: { b: Table }) {
  const [all, setAll] = useState(false);
  const rows = all ? b.rows : b.rows.slice(0, 10);
  const num = (c: string) => b.rows.some((r) => typeof r[b.columns.indexOf(c)] === "number");
  const csv = () => {
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const blob = new Blob([[b.columns, ...b.rows].map((r) => r.map(esc).join(",")).join("\n")], { type: "text/csv" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${b.title.replace(/[^\w]+/g, "_")}.csv`; a.click();
  };
  return (
    <div className="overflow-hidden rounded-2xl border border-sky-200 bg-white/80">
      <div className="flex items-center justify-between gap-3 border-b border-sky-100 px-4 py-2.5">
        <div className="text-sm font-semibold text-ink">{b.title}</div>
        <button onClick={csv} className="flex items-center gap-1 text-xs font-medium text-ink-mute hover:text-ink"><Download className="h-3.5 w-3.5" />CSV</button>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead><tr className="text-left text-ink-mute">
            {b.columns.map((c) => <th key={c} className={cn("whitespace-nowrap px-4 py-2 font-medium", c !== b.columns[0] && num(c) && "text-right")}>{c}</th>)}
          </tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={i} className="border-t border-sky-100/80 hover:bg-sky-50/60">
              {r.map((v, k) => <td key={k} className={cn("px-4 py-2 text-ink-soft", !num(b.columns[k]) && "min-w-[150px]", k > 0 && num(b.columns[k]) && "whitespace-nowrap text-right tabular-nums", k === 0 && "font-medium text-ink")}>{fmt(v, b.format[b.columns[k]])}</td>)}
            </tr>))}
          </tbody>
        </table>
      </div>
      {(b.rows.length > 10 || b.note) && (
        <div className="flex items-center justify-between border-t border-sky-100 px-4 py-2 text-xs text-ink-mute">
          <span>{b.note}</span>
          {b.rows.length > 10 && <button onClick={() => setAll(!all)} className="font-medium text-accent-600 hover:underline">{all ? "Show fewer" : `Show all ${b.rows.length}`}</button>}
        </div>)}
    </div>
  );
}

/** One series: one hue, bars from a shared baseline, values in text ink, the exact value on hover. */
function ChartBlock({ b }: { b: Chart }) {
  const vals = b.series[0]?.values ?? [];
  const max = Math.max(...vals.map((v) => Math.abs(v)), 1);
  const [hover, setHover] = useState<number | null>(null);
  return (
    <div className="rounded-2xl border border-sky-200 bg-white/80 px-4 py-3">
      <div className="mb-3 text-sm font-semibold text-ink">{b.title}</div>
      <div className="space-y-[2px]">
        {b.labels.map((l, i) => (
          <div key={l} className="group grid grid-cols-[110px_1fr_96px] items-center gap-3 py-1" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <div className="truncate text-[13px] text-ink-soft">{l}</div>
            <div className="relative h-5">
              <div className={cn("absolute inset-y-0 left-0 rounded-r-[4px] transition-colors", hover === i ? "bg-accent-600" : "bg-accent-500")}
                style={{ width: `${Math.max((Math.abs(vals[i]) / max) * 100, 0.5)}%` }} />
              {hover === i && <div className="pointer-events-none absolute -top-8 left-0 z-10 whitespace-nowrap rounded-lg bg-ink px-2 py-1 text-xs text-white shadow-lift">{l}: {fmt(vals[i], b.format)}</div>}
            </div>
            <div className="text-right text-[13px] tabular-nums text-ink">{fmt(vals[i], b.format)}</div>
          </div>))}
      </div>
    </div>
  );
}

function EmailBlock({ b }: { b: Email }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="rounded-2xl border border-sky-200 bg-white/90">
      <div className="flex items-center justify-between border-b border-sky-100 px-4 py-2.5">
        <div className="text-sm"><span className="text-ink-mute">Subject: </span><span className="font-semibold text-ink">{b.subject}</span></div>
        <button onClick={() => { navigator.clipboard?.writeText(`Subject: ${b.subject}\n\n${b.body}`); setCopied(true); setTimeout(() => setCopied(false), 1500); }}
          className="flex items-center gap-1 text-xs font-medium text-ink-mute hover:text-ink">
          {copied ? <><Check className="h-3.5 w-3.5" />Copied</> : <><Copy className="h-3.5 w-3.5" />Copy</>}
        </button>
      </div>
      <pre className="whitespace-pre-wrap px-4 py-3 font-sans text-[14px] leading-relaxed text-ink-soft">{b.body}</pre>
    </div>
  );
}

function SqlBlock({ b }: { b: Sql }) {
  const [open, setOpen] = useState(!!b.error);
  return (
    <div className="text-xs">
      <button onClick={() => setOpen(!open)} className="flex items-center gap-1 font-medium text-ink-mute hover:text-ink"><Database className="h-3.5 w-3.5" />Read-only SQL<ChevronDown className={cn("h-3.5 w-3.5 transition", open && "rotate-180")} /></button>
      {open && <pre className="mt-1.5 overflow-x-auto rounded-xl bg-ink/90 px-3 py-2 font-mono text-[12px] text-sky-100">{b.sql}{b.error && `\n\n-- ${b.error}`}</pre>}
    </div>
  );
}

function Blocks({ blocks }: { blocks: Block[] }) {
  const files = blocks.filter((b): b is DownloadB => b.type === "download");
  return (
    <div className="mt-3 space-y-3">
      {files.length > 0 && <div className="flex flex-wrap gap-2">{files.map((f) => (
        <a key={f.href} href={f.href} className="flex items-center gap-2 rounded-xl border border-sky-200 bg-white px-3 py-2 text-sm font-medium text-ink shadow-sm hover:border-accent-200 hover:bg-accent-50">
          <Download className="h-4 w-4 text-accent-600" />{f.label}
        </a>))}</div>}
      {blocks.map((b, i) => b.type === "table" ? <TableBlock key={i} b={b} /> : b.type === "chart" ? <ChartBlock key={i} b={b} />
        : b.type === "email" ? <EmailBlock key={i} b={b} /> : b.type === "sql" ? <SqlBlock key={i} b={b} /> : null)}
    </div>
  );
}

function Answer({ m, onAsk }: { m: Msg; onAsk: (q: string) => void }) {
  return (
    <div className="flex gap-3">
      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-accent-500 to-accent-700 text-[11px] font-bold text-white">C</div>
      <div className="min-w-0 flex-1">
        {m.status && m.streaming && <div className="mb-1 flex items-center gap-2 text-sm text-ink-mute"><Loader2 className="h-3.5 w-3.5 animate-spin" />{m.status}…</div>}
        {m.text ? <Prose text={m.text} /> : m.streaming && !m.status && <div className="flex items-center gap-2 py-1 text-sm text-ink-mute"><Loader2 className="h-3.5 w-3.5 animate-spin" />Thinking…</div>}
        {m.error && <div className="mt-2 rounded-xl bg-danger-50 px-3 py-2 text-sm text-danger-700">{m.error}</div>}
        {!!m.blocks?.length && <Blocks blocks={m.blocks} />}
        {!!m.sources?.length && !m.streaming && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-ink-mute">
            <span>Sources:</span>
            {m.sources.map((s) => <span key={s.label} title={s.detail} className="cursor-help rounded-full border border-sky-200 bg-white/70 px-2 py-0.5">{s.label}</span>)}
            {m.mode === "offline" && <span className="ml-1">· answered by Canon's rules</span>}
          </div>)}
        {!!m.followups?.length && !m.streaming && (
          <div className="mt-3 flex flex-wrap gap-2">
            {m.followups.map((q) => <button key={q} onClick={() => onAsk(q)} className="rounded-full border border-accent-100 bg-white/80 px-3 py-1.5 text-[13px] text-accent-700 hover:bg-accent-50">{q}</button>)}
          </div>)}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ composer */
function Composer({ big, busy, attachment, onSend, onAttach, onDetach, llm }: {
  big?: boolean; busy: boolean; attachment: string | null; llm: string | null;
  onSend: (t: string) => void; onAttach: (f: File) => void; onDetach: () => void;
}) {
  const [text, setText] = useState("");
  const ta = useRef<HTMLTextAreaElement>(null);
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => { const t = ta.current; if (t) { t.style.height = "auto"; t.style.height = `${Math.min(t.scrollHeight, 200)}px`; } }, [text]);
  const can = !busy && (!!text.trim() || !!attachment);
  const send = () => { if (can) { onSend(text.trim()); setText(""); } };
  return (
    <div className={cn("rounded-[28px] border border-white bg-white/95 shadow-[0_12px_40px_-12px_rgba(22,58,107,0.25)] ring-1 ring-sky-200/70", big ? "px-4 pb-3 pt-4" : "px-3 pb-2.5 pt-3")}>
      {attachment && (
        <div className="mb-2 ml-1 inline-flex items-center gap-2 rounded-xl border border-sky-200 bg-sky-50 px-2.5 py-1.5 text-[13px] text-ink">
          <FileSpreadsheet className="h-4 w-4 text-ok-700" />{attachment}
          <button onClick={onDetach} title="Remove" className="text-ink-mute hover:text-ink"><X className="h-3.5 w-3.5" /></button>
        </div>)}
      <textarea ref={ta} rows={1} value={text} onChange={(e) => setText(e.target.value)} autoFocus
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
        placeholder={attachment ? "Ask about this sheet, or just press send" : "Ask about suppliers, rates, hotels or rate sheets…"}
        className={cn("w-full resize-none bg-transparent px-2 text-ink outline-none placeholder:text-ink-mute/80", big ? "min-h-[56px] text-[17px]" : "text-[15px]")} />
      <div className="mt-1 flex items-center justify-between">
        <button onClick={() => file.current?.click()} title="Attach a rate sheet (CSV or Excel)"
          className="flex h-9 w-9 items-center justify-center rounded-full border border-sky-200 text-ink-soft hover:bg-sky-50"><Plus className="h-5 w-5" /></button>
        <input ref={file} type="file" accept=".csv,.xlsx,.xls,.xlsm,.tsv,.txt" className="hidden"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) onAttach(f); e.target.value = ""; }} />
        <div className="flex items-center gap-2">
          <span title={llm ? `${llm} helps select Canon's tools. Questions are sent to the model provider.` : "No LLM key set: Canon's rules pick the tools and write the answer"}
            className="cursor-help rounded-full bg-sky-50 px-3 py-1 text-xs font-medium text-ink-mute">{llm ? llm.replace(/^anthropic\//, "") : "Offline rules"}</span>
          <button onClick={send} disabled={!can} title="Send"
            className={cn("flex h-9 w-9 items-center justify-center rounded-full transition", can ? "bg-accent-700 text-white hover:bg-accent-900" : "bg-sky-100 text-sky-400")}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-5 w-5" />}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ page */
function ago(iso: string) {
  const d = (Date.now() - new Date(iso).getTime()) / 1000;
  return d < 60 ? "just now" : d < 3600 ? `${Math.floor(d / 60)} min ago` : d < 86400 ? `${Math.floor(d / 3600)} h ago` : new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export default function IntelligencePage() {
  const { city } = useCity();
  const [params, setParams] = useSearchParams();
  const chatId = params.get("c");
  const [list, setList] = useState<ChatSummary[]>([]);
  const [llm, setLlm] = useState<string | null>(null);
  const [chat, setChat] = useState<Chat | null>(null);
  const [busy, setBusy] = useState(false);
  const [side, setSide] = useState(() => localStorage.getItem("canon.intel.side") !== "closed");
  const [err, setErr] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const refresh = useCallback(() => j<{ chats: ChatSummary[]; model: string | null }>("/api/intelligence/chats").then((r) => { setList(r.chats); setLlm(r.model); }).catch(() => undefined), []);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => { localStorage.setItem("canon.intel.side", side ? "open" : "closed"); }, [side]);
  useEffect(() => {
    if (!chatId) { setChat(null); return; }
    if (chat?.id === chatId) return;
    j<Chat>(`/api/intelligence/chats/${chatId}`).then(setChat).catch(() => setParams({}, { replace: true }));
  }, [chatId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [chat?.messages.length, chat?.messages[chat.messages.length - 1]?.text.length]);

  const ensure = async (): Promise<Chat> => {
    if (chat) return chat;
    const c = await j<Chat>(`/api/intelligence/chats?city=${city}`, { method: "POST" });
    setChat(c); setParams({ c: c.id }, { replace: true });
    return c;
  };

  const patchLast = (f: (m: Msg) => Msg) => setChat((c) => c && { ...c, messages: [...c.messages.slice(0, -1), f(c.messages[c.messages.length - 1])] });

  const ask = async (text: string) => {
    if (busy) return;
    setErr(null); setBusy(true);
    try {
      const c = await ensure();
      const att = c.attachment && !c.messages.some((m) => m.attachment === c.attachment?.filename) ? c.attachment.filename : null;
      setChat({ ...c, messages: [...c.messages, { role: "user", text, attachment: att }, { role: "assistant", text: "", blocks: [], streaming: true }] });
      const r = await fetch(`/api/intelligence/chats/${c.id}/messages`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
      if (!r.ok || !r.body) throw new Error((await r.json().catch(() => ({}))).detail ?? `${r.status}`);
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split("\n\n"); buf = parts.pop() ?? "";
        for (const p of parts) {
          if (!p.startsWith("data: ")) continue;
          const ev = JSON.parse(p.slice(6));
          if (ev.type === "delta") patchLast((m) => ({ ...m, text: m.text + ev.text }));
          else if (ev.type === "status") patchLast((m) => ({ ...m, status: ev.text }));
          else if (ev.type === "block") patchLast((m) => ({ ...m, blocks: [...(m.blocks ?? []), ev.block] }));
          else if (ev.type === "done") patchLast(() => ({ ...ev.message, streaming: false }));
          else if (ev.type === "error") patchLast((m) => ({ ...m, streaming: false, error: ev.text }));
        }
      }
      patchLast((m) => ({ ...m, streaming: false }));
      refresh();
    } catch (e) {
      patchLast((m) => ({ ...m, streaming: false, error: (e as Error).message }));
    } finally { setBusy(false); }
  };

  const attach = async (f: File) => {
    setErr(null);
    try {
      const c = await ensure();
      const fd = new FormData(); fd.append("file", f);
      const a = await j<{ filename: string }>(`/api/intelligence/chats/${c.id}/attachment`, { method: "POST", body: fd });
      setChat((x) => x && { ...x, attachment: { filename: a.filename } });
    } catch (e) { setErr((e as Error).message); }
  };

  const remove = async (id: string) => {
    await fetch(`/api/intelligence/chats/${id}`, { method: "DELETE" });
    if (id === chatId) setParams({});
    refresh();
  };

  const pending = chat?.attachment && !chat.messages.some((m) => m.attachment === chat.attachment?.filename) ? chat.attachment.filename : null;
  const started = !!chat?.messages.length;
  const composer = (big?: boolean) => <Composer big={big} busy={busy} attachment={pending} llm={llm} onSend={ask} onAttach={attach}
    onDetach={() => { if (chat) fetch(`/api/intelligence/chats/${chat.id}/attachment`, { method: "DELETE" }); setChat((c) => c && { ...c, attachment: null }); }} />;

  return (
    <div className="flex h-[calc(100vh-4rem)] overflow-hidden" style={BG}>
      {/* sidebar */}
      <aside className={cn("flex shrink-0 flex-col border-r border-white/70 bg-white/45 backdrop-blur-md transition-[width] duration-200", side ? "w-72" : "w-14")}>
        <div className={cn("flex items-center gap-1 p-3", side ? "justify-between" : "flex-col")}>
          <button onClick={() => setSide(!side)} title={side ? "Close sidebar" : "Open sidebar"} className="rounded-lg p-2 text-ink-soft hover:bg-white/80">
            {side ? <PanelLeftClose className="h-5 w-5" /> : <PanelLeftOpen className="h-5 w-5" />}
          </button>
          <button onClick={() => { setParams({}); setChat(null); }} title="New chat"
            className={cn("flex items-center gap-2 rounded-xl text-sm font-medium text-ink hover:bg-white/80", side ? "px-3 py-2" : "p-2")}>
            <SquarePen className="h-[18px] w-[18px]" />{side && "New chat"}
          </button>
        </div>
        {side && (
          <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
            <div className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-ink-mute">Recent</div>
            {!list.length && <div className="px-3 py-2 text-sm text-ink-mute">Your conversations will appear here.</div>}
            {list.map((c) => (
              <div key={c.id} className={cn("group flex items-center rounded-xl", c.id === chatId ? "bg-white shadow-sm" : "hover:bg-white/70")}>
                <button onClick={() => setParams({ c: c.id })} className="min-w-0 flex-1 px-3 py-2 text-left">
                  <div className="truncate text-sm text-ink">{c.title}</div>
                  <div className="text-[11px] text-ink-mute">{ago(c.updated)}</div>
                </button>
                <button onClick={() => remove(c.id)} title="Delete" className="mr-1 hidden rounded-lg p-1.5 text-ink-mute hover:bg-sky-100 hover:text-danger-700 group-hover:block"><Trash2 className="h-4 w-4" /></button>
              </div>))}
          </div>)}
        {side && <div className="border-t border-white/70 px-4 py-3 text-[11px] leading-snug text-ink-mute">Answers come from Canon's data (synthetic suppliers). Read-only: nothing is changed or sent.</div>}
      </aside>

      {/* main */}
      <section className="flex min-w-0 flex-1 flex-col">
        {!started ? (
          <div className="flex flex-1 flex-col items-center justify-center px-6 pb-16">
            <div className="mb-6 rounded-full border border-white bg-white/70 px-4 py-1.5 text-sm font-medium text-accent-700 shadow-sm">✦ Canon Intelligence</div>
            <h1 className="mb-9 max-w-3xl text-center font-display text-[44px] font-medium leading-tight tracking-tight text-ink">What would you like to know about your inventory?</h1>
            <div className="w-full max-w-3xl">{composer(true)}</div>
            {err && <div className="mt-3 text-sm text-danger-700">{err}</div>}
            <div className="mt-6 flex max-w-3xl flex-wrap justify-center gap-2">
              {EXAMPLES.map((q) => <button key={q} onClick={() => ask(q)} className="rounded-full border border-white bg-white/60 px-4 py-2 text-[13px] text-ink-soft shadow-sm hover:bg-white">{q}</button>)}
            </div>
          </div>
        ) : (
          <>
            <div className="min-h-0 flex-1 overflow-y-auto">
              <div className="mx-auto max-w-3xl space-y-7 px-6 pb-8 pt-8">
                {chat!.messages.map((m, i) => m.role === "user" ? (
                  <div key={i} className="flex flex-col items-end gap-1.5">
                    {m.attachment && <div className="flex items-center gap-2 rounded-xl border border-sky-200 bg-white/80 px-3 py-1.5 text-[13px] text-ink"><FileSpreadsheet className="h-4 w-4 text-ok-700" />{m.attachment}</div>}
                    {m.text && <div className="max-w-[85%] whitespace-pre-wrap rounded-3xl rounded-br-lg bg-accent-700 px-4 py-2.5 text-[15px] text-white">{m.text}</div>}
                  </div>
                ) : <Answer key={i} m={m} onAsk={ask} />)}
                <div ref={end} />
              </div>
            </div>
            <div className="shrink-0 px-6 pb-5 pt-2">
              <div className="mx-auto max-w-3xl">
                {composer()}
                {err && <div className="mt-2 text-sm text-danger-700">{err}</div>}
                <div className="mt-2 text-center text-[11px] text-ink-mute">Canon Intelligence answers from Canon's supplier data. Check figures before you send anything to a supplier.</div>
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
