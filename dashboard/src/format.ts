import type { DecisionKind, PaymentState, Status, TodoStatus } from "./api";

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const day = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeZone: "UTC",
});
const moment = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
});
const clock = new Intl.DateTimeFormat("en-US", { timeStyle: "medium" });

/** The states in the order a claim moves through them, then the one it can fall out to. */
export const STATUSES: Status[] = [
  "waiting",
  "in_progress",
  "waiting_for_signoff",
  "decided",
  "left_for_handler",
];

export const STATUS_LABELS: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  waiting_for_signoff: "Waiting for sign-off",
  decided: "Decided",
  left_for_handler: "Left for a handler",
};

export const TODO_LABELS: Record<TodoStatus, string> = {
  to_do: "To do",
  in_progress: "In progress",
  done: "Done",
  left_for_handler: "Left for a handler",
};

export const DECISION_LABELS: Record<DecisionKind, string> = {
  approve: "Approved",
  decline: "Declined",
  refer: "Referred",
};

export const PAYMENT_LABELS: Record<PaymentState, string> = {
  paid: "Paid",
  to_confirm: "To confirm",
};

/** An amount in US dollars, such as $1,250.00. */
export function money(amount: number): string {
  return dollars.format(amount);
}

/** A date such as 2026-06-24, as Jun 24, 2026, the same in every time zone. */
export function date(isoDate: string): string {
  return day.format(new Date(isoDate));
}

/** A moment such as 2026-12-05T01:21:29+00:00, in the browser's time zone. */
export function dateTime(isoTime: string): string {
  return moment.format(new Date(isoTime));
}

/** A moment's time of day to the second, such as 3:21:29 PM, in the browser's time zone. */
export function time(isoTime: string): string {
  return clock.format(new Date(isoTime));
}

const IN_WORDS: Partial<Record<number, string>> = { 1: "once", 2: "twice" };

/** How many times something happened: once, twice, then 3 times and so on. */
export function times(count: number): string {
  return IN_WORDS[count] ?? `${String(count)} times`;
}

/** A code such as trip_delay, as Trip delay. */
export function label(code: string): string {
  const words = code.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
