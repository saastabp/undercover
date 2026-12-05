import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim } from "./api";
import { HandlerActions } from "./HandlerActions";
import {
  CLAIM,
  DECISION,
  HANDLERS,
  LARGE,
  SIGN_OFF,
  payment,
  serve,
} from "./testData";

const WAITING_FOR_SIGNOFF: Claim = {
  ...CLAIM,
  status: "waiting_for_signoff",
  decision: LARGE,
};

const TO_CONFIRM: Claim = {
  ...WAITING_FOR_SIGNOFF,
  status: "decided",
  sign_off: SIGN_OFF,
  payment_state: "to_confirm",
};

const PAID: Claim = {
  ...TO_CONFIRM,
  payment: payment(1250, "HND-02", "Marcus Oyelaran"),
  payment_state: "paid",
};

const SIGN_OFF_PATH = "/api/claims/CLM-1001/sign-off";
const CONFIRM_PATH = "/api/claims/CLM-1001/confirm-payment";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Chooses a handler once the picker has loaded them. */
async function choose(name: string) {
  const option = await screen.findByRole("option", { name });
  fireEvent.change(screen.getByLabelText("Handler"), {
    target: { value: option.getAttribute("value") },
  });
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole("button", { name });
}

it("signs off a claim waiting for sign-off as the chosen handler", async () => {
  const fetchMock = serve({
    "/api/handlers": HANDLERS,
    [`POST ${SIGN_OFF_PATH}`]: TO_CONFIRM,
  });
  const onDone = vi.fn();
  render(<HandlerActions claim={WAITING_FOR_SIGNOFF} onDone={onDone} />);

  expect(button("Sign off").disabled).toBe(true);
  expect(screen.queryByRole("button", { name: /Confirm payment/ })).toBeNull();
  await choose("Dana Whitfield");
  expect(
    screen.getAllByRole("option").map((option) => option.textContent),
  ).toEqual([
    "Choose a handler",
    "Dana Whitfield",
    "Marcus Oyelaran",
    "Priya Raman",
  ]);
  fireEvent.click(button("Sign off"));
  expect(button("Sign off").disabled).toBe(true);

  await waitFor(() => {
    expect(onDone).toHaveBeenCalledWith(TO_CONFIRM);
  });
  expect(fetchMock).toHaveBeenCalledWith(SIGN_OFF_PATH, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ handler_id: "HND-01" }),
  });
});

it("confirms the payment of a signed-off claim, for its approved amount", async () => {
  const fetchMock = serve({
    "/api/handlers": HANDLERS,
    [`POST ${CONFIRM_PATH}`]: PAID,
  });
  const onDone = vi.fn();
  render(<HandlerActions claim={TO_CONFIRM} onDone={onDone} />);

  expect(screen.queryByRole("button", { name: "Sign off" })).toBeNull();
  await choose("Marcus Oyelaran");
  fireEvent.click(button("Confirm payment of $1,250.00"));

  await waitFor(() => {
    expect(onDone).toHaveBeenCalledWith(PAID);
  });
  expect(fetchMock).toHaveBeenCalledWith(
    CONFIRM_PATH,
    expect.objectContaining({
      body: JSON.stringify({ handler_id: "HND-02", amount: 1250 }),
    }),
  );
});

it("starts the payment with a fresh picker once the claim is signed off", async () => {
  serve({ "/api/handlers": HANDLERS });
  const { rerender } = render(
    <HandlerActions claim={WAITING_FOR_SIGNOFF} onDone={vi.fn()} />,
  );
  await choose("Dana Whitfield");

  rerender(<HandlerActions claim={TO_CONFIRM} onDone={vi.fn()} />);
  await screen.findByRole("option", { name: "Dana Whitfield" });
  expect(screen.getByLabelText<HTMLSelectElement>("Handler").value).toBe("");
  expect(button("Confirm payment of $1,250.00").disabled).toBe(true);
});

it.each<[string, Claim, string, string, string]>([
  [
    "sign-off",
    WAITING_FOR_SIGNOFF,
    "Sign off",
    `POST ${SIGN_OFF_PATH}`,
    "Couldn't sign off",
  ],
  [
    "payment",
    TO_CONFIRM,
    "Confirm payment of $1,250.00",
    `POST ${CONFIRM_PATH}`,
    "Couldn't confirm the payment",
  ],
])(
  "shows the backend's reason when it refuses the %s",
  async (_, claim, name, route, failed) => {
    serve({
      "/api/handlers": HANDLERS,
      [route]: Response.json(
        { detail: "Handler HND-03 can't approve payouts over the limit" },
        { status: 403 },
      ),
    });
    const onDone = vi.fn();
    render(<HandlerActions claim={claim} onDone={onDone} />);
    await choose("Priya Raman");
    fireEvent.click(button(name));

    expect((await screen.findByRole("alert")).textContent).toBe(
      `${failed}: Handler HND-03 can't approve payouts over the limit`,
    );
    expect(button(name).disabled).toBe(false);
    expect(onDone).not.toHaveBeenCalled();
  },
);

it("says to check the backend when it can't be reached", async () => {
  serve({ "/api/handlers": HANDLERS });
  render(<HandlerActions claim={WAITING_FOR_SIGNOFF} onDone={vi.fn()} />);
  await choose("Dana Whitfield");
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
  );
  fireEvent.click(button("Sign off"));

  expect((await screen.findByRole("alert")).textContent).toBe(
    "Couldn't sign off. Check that the backend is running.",
  );
});

it("says so when the handlers can't be loaded", async () => {
  serve({});
  render(<HandlerActions claim={WAITING_FOR_SIGNOFF} onDone={vi.fn()} />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The handlers couldn't be loaded. Check that the backend is running.",
  );
});

it.each<[string, Claim]>([
  ["waiting", CLAIM],
  [
    "approved within the limit",
    { ...CLAIM, status: "decided", decision: DECISION },
  ],
  ["signed off and paid", PAID],
  [
    "declined",
    {
      ...CLAIM,
      status: "decided",
      decision: { ...DECISION, decision: "decline", payout: 0 },
    },
  ],
])("offers nothing on a claim %s", (_, claim) => {
  const fetchMock = serve({ "/api/handlers": HANDLERS });
  const { container } = render(
    <HandlerActions claim={claim} onDone={vi.fn()} />,
  );
  expect(container.innerHTML).toBe("");
  expect(fetchMock).not.toHaveBeenCalled();
});
