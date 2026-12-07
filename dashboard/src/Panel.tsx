import { Fragment, useId, type ReactNode } from "react";
import { money } from "./format";

/** A term and its value in a list of facts. */
export type Row = [string, ReactNode];

/** A section of a page under its own heading, which names it for screen readers. */
export function Panel({
  title,
  children,
}: Readonly<{ title: string; children: ReactNode }>) {
  const id = useId();
  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      {children}
    </section>
  );
}

/** Terms and their values, such as a claim's customer and type. */
export function Facts({ rows }: Readonly<{ rows: Row[] }>) {
  return (
    <dl className="facts">
      {rows.map(([term, value]) => (
        <Fragment key={term}>
          <dt>{term}</dt>
          <dd>{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

/** An amount in US dollars, in the monospace font. */
export function Amount({ value }: Readonly<{ value: number }>) {
  return <span className="mono">{money(value)}</span>;
}
