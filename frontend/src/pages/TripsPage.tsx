import { BedDouble, Car, Check, Plane, Plus, Sparkles, Star, X } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type { TripBasis, TripDay, TripHotel, TripPart, TripPlan, TripStop } from "@/contracts";
import { inr, useApi } from "@/lib/api";
import { PageBand } from "@/components/PageHeader";
import { useCity } from "@/lib/useCity";
import { ErrorState, Loading } from "@/components/States";
import { Illustrative, SUPPLIER_COLOR, Segmented, Tip, cn } from "@/components/ui";
import { post } from "@/pages/ImportPage";

const PARTY: Record<string, string> = { family: "Family", couple: "Couple", friends: "Friends", solo: "Solo" };
const pct = (x: number, d = 1) => `${(x * 100).toFixed(d)}%`;
const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });

/** Full trip bundles: pick a hotel and the length of stay; the city's must-dos and every car are filled in. */
export default function TripsPage() {
  const [params, setParams] = useSearchParams();
  const { city } = useCity();
  const hotels = useApi<TripHotel[]>(`/api/trips/hotels?city=${city}`);
  const list = hotels.status === "ready" ? hotels.data : [];
  // a hotel left in the URL from the other city gives way to this city's default
  const asked = params.get("hotel");
  const hotel = (asked && list.some((h) => h.hotel_id === asked) ? asked : null) ?? list.find((h) => h.default)?.hotel_id ?? list[0]?.hotel_id ?? null;
  const nights = params.get("nights") ?? "3";
  const party = params.get("party") ?? "family";
  const add = params.get("add") ?? "", drop = params.get("drop") ?? "";
  const set = (k: string, v: string | null) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n, { replace: true }); };
  const ids = (x: string) => x.split(",").filter(Boolean);
  const toggle = (aid: string, on: boolean) => {
    const a = ids(add).filter((x) => x !== aid), d = ids(drop).filter((x) => x !== aid);
    const n = new URLSearchParams(params);
    n.set("add", (on ? [...a, aid] : a).join(",")); n.set("drop", (on ? d : [...d, aid]).join(","));
    if (hotel) n.set("hotel", hotel);
    setParams(n, { replace: true });
  };
  const q = hotel ? `/api/trips/plan?${new URLSearchParams({ hotel, nights, party, add, drop })}` : null;
  const plan = useApi<TripPlan>(q);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const act = async (f: () => Promise<unknown>) => {
    setBusy(true); setErr(null);
    try { await f(); plan.reload(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };
  const decide = (decision: "approve" | "reject") => act(() => post("/api/trips/decide", { hotel, nights: Number(nights), party, add, drop, decision }));
  const undo = (audit: string) => act(() => post(`/api/remix/approvals/undo/${audit}`));

  return (
    <>
      <PageBand title="Trip bundles"
        subtitle="Hotel, airport cars, the city's must-do sights and a car for every leg, sold to the agent as one trip."
 />
      <div className="mx-auto max-w-[1400px] px-8 pb-16">
        <div className="relative z-10 -mt-8 flex flex-wrap items-center gap-x-6 gap-y-3 rounded-2xl border border-paper-line bg-paper px-4 py-3 text-sm shadow-lift">
          <label className="flex items-center gap-2 text-ink-mute">Hotel
            <select value={hotel ?? ""} onChange={(e) => { const n = new URLSearchParams(params); n.set("hotel", e.target.value); n.delete("add"); n.delete("drop"); setParams(n, { replace: true }); }}
              className="max-w-[300px] rounded-lg border border-paper-line bg-paper px-2 py-1 text-ink">
              {list.map((h) => <option key={h.hotel_id} value={h.hotel_id}>{h.name}</option>)}
            </select>
          </label>
          <div className="flex items-center gap-2 text-ink-mute">Nights
            <Segmented size="md" value={nights} onChange={(v) => set("nights", v)} options={["2", "3", "4", "5", "6", "7"].map((n) => ({ value: n, label: n }))} />
          </div>
          <div className="flex items-center gap-1">
            {Object.entries(PARTY).map(([k, l]) => (
              <button key={k} onClick={() => set("party", k)} aria-pressed={party === k}
                className={cn("rounded-full px-3 py-1 font-medium transition-colors", party === k ? "bg-ink text-white" : "text-ink-soft hover:bg-paper-warm")}>{l}</button>
            ))}
          </div>
        </div>

        {plan.status === "loading" && <div className="mt-8"><Loading what="Planning the trip" /></div>}
        {plan.status === "error" && <ErrorState error={plan.error} onRetry={plan.reload} />}
        {plan.status === "ready" && <Trip p={plan.data} onToggle={toggle} approval={<Approval p={plan.data} busy={busy} err={err} onDecide={decide} onUndo={undo} />} />}
      </div>
    </>
  );
}

function Trip({ p, onToggle, approval }: { p: TripPlan; onToggle: (aid: string, on: boolean) => void; approval: ReactNode }) {
  const { name } = useCity();
  return (
    <div className="mt-8 grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="min-w-0">
        <div className="text-sm text-ink-mute">{p.nights} nights in {p.zone_name} · {p.pax} travellers · must-do means {p.must_do_rule.charAt(0).toLowerCase() + p.must_do_rule.slice(1)}</div>
        <ol className="mt-4">
          {p.days.map((d, i) => <Day key={d.day} d={d} last={i === p.days.length - 1} onDrop={(aid) => onToggle(aid, false)} />)}
        </ol>
        {p.skipped.length > 0 && (
          <p className="mt-2 rounded-xl bg-sun-50 px-4 py-2.5 text-sm text-sun-700">
            Didn't fit: {p.skipped.map((x) => x.attraction).join(", ")}. Add a night to include {p.skipped.length === 1 ? "it" : "them"}.
          </p>
        )}
        {p.more.length > 0 && (
          <section className="mt-8">
            <h2 className="text-xl text-ink">Add to the trip</h2>
            <p className="text-sm text-ink-mute">Other {name} sights, best match for this client first: the sightseeing ranker's order for a {p.party} party staying in {p.zone_name}.</p>
            <ul className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
              {p.more.map((m) => (
                <li key={m.attraction_id} className="flex items-center gap-3 rounded-xl border border-paper-line bg-paper px-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 truncate font-medium text-ink">{m.attraction}{m.must_do && <MustDo share={m.share} small />}</div>
                    <div className="truncate text-xs text-ink-mute">{m.option} · {inr(m.price_pp)} per person</div>
                  </div>
                  <ShareBar share={m.share} />
                  <button onClick={() => onToggle(m.attraction_id, true)} aria-label={`Add ${m.attraction}`}
                    className="flex items-center gap-1 rounded-full bg-sky-100 px-3 py-1 text-sm font-medium text-accent-700 hover:bg-accent-700 hover:text-white"><Plus className="h-3.5 w-3.5" />Add</button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <aside className="space-y-4 lg:sticky lg:top-[96px] lg:max-h-[calc(100vh-112px)] lg:self-start lg:overflow-y-auto"><Price p={p} approval={approval} />{p.basis && <Basis steps={p.basis} />}</aside>
    </div>
  );
}

/** How the trip was put together: each step, the model or rule behind it, and its evidence. */
function Basis({ steps }: { steps: TripBasis[] }) {
  return (
    <details open className="group rounded-2xl border border-paper-line bg-paper p-5">
      <summary className="flex cursor-pointer list-none items-center gap-2 font-semibold text-ink">
        <Sparkles className="h-4 w-4 text-sun-500" />How this trip is built
        <span className="ml-auto text-xs font-normal text-ink-mute group-open:hidden">Show</span>
      </summary>
      <ol className="mt-3 space-y-3">
        {steps.map((b, i) => (
          <li key={b.step} className="flex gap-3">
            <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent-700/10 text-[11px] font-bold text-accent-700">{i + 1}</span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 text-sm font-medium text-ink">{b.step}
                <span className="rounded-full bg-paper-warm px-2 py-0.5 text-[11px] font-medium text-ink-soft">{b.how}</span>
              </div>
              <p className="mt-0.5 text-[13px] leading-snug text-ink-mute">{b.text}</p>
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-3 border-t border-paper-line pt-3 text-xs text-ink-mute">Learned from bookings and booking attempts. No LLM writes or prices the trip.</p>
    </details>
  );
}

function Day({ d, last, onDrop }: { d: TripDay; last: boolean; onDrop: (aid: string) => void }) {
  const tone = d.label === "Arrive" || d.label === "Depart" ? "bg-accent-700 text-white" : d.label === "Free day" ? "bg-paper-line text-ink-soft" : "bg-sun-500 text-white";
  return (
    <li className="relative flex gap-4 pb-6">
      {!last && <span aria-hidden className="absolute left-[19px] top-10 bottom-0 w-0.5 bg-paper-line" />}
      <div className={cn("relative z-10 flex h-10 w-10 shrink-0 items-center justify-center rounded-full font-semibold tabular-nums", tone)}>{d.day}</div>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2 pt-1.5"><span className="text-lg font-semibold text-ink">{d.label}</span><span className="text-sm text-ink-mute">{day(d.date)}</span></div>
        <div className="mt-2 space-y-2">
          {d.items?.map((x) => <Row key={x.title} x={x} />)}
          {d.stops?.map((s) => <Stop key={s.activity.attraction_id} s={s} onDrop={onDrop} />)}
          {d.label === "Free day" && <div className="rounded-xl border border-dashed border-paper-line px-4 py-3 text-sm text-ink-mute">A free day at leisure. Add a sight below to fill it.</div>}
        </div>
      </div>
    </li>
  );
}

function Dot({ name }: { name: string }) {
  return <span className="inline-flex items-center gap-1.5 text-sm text-ink-soft"><span className="h-2.5 w-2.5 rounded-full" style={{ background: SUPPLIER_COLOR[name] ?? "#76829a" }} />{name}</span>;
}

function Row({ x }: { x: TripPart }) {
  const icon: ReactNode = x.kind === "hotel" ? <BedDouble className="h-5 w-5" /> : x.kind === "airport" ? <Plane className="h-5 w-5" /> : <Car className="h-5 w-5" />;
  return (
    <div className="flex items-center gap-3 rounded-xl border border-paper-line bg-paper px-4 py-3">
      <span className={cn("rounded-xl p-2", x.kind === "hotel" ? "bg-sky-100 text-accent-700" : "bg-paper-warm text-ink-soft")}>{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="font-medium text-ink">{x.title}{x.nights ? <span className="font-normal text-ink-mute"> · {x.nights} nights</span> : null}</div>
        <div className="truncate text-sm text-ink-mute">{x.option}</div>
      </div>
      <div className="shrink-0 text-right"><Dot name={x.supplier} /><div className="text-xs text-ink-mute">{x.cancel}</div></div>
    </div>
  );
}

function Leg({ x, label }: { x: TripPart; label: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-ink-soft">
      <Car className="h-4 w-4 text-ink-mute" /><span className="text-ink-mute">{label}</span><span className="min-w-0 flex-1 truncate">{x.title}</span><Dot name={x.supplier} />
    </div>
  );
}

function Stop({ s, onDrop }: { s: TripStop; onDrop: (aid: string) => void }) {
  const a = s.activity;
  return (
    <div className="overflow-hidden rounded-xl border border-paper-line bg-paper">
      <div className="flex gap-3 p-3">
        <Illustrative img={a.image} className="h-[84px] w-[110px] shrink-0 rounded-lg" label={false} />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="font-semibold text-ink">{a.title}</div>
              <div className="truncate text-sm text-ink-mute">{a.option}{a.hours ? ` · ${a.hours} h` : ""}</div>
            </div>
            <button onClick={() => onDrop(a.attraction_id)} aria-label={`Remove ${a.title}`} className="rounded-full p-1 text-ink-mute hover:bg-paper-warm hover:text-ink"><X className="h-4 w-4" /></button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {a.must_do && <MustDo share={a.share} />}
            {a.pickup && <span className="rounded-full bg-ok-50 px-2 py-0.5 text-xs font-medium text-ok-700">Hotel pickup included</span>}
            <span className="text-xs text-ink-mute">★ {a.rating.toFixed(1)}</span>
            <span className="ml-auto"><Dot name={a.supplier} /></span>
          </div>
        </div>
      </div>
      {(s.out || s.back || a.own_way) && (
        <div className="space-y-1 border-t border-paper-line bg-paper-warm/60 px-3 py-2">
          {s.out && <Leg x={s.out} label="There" />}
          {s.back && <Leg x={s.back} label="Back" />}
          {a.own_way && <div className="text-sm text-sun-700">No car sold for this leg from the hotel's area: the client makes their own way.</div>}
        </div>
      )}
    </div>
  );
}

function MustDo({ share, small }: { share: number; small?: boolean }) {
  const { name } = useCity();
  return (
    <Tip content={<>{pct(share, 0)} of {name} sightseeing bookings by travellers like these go to this sight.</>}>
      <span className={cn("inline-flex shrink-0 cursor-help items-center gap-1 rounded-full bg-sun-500 font-semibold text-white", small ? "px-1.5 py-0 text-[11px]" : "px-2 py-0.5 text-xs")}>
        <Star className={small ? "h-2.5 w-2.5" : "h-3 w-3"} fill="currentColor" />Must-do{!small && ` · ${pct(share, 0)} of bookings`}
      </span>
    </Tip>
  );
}

function ShareBar({ share }: { share: number }) {
  return (
    <Tip content={<>{pct(share)} of bookings</>}>
      <span className="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-paper-line"><span className="block h-full rounded-full bg-sun-500" style={{ width: `${Math.min(100, share * 300)}%` }} /></span>
    </Tip>
  );
}

/** The product team's call on this exact trip. Changing a sight, the nights or the party makes it a different trip. */
function Approval({ p, busy, err, onDecide, onUndo }: { p: TripPlan; busy: boolean; err: string | null; onDecide: (d: "approve" | "reject") => void; onUndo: (audit: string) => void }) {
  const d = p.decision;
  return (
    <div className="border-t border-paper-line px-5 py-4">
      {d ? (
        <div className="flex flex-wrap items-center gap-3">
          <span className={cn("inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-semibold", d.decision === "approve" ? "bg-ok-50 text-ok-700" : "bg-sand-100 text-ink-soft")}>
            {d.decision === "approve" ? <><Check className="h-4 w-4" />Approved · on sale to agents</> : <>Rejected · not sold</>}
          </span>
          <button onClick={() => onUndo(d.audit_id)} disabled={busy} className="text-sm text-ink-mute underline hover:text-ink disabled:opacity-60">Undo</button>
        </div>
      ) : (
        <>
          {p.decision_stale && <p className="mb-2 text-sm text-sun-700">Approved before, but its prices or parts have changed since. Check it again.</p>}
          <div className="flex gap-2">
            <button onClick={() => onDecide("approve")} disabled={busy || p.status !== "ready"}
              title={p.status !== "ready" ? "Only a trip that passes every guardrail can go on sale" : undefined}
              className="flex-1 rounded-full bg-accent-700 px-4 py-2.5 font-semibold text-white hover:bg-accent-900 disabled:cursor-not-allowed disabled:opacity-50">Approve for sale</button>
            <button onClick={() => onDecide("reject")} disabled={busy}
              className="rounded-full border border-paper-line px-4 py-2.5 font-semibold text-ink-soft hover:border-danger-500 hover:text-danger-700 disabled:opacity-60">Reject</button>
          </div>
          <p className="mt-2 text-xs text-ink-mute">Approves this exact trip. Changing a sight, the nights or who's travelling makes a new trip to check.</p>
        </>
      )}
      {err && <p className="mt-2 text-sm text-danger-700">{err}</p>}
    </div>
  );
}

function Price({ p, approval }: { p: TripPlan; approval: ReactNode }) {
  const ok = p.status === "ready";
  return (
    <div className="space-y-3">
      <div className="overflow-hidden rounded-2xl border border-paper-line bg-paper shadow-card">
        <div className="bg-accent-700 px-5 py-4 text-white">
          <div className="text-sm text-accent-100">As one trip, for {p.pax}</div>
          <div className="font-display text-[34px] font-semibold leading-tight tabular-nums">{inr(p.sell)}</div>
          <div className="text-sm text-accent-100">vs <span className="line-through">{inr(p.separate)}</span> booked separately in {p.bookings} bookings</div>
        </div>
        <dl className="grid grid-cols-3 gap-2 px-5 py-4 text-center">
          <div><dt className="text-xs text-ink-mute">Agent saves</dt><dd className="font-semibold tabular-nums text-ok-700">{inr(p.agent_saving_inr)}</dd><dd className="text-xs text-ink-mute">{pct(p.agent_saving)}</dd></div>
          <div><dt className="text-xs text-ink-mute">TBO keeps</dt><dd className="font-semibold tabular-nums text-accent-700">{inr(p.margin_inr)}</dd><dd className="text-xs text-ink-mute">{pct(p.margin)} margin</dd></div>
          <div><dt className="text-xs text-ink-mute">All goes ahead</dt><dd className={cn("font-semibold tabular-nums", p.promise >= 0.95 ? "text-ink" : "text-danger-700")}>{pct(p.promise)}</dd><dd className="text-xs text-ink-mute">with failover</dd></div>
        </dl>
        <div className={cn("mx-5 mb-4 rounded-xl px-3 py-2 text-sm", ok ? "bg-ok-50 text-ok-700" : "bg-danger-50 text-danger-700")}>
          <b>{ok ? "Passes the guardrails" : "Not offered yet"}:</b> {p.reasons.join("; ")}.
        </div>
        {approval}
      </div>
      <details className="rounded-2xl border border-paper-line bg-paper px-5 py-3 text-sm text-ink-soft">
        <summary className="cursor-pointer font-medium text-ink">How it's priced</summary>
        <ul className="mt-2 space-y-1.5">
          <li>Booked separately: the hotel's True Price, every sight and car at its listed price, plus {inr(p.friction)} of agent time for {p.bookings - 1} extra bookings.</li>
          <li>TBO's cost: the same parts at their listed prices ({inr(p.tbo_cost)}).</li>
          <li>The agent keeps half of the difference and TBO keeps the rest. Offered only if the agent saves at least 3%, TBO keeps at least 4%, and every part goes ahead at least 95% of the time (a failed part moves to another supplier selling the same thing).</li>
        </ul>
      </details>
    </div>
  );
}
