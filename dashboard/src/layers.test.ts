// @vitest-environment node
/**
 * The dashboard's modules sit in layers, and import only from the layers below.
 *
 * A module may import from any layer below its own, never from its own layer or
 * one above, which also rules out import cycles. Every module needs a layer, so
 * a new module has to be given a place here before this test passes. Tests and
 * their helpers are left out. Type-only imports count like any other.
 * tests/test_layers.py checks the backend and the agent the same way.
 */
import { readdirSync, readFileSync } from "node:fs";
import ts from "typescript";
import { expect, it } from "vitest";

/** The dashboard's layers, top to bottom. */
const LAYERS = [
  ["main"],
  ["App"],
  ["Queue", "ClaimPage", "InstructionsPage"],
  ["DecisionPanel", "FailedRuns", "RunPanel", "Steps"],
  ["HandlerActions"],
  ["Panel", "badges"],
  ["queueView"],
  ["format"],
  ["api"],
  ["schema"],
];

const SOURCE = new URL(".", import.meta.url);
const MODULE_FILE = /\.tsx?$/;
/** Tests, and the helpers only tests import. */
const TEST_FILE = /\.test\.tsx?$|\.testUtils\.tsx?$|^testData\.ts$/;

type Graph = Map<string, Set<string>>;

/** The modules in this folder that a module's source imports, by name. */
function importsOf(source: string): Set<string> {
  const { importedFiles } = ts.preProcessFile(source, true, false);
  return new Set(
    importedFiles
      .map((file) => file.fileName)
      .filter((name) => name.startsWith("./") && !name.endsWith(".css"))
      .map((name) => name.slice("./".length)),
  );
}

/** Map each of the dashboard's modules to the modules it imports. */
function dashboardGraph(): Graph {
  const graph: Graph = new Map();
  const files = readdirSync(SOURCE).filter(
    (file) => MODULE_FILE.test(file) && !TEST_FILE.test(file),
  );
  for (const file of files) {
    const source = readFileSync(new URL(file, SOURCE), "utf8");
    graph.set(file.replace(MODULE_FILE, ""), importsOf(source));
  }
  return graph;
}

/** Say what breaks the layers, in plain words. */
function violations(layers: string[][], graph: Graph): string[] {
  const layerOf = new Map(
    layers.flatMap((layer, depth) =>
      layer.map((name) => [name, depth] as const),
    ),
  );
  const byName = (a: string, b: string) => a.localeCompare(b);
  const found = [...layerOf.keys()]
    .filter((name) => !graph.has(name))
    .toSorted(byName)
    .map((name) => `${name} has a layer but isn't a module`);
  for (const name of [...graph.keys()].toSorted(byName)) {
    const depth = layerOf.get(name);
    if (depth === undefined) {
      found.push(`${name} has no layer`);
      continue;
    }
    for (const target of [...(graph.get(name) ?? [])].toSorted(byName)) {
      const targetDepth = layerOf.get(target);
      if (targetDepth !== undefined && targetDepth <= depth) {
        found.push(`${name} imports ${target}, which isn't in a lower layer`);
      }
    }
  }
  return found;
}

it("keeps each module's imports to the layers below", () => {
  expect(violations(LAYERS, dashboardGraph())).toEqual([]);
});

const LAYERED = [["top"], ["middle", "beside"], ["bottom"]];

function graphOf(imports: Record<string, string[]>): Graph {
  return new Map(
    Object.entries(imports).map(([name, targets]) => [name, new Set(targets)]),
  );
}

it("finds an import from the same layer", () => {
  const graph = graphOf({
    top: [],
    middle: ["beside"],
    beside: [],
    bottom: [],
  });
  expect(violations(LAYERED, graph)).toEqual([
    "middle imports beside, which isn't in a lower layer",
  ]);
});

it("finds an import from a higher layer", () => {
  const graph = graphOf({
    top: ["middle"],
    middle: [],
    beside: [],
    bottom: ["top"],
  });
  expect(violations(LAYERED, graph)).toEqual([
    "bottom imports top, which isn't in a lower layer",
  ]);
});

it("needs a layer for each module, and a module for each layer", () => {
  const graph = graphOf({ top: [], middle: [], bottom: [], new: ["bottom"] });
  expect(violations(LAYERED, graph)).toEqual([
    "beside has a layer but isn't a module",
    "new has no layer",
  ]);
});

it("finds every kind of import, type-only ones included", () => {
  const source = `
import { useState } from "react";
import { Queue } from "./Queue";
import type { Claim } from "./api";
import { Amount, type Row } from "./Panel";
import "./styles.css";
export { money } from "./format";
export type { Step } from "./Steps";
`;
  expect(importsOf(source)).toEqual(
    new Set(["Queue", "api", "Panel", "format", "Steps"]),
  );
});
