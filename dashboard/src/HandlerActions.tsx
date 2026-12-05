import { useEffect, useState, type SubmitEvent } from "react";
import {
  ApiError,
  confirmPayment,
  listHandlers,
  signOff,
  type Claim,
  type Handler,
} from "./api";
import { money } from "./format";

interface Action {
  button: string;
  failed: string;
  run: (handlerId: string) => Promise<Claim>;
}

/** What a handler can do next on a claim, if anything. */
function actionFor(claim: Claim): Action | null {
  const { claim_id: claimId, decision } = claim;
  if (claim.status === "waiting_for_signoff") {
    return {
      button: "Sign off",
      failed: "Couldn't sign off",
      run: (handlerId) => signOff(claimId, handlerId),
    };
  }
  if (claim.payment_state === "to_confirm" && decision !== null) {
    return {
      button: `Confirm payment of ${money(decision.payout)}`,
      failed: "Couldn't confirm the payment",
      run: (handlerId) => confirmPayment(claimId, handlerId, decision.payout),
    };
  }
  return null;
}

/** A handler's sign-off of a large approval, then the confirmation of its payment. */
export function HandlerActions({
  claim,
  onDone,
}: Readonly<{ claim: Claim; onDone: (claim: Claim) => void }>) {
  const action = actionFor(claim);
  if (action === null) {
    return null;
  }
  return <HandlerForm key={action.button} action={action} onDone={onDone} />;
}

function HandlerForm({
  action,
  onDone,
}: Readonly<{ action: Action; onDone: (claim: Claim) => void }>) {
  const [handlers, setHandlers] = useState<Handler[]>([]);
  const [handlerId, setHandlerId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listHandlers()
      .then(setHandlers)
      .catch(() => {
        setError(
          "The handlers couldn't be loaded. Check that the backend is running.",
        );
      });
  }, []);

  function submit(event: SubmitEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    action
      .run(handlerId)
      .then(onDone)
      .catch((reason: unknown) => {
        setError(
          reason instanceof ApiError
            ? `${action.failed}: ${reason.message}`
            : `${action.failed}. Check that the backend is running.`,
        );
        setBusy(false);
      });
  }

  return (
    <form className="handler-action" onSubmit={submit}>
      <label>
        Handler{" "}
        <select
          value={handlerId}
          onChange={(event) => {
            setHandlerId(event.target.value);
          }}
        >
          <option value="" disabled>
            Choose a handler
          </option>
          {handlers.map((handler) => (
            <option key={handler.handler_id} value={handler.handler_id}>
              {handler.name}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={handlerId === "" || busy}>
        {action.button}
      </button>
      {error !== null && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
