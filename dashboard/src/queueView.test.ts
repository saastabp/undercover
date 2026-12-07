import { expect, it } from "vitest";
import type { ClaimSummary, Status } from "./api";
import {
  DEFAULT_VIEW,
  pageOf,
  pageSize,
  readView,
  viewHash,
  type QueueView,
} from "./queueView";
import { CLAIM, summaryOf } from "./testData";

/** Claims CLM-1001 onward, in one state. */
function claims(count: number, status: Status, from = 1001): ClaimSummary[] {
  return Array.from({ length: count }, (_, index) => ({
    ...summaryOf(CLAIM),
    claim_id: `CLM-${String(from + index)}`,
    status,
  }));
}

/** 25 claims: 20 waiting, then 5 decided. */
const QUEUE = [...claims(20, "waiting"), ...claims(5, "decided", 1021)];

function ids(page: { claims: ClaimSummary[] }): string[] {
  return page.claims.map((claim) => claim.claim_id);
}

it.each<QueueView>([
  DEFAULT_VIEW,
  { state: "waiting", show: 10, page: 2 },
  { state: "left_for_handler", show: 50, page: 1 },
  { state: null, show: 25, page: 3 },
])("reads back a view it wrote to the address: %j", (view) => {
  expect(readView(viewHash(view))).toEqual(view);
});

it("writes the default view as #/, and only the values that differ from it", () => {
  expect(viewHash(DEFAULT_VIEW)).toBe("#/");
  expect(viewHash({ state: "waiting", show: 10, page: 2 })).toBe(
    "#/?state=waiting&show=10&page=2",
  );
  expect(viewHash({ ...DEFAULT_VIEW, page: 3 })).toBe("#/?page=3");
});

it.each([
  "",
  "#/",
  "#/nowhere",
  "#/?state=open",
  "#/?show=7",
  "#/?page=0",
  "#/?page=x",
  "#/?page=-1",
  "#/?page=1.5",
])("falls back to the default view for %j", (hash) => {
  expect(readView(hash)).toEqual(DEFAULT_VIEW);
});

it("keeps the values that make sense beside one that doesn't", () => {
  expect(readView("#/?state=decided&show=7&page=2")).toEqual({
    state: "decided",
    show: 25,
    page: 2,
  });
});

it("reads a page size, with the default for any other", () => {
  expect(pageSize("10")).toBe(10);
  expect(pageSize("50")).toBe(50);
  expect(pageSize("7")).toBe(25);
  expect(pageSize(null)).toBe(25);
});

it("shows a page at a time, in the queue's order", () => {
  const first = pageOf(QUEUE, { state: null, show: 10, page: 1 });
  expect(ids(first)).toEqual(ids({ claims: QUEUE.slice(0, 10) }));
  expect(first).toMatchObject({
    total: 25,
    page: 1,
    pages: 3,
    first: 1,
    last: 10,
  });

  const third = pageOf(QUEUE, { state: null, show: 10, page: 3 });
  expect(ids(third)).toEqual(ids({ claims: QUEUE.slice(20) }));
  expect(third).toMatchObject({ page: 3, first: 21, last: 25 });

  const all = pageOf(QUEUE, { state: null, show: 50, page: 1 });
  expect(all).toMatchObject({ total: 25, pages: 1, first: 1, last: 25 });
});

it("shows only the claims in the chosen state", () => {
  const decided = pageOf(QUEUE, { state: "decided", show: 10, page: 1 });
  expect(ids(decided)).toEqual([
    "CLM-1021",
    "CLM-1022",
    "CLM-1023",
    "CLM-1024",
    "CLM-1025",
  ]);
  expect(decided).toMatchObject({ total: 5, pages: 1, first: 1, last: 5 });
});

it("shows the last page for a page past the end", () => {
  const past = pageOf(QUEUE, { state: "waiting", show: 10, page: 5 });
  expect(past).toMatchObject({ page: 2, pages: 2, first: 11, last: 20 });
});

it("shows nothing, on page 1 of 1, when no claim is in the state", () => {
  const none = pageOf(QUEUE, { state: "in_progress", show: 10, page: 3 });
  expect(none).toEqual({
    claims: [],
    total: 0,
    page: 1,
    pages: 1,
    first: 0,
    last: 0,
  });
});
