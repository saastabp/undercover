import { useEffect, useId, useState, type ReactNode } from "react";
import { getInstructions, type Instructions } from "./api";

/** The UnderCover Agent's instructions, read only: for running the queue and for working a claim. */
export function InstructionsPage() {
  const [instructions, setInstructions] = useState<Instructions | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getInstructions()
      .then(setInstructions)
      .catch(() => {
        setFailed(true);
      });
  }, []);

  let body: ReactNode;
  if (failed) {
    body = (
      <p className="alert" role="alert">
        The instructions couldn't be loaded. Check that the backend is running.
      </p>
    );
  } else if (instructions === null) {
    body = <p className="muted">Loading the instructions…</p>;
  } else {
    body = (
      <>
        <Document title="Running the queue" text={instructions.queue} />
        <Document title="Working a claim" text={instructions.claim} />
      </>
    );
  }

  return (
    <>
      <h1>Agent instructions</h1>
      <p className="muted">
        The UnderCover Agent runs the queue and works each claim from these
        instructions. They can't be changed here.
      </p>
      {body}
    </>
  );
}

function Document({ title, text }: Readonly<{ title: string; text: string }>) {
  const id = useId();
  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <pre className="instructions">{text}</pre>
    </section>
  );
}
