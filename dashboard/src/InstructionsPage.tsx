import { useEffect, useState, type ReactNode } from "react";
import { getInstructions } from "./api";

/** The UnderCover Agent's instructions, read only. */
export function InstructionsPage() {
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getInstructions()
      .then(setText)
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
  } else if (text === null) {
    body = <p className="muted">Loading the instructions…</p>;
  } else {
    body = (
      <section className="panel" aria-label="Instructions">
        <pre className="instructions">{text}</pre>
      </section>
    );
  }

  return (
    <>
      <h1>Agent instructions</h1>
      <p className="muted">
        The UnderCover Agent works every claim from these instructions. They
        can't be changed here.
      </p>
      {body}
    </>
  );
}
