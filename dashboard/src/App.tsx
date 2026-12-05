import { useEffect, useState } from "react";
import { ClaimPage } from "./ClaimPage";
import { Queue } from "./Queue";

const CLAIM_ROUTE = /^#\/claims\/([^/]+)$/;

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

/** The dashboard: the queue at #/ and each claim at #/claims/CLM-1001. */
export function App() {
  const claimId = CLAIM_ROUTE.exec(useHash())?.[1];
  return (
    <>
      <header className="top">
        <a className="brand" href="#/">
          UnderCover
        </a>
        <span className="tagline">Claims desk</span>
      </header>
      <main>
        {claimId === undefined ? (
          <Queue />
        ) : (
          <ClaimPage key={claimId} claimId={decodeURIComponent(claimId)} />
        )}
      </main>
    </>
  );
}
