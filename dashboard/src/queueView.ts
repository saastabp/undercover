import type { ClaimSummary, Status } from "./api";
import { STATUSES } from "./format";

/** How many claims a page of the queue can show. */
export const PAGE_SIZES = [10, 25, 50] as const;

export type PageSize = (typeof PAGE_SIZES)[number];

/** What the queue shows: the claims in one state, or every claim, so many to a page, and which page. */
export interface QueueView {
  /** Null for every claim. */
  state: Status | null;
  show: PageSize;
  /** Counted from 1. */
  page: number;
}

/** Every claim, 25 to a page, the first page: the queue as it looks without a view in the address. */
export const DEFAULT_VIEW: QueueView = { state: null, show: 25, page: 1 };

/** One page of the queue, as a view shows it. */
export interface QueuePage {
  /** The claims on the page, in the queue's order. */
  claims: ClaimSummary[];
  /** How many claims are in the view's state, or in the queue. */
  total: number;
  /** The page shown, from 1 to pages: a page past the end shows the last one. */
  page: number;
  /** At least 1. */
  pages: number;
  /** The place in the list of the first claim shown, counted from 1, or 0 with none. */
  first: number;
  /** The place of the last claim shown, or 0 with none. */
  last: number;
}

const WHOLE_NUMBER = /^[1-9]\d*$/;

/** A page size written as text, such as "10", or the default for anything else. */
export function pageSize(text: string | null): PageSize {
  return PAGE_SIZES.find((size) => String(size) === text) ?? DEFAULT_VIEW.show;
}

/** The view in an address such as #/?state=waiting&show=10&page=2, with the default for any value that makes no sense. */
export function readView(hash: string): QueueView {
  const query = new URLSearchParams(hash.split("?")[1] ?? "");
  const state = query.get("state");
  const page = query.get("page");
  return {
    state: STATUSES.find((status) => status === state) ?? DEFAULT_VIEW.state,
    show: pageSize(query.get("show")),
    page: page !== null && WHOLE_NUMBER.test(page) ? Number(page) : 1,
  };
}

/** The address of a view, leaving out each value that's the default, so the default view is #/. */
export function viewHash(view: QueueView): string {
  const query = new URLSearchParams();
  if (view.state !== null) {
    query.set("state", view.state);
  }
  if (view.show !== DEFAULT_VIEW.show) {
    query.set("show", String(view.show));
  }
  if (view.page !== 1) {
    query.set("page", String(view.page));
  }
  const text = query.toString();
  return text === "" ? "#/" : `#/?${text}`;
}

/** The page of claims a view shows, from the whole queue. */
export function pageOf(claims: ClaimSummary[], view: QueueView): QueuePage {
  const matching =
    view.state === null
      ? claims
      : claims.filter((claim) => claim.status === view.state);
  const pages = Math.max(1, Math.ceil(matching.length / view.show));
  const page = Math.min(view.page, pages);
  const start = (page - 1) * view.show;
  const shown = matching.slice(start, start + view.show);
  return {
    claims: shown,
    total: matching.length,
    page,
    pages,
    first: shown.length === 0 ? 0 : start + 1,
    last: start + shown.length,
  };
}
