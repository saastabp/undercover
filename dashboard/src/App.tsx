import { useEffect, useState, type ReactNode } from "react";
import { ClaimPage } from "./ClaimPage";
import { InstructionsPage } from "./InstructionsPage";
import { Queue } from "./Queue";
import { DEFAULT_VIEW, readView, viewHash } from "./queueView";

const CLAIM_ROUTE = /^#\/claims\/([^/]+)$/;
const INSTRUCTIONS = "#/instructions";
const QUEUE = "queue";

/** The screen an address shows: the address itself for a claim or the instructions, and the queue for every view of it. */
function screenOf(hash: string): string {
  return CLAIM_ROUTE.test(hash) || hash === INSTRUCTIONS ? hash : QUEUE;
}

interface Address {
  hash: string;
  /** The address of the last view of the queue shown. */
  lastQueue: string;
}

/**
 * The address, and the last view of the queue shown. A new screen starts at
 * the top of the page; a new view of the queue keeps its place.
 */
function useAddress(): Address {
  const [address, setAddress] = useState<Address>(() => {
    const hash = window.location.hash;
    return {
      hash,
      lastQueue: screenOf(hash) === QUEUE ? hash : viewHash(DEFAULT_VIEW),
    };
  });
  useEffect(() => {
    let shown = window.location.hash;
    const update = () => {
      const hash = window.location.hash;
      if (screenOf(hash) !== screenOf(shown)) {
        document.documentElement.scrollTop = 0;
      }
      shown = hash;
      setAddress((previous) => ({
        hash,
        lastQueue: screenOf(hash) === QUEUE ? hash : previous.lastQueue,
      }));
    };
    window.addEventListener("hashchange", update);
    return () => {
      window.removeEventListener("hashchange", update);
    };
  }, []);
  return address;
}

/**
 * The dashboard: the queue at #/, with its view in the address as in
 * #/?state=waiting&show=10&page=2, each claim at #/claims/CLM-1001 and the
 * instructions at #/instructions.
 */
export function App() {
  const { hash, lastQueue } = useAddress();
  const claimId = CLAIM_ROUTE.exec(hash)?.[1];
  const onInstructions = hash === INSTRUCTIONS;
  const onQueue = claimId === undefined && !onInstructions;

  let page: ReactNode;
  if (claimId !== undefined) {
    page = (
      <ClaimPage
        key={claimId}
        claimId={decodeURIComponent(claimId)}
        queueView={readView(lastQueue)}
      />
    );
  } else if (onInstructions) {
    page = <InstructionsPage />;
  } else {
    page = <Queue view={readView(hash)} />;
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
