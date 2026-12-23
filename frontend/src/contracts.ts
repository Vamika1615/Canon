// Mirror of backend/canon/schemas.py (API payloads). Change both together.

export type Relation = "SAME" | "VARIANT" | "DIFFERENT";
export type EntityType = "hotel" | "room" | "activity";

export interface Mode { llm: boolean; llm_model: string | null; data: "synthetic" | "mock" | "real" }
export interface Meta {
  mode: Mode; city: string; currency: string; build: Record<string, unknown>;
  demo: { book_offers?: string[]; book_seed?: number; book_seed_note?: string; remix_variant?: string; remix_seed?: number; remix_seed_note?: string; trip_seed?: number; golden_hotel?: string };
  sources: Record<string, string>;
  cities?: { id: string; name: string; country: string; airport: string; area: string; demo_zone: string; zones: { id: string; name: string }[] }[];
}
export interface BookStats {
  runs: number;
  per_offer: { offer_id: string; confirmed_first_time: number; paid_price_rise: number; via_failover: number; failed: number }[];
}

export interface WhyChip { label: string; kind: "price" | "promise" | "content" | "relevance" | "popularity" | "warning" }
export interface ScoreTerm { feature: string; label: string; value: number; weight: number; contribution: number; detail: string }
export interface LookalikeReason { kind: "distance" | "phone" | "branch" | "brand" | "address"; text: string }
export interface Lookalike { other_card_id: string; other_name: string; distance_m: number; reasons: LookalikeReason[] }
export interface ImageRef { url: string; illustrative: boolean; source?: string | null; kind?: "photo" | "stock" | "generated"; credit?: string | null; credit_url?: string | null }
export interface WikiText { text: string; title: string; source: string; license: string; license_url: string }
export interface Reference {
  source: string; osm_id: string; url: string; name: string; address?: string | null; phone?: string | null; website?: string | null;
  stars?: string | null; match: string; license: string; description?: WikiText | null;
}

export interface SearchParams {
  city: string; area: string; area_lat: number; area_lng: number; checkin: string; nights: number;
  adults: number; children: number; star_min: number | null; needs: string[]; source_market: string;
}
export interface DnaFilter { key: string; label: string; count: number; today_count: number }

export interface HotelCard {
  card_id: string; cluster_id: string; name: string; star: number | null;
  lat: number; lng: number; district: string | null; image: ImageRef | null;
  supplier?: string | null; suppliers: string[]; member_ids: string[];
  from_price: number; true_price_from?: number | null; rank: number;
  why: WhyChip[]; score: ScoreTerm[]; dna_tags: string[]; lookalike?: Lookalike | null;
  sheet_suppliers?: string[]; sheet_rates?: number;
}
export interface HotelSearch {
  params: SearchParams; today: HotelCard[]; canon: HotelCard[];
  counters: { raw_listings: number; unique_hotels: number; duplicates_collapsed: number };
  filters: DnaFilter[];
  from_sheets?: SheetOnlyHotel[];
}
export interface SheetOnlyHotel { id: string; name: string; star: number | null; address: string | null; suppliers: string[]; rooms: number; rates: number; from_rate: number | null; currency: string | null }

export interface Source { supplier: string; value: string; trust: number }
export interface SourcedFact { key: string; label: string; value: string; sources: Source[] }
export interface CanonicalRoom { room_id: string; name: string; attrs: Record<string, string>; offer_count?: number; price_from?: number | null; members: { supplier: string; raw_name: string; confidence: number | null; note?: string | null }[] }
export interface Promise_ {
  supplier_id: string; supplier: string; lead_bucket: string; honour_rate: number;
  ci_low: number; ci_high: number; n: number; p_price_change: number; p_sold_out: number; p_error: number; exp_increase_pct: number;
  prior_weight: number;   // share of the estimate borrowed from the supplier / market prior
}
export interface PriceTerm { key: "sticker" | "fill_needs" | "cancel_risk" | "price_change" | "failover" | "pay_later"; label: string; amount: number; assumption: string }
export interface TruePrice { total: number; terms: PriceTerm[] }
export interface Offer {
  offer_id: string; supplier_id: string; supplier: string; room_id: string; room_name: string; board: string;
  price: number; availability: string; refundable_until: string | null; cancel_text: string; pay_terms: string; pay_text: string;
  promise: Promise_; true_price: TruePrice; sticker_rank: number; true_rank: number;
}
export interface Enrichment {
  supplier: string; before_facts: SourcedFact[]; before_images: ImageRef[]; before_amenities: string[]; before_description: string;
  after_amenities: { name: string; sources: string[] }[]; after_description: string; after_description_sources: string[];
}
export interface HotelDetail {
  cluster_id: string; name: string; facts: SourcedFact[]; hero: ImageRef | null; images: ImageRef[];
  rooms: CanonicalRoom[]; offers: Offer[]; all_offers?: Offer[]; params: SearchParams; enrichment: Enrichment; lookalike?: Lookalike | null;
  reference?: Reference | null;
}

export interface BookingStep {
  t_ms: number; event: "request" | "price_changed" | "sold_out" | "error" | "failover" | "confirmed" | "failed";
  supplier: string; offer_id: string; price?: number | null; detail: string;
}
export interface BookingResult { offer_id: string; steps: BookingStep[]; status: "confirmed" | "failed"; final_supplier: string | null; final_price: number | null; via_failover: boolean }
export interface BookResponse { seed: number; results: BookingResult[] }

export type DnaKey = "pickup" | "meals" | "duration" | "stops" | "access" | "option" | "cancel" | "group";
export interface DnaSegment { key: DnaKey; label: string; value: string; differs: boolean }
export interface ActivityListing { listing_id: string; supplier: string; title: string; price: number; rating?: number | null; image?: ImageRef | null; dna_tags: string[] }
export interface ActivityVariant {
  variant_id: string; name: string; dna: DnaSegment[]; dna_tags: string[]; members: ActivityListing[];
  price_from: number; true_price_from?: number | null; rank: number; why: WhyChip[]; score: ScoreTerm[];
  diff_sentence?: string | null; diff_source: "llm" | "template";
}
export interface ActivityGroup { group_id: string; base_product: string; variants: ActivityVariant[]; description?: WikiText | null }
export interface ActivitySearch { query: string; raw_count: number; today: ActivityListing[]; groups: ActivityGroup[]; filters: DnaFilter[] }

// Things to do: the learned sightseeing ranking (backend/canon/discover/)
export type Party = "family" | "couple" | "friends" | "solo";
export type DiscoverSort = "canon" | "cheapest_first" | "most_booked";
export interface DiscoverReason { key: string; label: string; contribution: number }
export interface DiscoverItem {
  rank: number; product_id: string; attraction_id: string; attraction: string; name: string; category: string; price_pp: number;
  rating: number; reviews: number; hours?: number | null; bookings_60d: number; suppliers: string[]; listings: number; distance_km: number;
  pickup: boolean; score: number; price_rank: number; moved: number; why: WhyChip[]; reasons: DiscoverReason[]; image?: ImageRef | null;
}
export interface DiscoverMethod { method: string; label: string; ndcg_at_10: number; hit_at_10: number; hit_at_3: number; mrr: number; median_rank: number }
export interface DiscoverModel {
  methods: DiscoverMethod[]; by_party: Record<string, Record<string, number>>; importance: { feature: string; gain: number }[];
  train_sessions: number; test_sessions: number; products: number; note: string;
}
export interface DiscoverResult {
  market: string; party: Party; zone: string; sort: DiscoverSort; items: DiscoverItem[]; parties: Party[];
  zones: { id: string; name: string }[]; markets: string[]; diversity_note: string; model: DiscoverModel;
}

export interface ReviewSide { id: string; supplier: string; title: string; fields: Record<string, string>; image?: ImageRef | null }
export interface ReviewItem {
  pair_id: string; entity_type: EntityType; left: ReviewSide; right: ReviewSide;
  model_p: number; model_relation: Relation; routed_by: "gray_zone" | "llm_unsure" | "constraint_block"; reasons: string[];
  evidence?: { for?: string[]; against?: string[]; missing?: string[] };
}
export interface ReviewAck { ok: boolean; audit_id: string; streak: number; model_was_right: boolean; truth: Relation }

export interface SimParams { sessions: number; price_sensitivity: number; dup_abandon: number; failure_scale: number; seed: number }
export interface SimArm { arm: "today" | "canon"; bookings_per_search: number; failed_at_booking: number; avg_true_cost: number }
export interface RemixCase { searches: number; matched_share: number; publishable_remixes: number; bookings_per_1000_searches: number;
  tbo_margin_per_1000_searches: number; agent_saving_per_1000_searches: number; avg_margin_per_booking: number; pessimistic: boolean; note: string }
export interface SimResult { params: SimParams; arms: SimArm[]; lift_bookings_pct: number; failed_reduction_pct: number; note: string; remix?: RemixCase | null }

export interface SupplierRow {
  supplier_id: string; supplier: string; honour_rate_hotel: number; honour_rate_activity: number;
  n_attempts: number; duplicate_share: number; price_spread_pct: number; hotel?: Promise_ | null; activity?: Promise_ | null;
}

// ------------------------------------------------------------------ Remix
export type RemixStatus = "ready" | "blocked" | "not_remixable" | "single_part";
export interface RemixSettings { zone: string; pax: number; lead_days: number; agent_share: number; min_saving: number; min_margin: number;
  min_promise: number; buffer_min: number; max_wait_min: number; transfer_price_mult: number; failure_mult: number }
export interface RemixPart {
  component_id: string; role: "ticket" | "transfer" | "addon"; leg: "ticket" | "out" | "back" | "lunch"; supplier_id: string; title: string;
  unit_price: number; price: number; price_unit: string; start: number; end: number; cancel: string; meeting_point_id: string;
  twins: string[]; vehicle: string | null; mode: string | null; true_price: TruePrice; tbo_cost: number; p_secure: number; promise: Promise_;
}
export interface RemixPackaged { listing_id: string; supplier_id: string; title: string; price: number; true_price: number; terms: TruePrice; p_secure: number; p_clean: number }
export interface RemixResult {
  variant_id: string; attraction_id: string; attraction: string; name: string; status: RemixStatus; reasons: string[];
  target_dna: Record<string, string>; assembled_dna?: Record<string, string>; unverified?: string[]; parts?: RemixPart[]; sticker?: number;
  assembly_risk?: { amount: number; assumption: string }; tbo_cost?: number; promise?: number; p_clean?: number; cancel?: string;
  timeline?: { start: string; end: string; door_to_door_h: number; slot: string; slack_min: number }; suppliers?: string[];
  packaged?: RemixPackaged | null; sell?: number; agent_true_price?: TruePrice; agent_saving?: number; agent_saving_inr?: number;
  margin?: number; margin_inr?: number; gap?: number; settings: RemixSettings; alternatives?: number;
  demand?: number; diy?: { total: number; ticket: number; ticket_from: string; transfers: number; friction: number };
  options?: RemixOption[]; recommendation?: { verdict: "remix" | "package" | "none"; text: string }; availability?: "quoted" | "live";
}
export interface RemixOption {
  objective: "cheapest" | "reliable" | "margin"; label: string; wins: string[]; sell: number; agent_saving: number; agent_saving_inr: number;
  margin: number; margin_inr: number; promise: number; slot: string; door_to_door_h: number; cancel: string; suppliers: string[];
  parts: { leg: string; supplier_id: string; title: string; start: number; end: number }[];
}
export interface GapList { counts: Record<string, number>; demo: string | null; items: RemixResult[] }
export interface ApprovalDecision { audit_id: string; variant_id: string; decision: "approve" | "reject"; approver: string; note: string; ts: string; undone?: boolean }
export interface ApprovalItem { variant_id: string; remix: RemixResult; decision: "approve" | "reject" | null; decided: ApprovalDecision | null; stale: boolean }
export interface RemixSummary {
  variant_id: string; attraction_id: string; attraction: string; name: string; status: RemixStatus; reasons: string[];
  agent_saving: number | null; agent_saving_inr: number | null; margin: number | null; promise: number | null; gap: number | null;
  packaged_true_price: number | null; agent_true_price: number | null; parts: number; target_dna: Record<string, string>; suppliers: string[] | null; unverified: string[] | null;
}
export interface RemixOverview { settings: RemixSettings; demo_variant: string;
  counts: { packaged_products: number; multi_part: number; remix_exists: number; cheaper: number; ready: number; package_wins: number }; items: RemixSummary[] }
export interface RemixLeg { leg: string; label: string; component_id: string; planned_supplier: string; planned_price: number; status: "confirmed" | "failed";
  final_supplier: string | null; final_price: number | null; via_failover: boolean; repriced: boolean; steps: (BookingStep & { leg: string })[] }
export interface RemixBooking { seed: number; variant_id: string; outcome: "clean" | "paid_rise" | "failover" | "compensated" | "failed"; status: string;
  legs: RemixLeg[]; tbo_paid: number; planned: number; extra_cost: number; summary: string;
  compensation: { steps: (BookingStep & { leg: string })[]; unwind_cost: number; fallback: { status: string; final_supplier: string | null; final_price: number | null } | null } | null }
export interface RemixStats { runs: number; remix: Record<string, number>; package: Record<string, number>; remix_avg_paid: number; package_avg_paid: number }
export interface ConnectedTrip {
  hotel_id: string; zone: string; status: RemixStatus; reasons: string[]; settings: RemixSettings;
  hotel: { name: string; offer: Offer; tbo_cost: number; p_secure: number; nights: number; checkin: string };
  arrival: RemixPart & { true_price: number }; departure: RemixPart & { true_price: number }; activity: RemixResult;
  tbo_cost: number; promise: number; sell: number; agent_true_price: TruePrice;
  separate: { total: number; hotel: number; cars: number; friction: number; activity: number; activity_from: string };
  gap: number; agent_saving: number; agent_saving_inr: number; margin: number; margin_inr: number;
  cancellation: { rules: { part: string; rule: string }[]; strictest: string; summary: string };
}
export interface TripBooking { seed: number; outcome: string; summary: string; legs: { leg: string; label: string; status: string; outcome: string; summary: string; steps: BookingStep[] }[] }

// ---------------------------------------------------------------- Supplier Sheets
export interface SheetCandidate { cluster_id: string; name: string; p: number | null; reasons: string[]; listing?: string; supplier?: string }
export interface SheetRoom {
  raw: string; hotel_words: string | null; parsed: string | null; status: "mapped" | "person" | "new"; why: string;
  room_id: string | null; room: string | null; confidence: number; rows: number[]; prices: { meal: string | null; price: number; cancel: string | null }[];
}
export interface SheetHotel {
  sheet_id: string; name: string; address: string | null; phone: string | null; lat: number | null; lng: number | null; star: number | null;
  rows: number[]; decision: "matched" | "review" | "new"; why: string; candidates: SheetCandidate[];
  options: { room_id: string; name: string }[]; rooms: SheetRoom[]; also_as?: string[];
}
export interface SheetResult {
  file: string;
  sheet: { columns: Record<string, string>; unused_columns: string[]; rows: number; truncated: boolean };
  summary: { rows: number; names: number; hotels: number; matched: number; new: number; review: number; listed_twice: number;
    room_names: number; rooms_mapped: number; rooms_person: number; rooms_new: number; short_codes: number };
  hotels: SheetHotel[]; listed_twice: { cluster_id: string; name: string; as: string[] }[];
  thresholds: { auto_merge: number; review_floor: number };
  check: null | { hotels: Record<string, number>; rooms: Record<string, number>; note: string };
}
export interface SheetSample { supplier: string; synthetic: boolean; rows: number; files: Record<string, string> }

// ---------------------------------------------------------------- Canon: imports and the catalogue
export type ImportStatus = "draft" | "applied" | "removed";
export interface ImportMeta {
  id: string; file: string; supplier: string; status: ImportStatus; uploaded_at: string; applied_at: string | null; removed_at: string | null;
  checked_at: string; sha256: string; bytes: number; layout: string; summary: SheetResult["summary"] & { rates: number };
}
export interface Condition { kind: "discount" | "markup" | "min_stay" | "booking_window" | "dynamic_dates" | "rate_basis" | "note"
    | "tax" | "city_tax" | "extra_bed" | "children" | "validity"; text: string;
  percent?: number; included?: boolean; per?: string | null; free_under?: number | null; age?: number | null; min_nights?: number; max_nights?: number | null; fee?: number | null; from?: string | null; to?: string | null; source_supplier?: string }
export interface ImportRoom extends SheetRoom { code: string | null; rate_count: number; price_from: number | null; extras: Record<string, string>; decided?: boolean; audit_id?: string; learned?: boolean }
export interface ImportHotel extends Omit<SheetHotel, "rooms" | "candidates"> {
  name_from_file: boolean; tabs: string[]; rooms: ImportRoom[]; conditions: Condition[]; rate_plans: string[]; seasons: number;
  candidates: (SheetCandidate & { kind: "inventory" | "imported" })[];
  final: null | { kind: "inventory" | "imported" | "new"; id: string | null; name: string };
  by_person: boolean; audit_id: string | null; learned?: string | null;
}
export interface ImportView {
  meta: ImportMeta; file: string; layout: string; currency: string | null; warnings: string[];
  tabs: { tab: string; layout: string | null; hotels: number | null; rates: number | null }[];
  summary: ImportMeta["summary"]; hotels: ImportHotel[]; cities?: { id: string; name: string; hotels: number }[]; thresholds: { auto_merge: number; review_floor: number };
  check: SheetResult["check"]; progress: { hotels_resolved: number; hotels: number; rooms_resolved: number; rooms: number; waiting: number };
  sheet?: { columns: Record<string, string>; unused_columns: string[]; column_how?: Record<string, { header: string; how: "exact" | "learned" | "similar"; confidence: number }> };
}
export interface ImportSample { name: string; supplier: string; description: string; files: Record<string, string> }
export interface CatalogueSummary {
  inventory_hotels: number; imported_hotels: number; listings: number; imports: Record<ImportStatus, number>;
  sheet_rates: number; hotels_with_sheets: number; waiting: number;
}
export interface CatalogueItem {
  id: string; kind: "inventory" | "imported"; name: string; star: number | null; suppliers: string[]; listings: number;
  sheets: string[]; rooms: number; rates: number; offers: number; lat: number | null; lng: number | null;
}
export interface CatalogueList { total: number; shown: number; items: CatalogueItem[]; counts: { inventory: number; imported: number; with_sheets: number; listings: number } }
export interface SheetRate {
  room: string; code: string | null; plan: string; season_from: string | null; season_to: string | null; season: string | null;
  days: string | null; occupancy: string | null; price: number; currency: string | null; room_id: string | null; room_name: string;
  room_status: string; source_supplier: string; source_file: string; import_id: string; meal?: string | null; cancel?: string | null;
  status?: "current" | "superseded" | "expired"; superseded_by?: string; tax?: string | null;
}
export interface CatalogueHotel {
  id: string; kind: "inventory" | "imported"; name: string; star: number | null; address: string | null;
  suppliers?: string[]; sources: { import_id: string; supplier: string; file: string; as_written: string }[];
  rooms: { id: string; name: string; code: string | null; sources: string[]; extras?: Record<string, string>; from_sheet?: boolean }[];
  rates: SheetRate[]; conditions: Condition[]; plans: string[]; lat?: number | null; lng?: number | null;
  rate_versions?: { current: number; superseded: number; expired: number };
}
export interface PendingItem {
  kind: "hotel" | "room"; import_id: string; supplier: string; file: string; import_status: ImportStatus; sheet_id: string; hotel_as_written: string;
  why: string; candidates?: (SheetCandidate & { kind: string })[]; rooms?: number; rates?: number; address?: string | null;
  room?: string; code?: string | null; options?: { room_id: string; name: string }[]; hotel?: string;
}

export interface DiscoverListing {
  listing_id: string; supplier: string; title: string; description: string; price_pp: number;
  rating: number | null; reviews: number | null; honour_rate: number | null; cheapest: boolean;
}
export interface DiscoverProduct {
  product_id: string; attraction: string; name: string;
  about: { text: string; source: string; license: string; title?: string } | null;
  dna: { label: string; value: string }[]; hours: number | null; listings: DiscoverListing[];
  price_from: number; price_to: number; other_variants: { product_id: string; name: string }[]; image?: ImageRef | null;
  sheet_offers?: { supplier: string; file: string; title: string; price: number | null; currency: string | null; import_id: string }[];
}

/** Sightseeing-sheet imports (kept apart from hotel sheets). */
export interface TourImportRow {
  id: string; row: number; title: string; description: string | null; code: string | null; price: number | null; child_price: number | null;
  currency: string | null; dna: Record<string, string>; attraction_id: string | null; attraction: string | null; attraction_how: string;
  candidates: { variant_id: string; name: string }[]; status: "matched" | "review" | "new"; variant_id?: string | null; variant_name?: string | null;
  why: string; decided?: boolean; audit_id?: string;
}
export interface TourImportView extends ImportMeta {
  kind: "tours"; currency: string | null; tours: TourImportRow[]; counts: { matched: number; review: number; new: number };
  sheet?: { columns: Record<string, string>; unused_columns: string[] }; notes: string[]; conditions: Condition[];
}

/** Full trip bundles (/api/trips/plan): hotel, airport cars, must-do activities and a car for every leg. */
export interface TripPart { kind: "hotel" | "airport" | "activity" | "transfer"; title: string; option?: string; supplier: string; price: number; separate: number; cancel: string; secure: number; nights?: number; minutes?: number }
export interface TripActivity extends TripPart {
  attraction_id: string; product_id: string; suppliers: string[]; hours: number | null; pickup: boolean; rating: number;
  image: ImageRef | null; must_do: boolean; share: number; own_way: boolean;
}
export interface TripStop { activity: TripActivity; out: TripPart | null; back: TripPart | null }
export interface TripDay { day: number; date: string; label: "Arrive" | "Sightseeing" | "Free day" | "Depart"; items?: TripPart[]; stops?: TripStop[] }
export interface TripMore { attraction_id: string; attraction: string; share: number; must_do: boolean; price_pp: number; option: string; rank?: number }
export interface TripBasis { step: string; how: string; text: string }
export interface TripPlan {
  hotel_id: string; hotel: string; zone: string; zone_name: string; nights: number; party: string; market: string; pax: number;
  days: TripDay[]; skipped: { attraction_id: string; attraction: string; reason: string }[]; more: TripMore[];
  status: "ready" | "blocked"; reasons: string[]; bookings: number; tbo_cost: number; separate: number; friction: number; sell: number;
  agent_saving: number; agent_saving_inr: number; margin: number; margin_inr: number; promise: number; must_do_rule: string; basis?: TripBasis[];
  trip_id: string; decision: { decision: "approve" | "reject"; audit_id: string; ts: string; approver: string } | null; decision_stale: boolean;
}
export interface TripHotel { hotel_id: string; name: string; star: number; zone: string; default?: boolean }

/** Supplier negotiation (/api/negotiation): who charges TBO more than the market for identical products. */
export interface NegMeasure { answered: number; cut: number; met_target: number; raised: number; avg_cut_pct: number;
  ask_achieved: number | null; still_above_market: number; saving_90d: number }
export interface NegSupplier {
  supplier_id: string; supplier: string; compared: number; overpriced: number; consistency: number; median_premium: number;
  median_premium_all: number; hotels: number; tours: number; spend: number; at_stake: number; bookings: number;
  honour: Record<string, number>; market_honour: Record<string, number>; rounds: number; last_round: NegMeasure | null;
}
export interface NegOverview { city: string; window_days: number; as_of: string; overpriced_at: number; suppliers: NegSupplier[]; at_stake: number; source: string }
export interface NegLine {
  ref: string; key: string; kind: "hotel" | "sightseeing"; product_id: string; title: string; detail: string; link: string; as_listed: string;
  cancel: string; unit: string; price: number; market: number; cheapest: number; peers: number; premium: number; overpriced: boolean;
  target: number | null; bookings: number; spend: number; at_stake: number;
}
export interface NegRoundLine { ref: string; title: string; detail: string; before: number; target: number; after: number; market: number; spend: number }
export interface NegRound { ts: string; filename: string; lines: NegRoundLine[]; unknown: string[]; blank: number; measure: NegMeasure }
export interface NegDetail extends NegSupplier { city: string; window_days: number; overpriced_at: number; brief: string; lines: NegLine[]; fair: NegLine[]; history: NegRound[] }
