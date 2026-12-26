export const REASONS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Not reachable",
  ADDRESS_ISSUE: "Address problem",
  FUTURE_DELIVERY_REQUESTED: "Wants a later day",
  CUSTOMER_REFUSED: "Refused",
  COD_NOT_READY: "Cash not ready",
};
export const LANGUAGES: Record<string, string> = {
  en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil", unknown: "Not known",
};
export const SOURCES: Record<string, string> = {
  outreach: "Real outreach", demo: "Demo chats", eval: "Test endpoint",
};
export const GROUPS: Record<string, string> = {
  needs_human: "Needs a person",
  with_team: "With the team",
  active: "Agent is chatting",
  resolved: "Resolved",
  closed: "Closed",
  opted_out: "Opted out",
  not_contacted: "Not contacted",
  all: "All",
};
export const OUTCOMES: Record<string, string> = {
  reattempt: "New slot booked",
  address_update: "Address corrected",
  prepaid: "Payment link sent",
  rto: "Return confirmed",
  opt_out: "Asked for no messages",
  no_reply: "No reply",
  close_politely: "Closed politely",
  closed_by_team: "Closed by the team",
  already_handled: "Already handled",
};
const HANDOFFS: Record<string, string> = {
  customer_asked: "Customer asked for a person",
  no_reply: "No reply after a reminder",
  not_understood: "Agent could not understand",
  pincode: "Pincode was wrong several times",
  pincode_check_failed: "Pincode check did not work",
  change_after_booking: "Wants to change a booked delivery",
  after_booking: "Question after booking",
  message_during_update: "Wrote again while the TMS was updating",
  promise_blocked: "Message contained a refund or discount",
  not_allowed_reattempt: "This brand does not let the agent book",
  not_allowed_address: "This brand does not let the agent change addresses",
  "not_allowed_payment-mode": "This brand does not let the agent switch payment",
  not_allowed_rto: "This brand does not let the agent return parcels",
  tms_shipment_changed: "Shipment was changed by someone else",
  tms_conflict: "Another change already exists",
};
export const handoff = (code: string) =>
  HANDOFFS[code] ?? (code.startsWith("tms_") ? `TMS refused the change (${code.slice(4)})` : named(code));

/** Codes we have no label for, such as a new failure reason. */
export const named = (code: string) => {
  const words = code.toLowerCase().replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};
export const reason = (code: string) => REASONS[code] ?? named(code);

const clock = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit" });
const dayAndClock = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
export const atTime = (iso: string) => {
  const date = new Date(iso);
  return (date.toDateString() === new Date().toDateString() ? clock : dayAndClock).format(date);
};
export const fullDay = (date: string) =>
  new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" }).format(new Date(`${date}T00:00`));

export function ago(iso: string): string {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} h ago`;
  return `${Math.round(minutes / 1440)} days ago`;
}
export function duration(seconds: number | null): string {
  if (seconds === null) return "–";
  if (seconds < 1) return "under 1 s";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  if (seconds < 48 * 3600) return `${(seconds / 3600).toFixed(1)} h`;
  return `${(seconds / 86400).toFixed(1)} days`;
}
export const rupees = (amount: number | null) => (amount === null ? "–" : `₹${amount.toFixed(2)}`);
export const percent = (part: number, whole: number) => (whole ? `${Math.round((100 * part) / whole)}%` : "–");
