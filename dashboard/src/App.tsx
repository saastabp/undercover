import { useEffect, useState, type ReactNode } from "react";
import { ClaimPage } from "./ClaimPage";
import { InstructionsPage } from "./InstructionsPage";
import { Queue } from "./Queue";

const CLAIM_ROUTE = /^#\/claims\/([^/]+)$/;
const INSTRUCTIONS = "#/instructions";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => {
      setHash(window.location.hash);
      document.documentElement.scrollTop = 0;
    };
    window.addEventListener("hashchange", update);
    return () => {
      window.removeEventListener("hashchange", update);
    };
  }, []);
  return hash;
}

/** The dashboard: the queue at #/, each claim at #/claims/CLM-1001 and the instructions at #/instructions. */
export function App() {
  const hash = useHash();
  const claimId = CLAIM_ROUTE.exec(hash)?.[1];
  const onInstructions = hash === INSTRUCTIONS;
  const onQueue = claimId === undefined && !onInstructions;

  let page: ReactNode;
  if (claimId !== undefined) {
    page = <ClaimPage key={claimId} claimId={decodeURIComponent(claimId)} />;
  } else if (onInstructions) {
    page = <InstructionsPage />;
  } else {
    page = <Queue />;
  }

  return (
    <>
      <header className="top">
        <a className="brand" href="#/">
          UnderCover
        </a>
        <span className="tagline">Claims desk</span>
        <nav aria-label="Main">
          <a href="#/" aria-current={onQueue ? "page" : undefined}>
            Queue
          </a>
          <a
            href={INSTRUCTIONS}
            aria-current={onInstructions ? "page" : undefined}
          >
            Instructions
          </a>
        </nav>
      </header>
      <main>{page}</main>
    </>
  );
}
