import { afterEach, expect, it, vi } from "vitest";
import { label, money, times } from "./format";

afterEach(() => {
  vi.unstubAllEnvs();
});

/** The formatters, loaded fresh with the machine in the given time zone. */
async function formatIn(timeZone: string) {
  vi.stubEnv("TZ", timeZone);
  vi.resetModules();
  return import("./format");
}

it("shows amounts as US dollars and cents", () => {
  expect(money(0)).toBe("$0.00");
  expect(money(420)).toBe("$420.00");
  expect(money(1250)).toBe("$1,250.00");
  expect(money(100000)).toBe("$100,000.00");
});

it.each(["Pacific/Honolulu", "UTC", "Pacific/Auckland"])(
  "shows a date as the same day in %s",
  async (timeZone) => {
    const { date } = await formatIn(timeZone);
    expect(date("2026-06-24")).toBe("Jun 24, 2026");
  },
);

it("shows a moment in the machine's time zone", async () => {
  const { dateTime } = await formatIn("America/New_York");
  expect(dateTime("2026-12-04T15:30:00+00:00")).toMatch(
    /^Dec 4, 2026, 10:30\sAM$/,
  );
});

it("shows a moment's time of day to the second, in the machine's time zone", async () => {
  const { time } = await formatIn("America/New_York");
  expect(time("2026-12-05T05:37:35+00:00")).toMatch(/^12:37:35\sAM$/);
});

it("turns a code into words", () => {
  expect(label("trip_delay")).toBe("Trip delay");
  expect(label("carrier_report")).toBe("Carrier report");
  expect(label("receipt")).toBe("Receipt");
});

it("says how many times, in words for once and twice", () => {
  expect(times(1)).toBe("once");
  expect(times(2)).toBe("twice");
  expect(times(3)).toBe("3 times");
});
