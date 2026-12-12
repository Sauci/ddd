import { useState } from "react";
import type { ListedFinding } from "../api/types";
import {
  ComponentTableView,
  ComponentUnreadView,
  type DeclarationLine,
} from "./ComponentTableView";

export default { title: "Components / ComponentTableView" };

const POINTER = (index: number) => `component.interface[${index}]`;

/** A finding filed on the declaration at `index`, as the page groups one onto its row. */
function filed(
  index: number,
  severity: ListedFinding["severity"],
  check: string,
  message: string,
): ListedFinding {
  return {
    file: "C:/work/demo/components/controller.ddd.json",
    check,
    severity,
    message,
    pointer: `${POINTER(index)}.definition`,
    line: null,
    column: null,
    notes: [],
    route: null,
    key: JSON.stringify([index, severity, check, message]),
  };
}

/** A row as the server answers it, the others of its cells left to say nothing. */
function line(
  index: number,
  row: Partial<DeclarationLine> & Pick<DeclarationLine, "name" | "shape" | "grid">,
): DeclarationLine {
  return {
    id: POINTER(index),
    scope: "local",
    kind: "measurement",
    type: "uint16",
    unit: "",
    own: [],
    ...row,
  };
}

/** What each column holds, one case to a row, as `GET /api/component` answers a Controller of the
 * demo with a few declarations beside it: a measurement of its own unit; a value block of four (a
 * button, its shape the dimensions); a block initialised with text, whose page shows the text, a
 * button too; a parameter naming a scalar type, whose unit - hertz - is the type's, not its own; a
 * block of three dimensions, shown and not offered, a grid drawing at most two; a curve naming a
 * structure, whose grid is refused, plain text with an error beside it; a declaration naming a
 * structure, no shape at all; and one whose name the file does not state. */
const ROWS: readonly DeclarationLine[] = [
  line(0, {
    scope: "input",
    name: "ValueA",
    type: "uint8",
    unit: "%",
    shape: "scalar",
    grid: true,
  }),
  line(1, { scope: "input", name: "ValueB", unit: "V", shape: "4", grid: true }),
  line(2, { scope: "output", name: "StateName", type: "uint8", shape: "16", grid: true }),
  line(3, {
    kind: "parameter",
    name: "GainA",
    type: "Gain_t",
    unit: "Hz",
    shape: "scalar",
    grid: true,
  }),
  line(4, {
    kind: "value_block",
    name: "Cube",
    type: "uint8",
    shape: "2 \u00d7 2 \u00d7 3",
    grid: false,
  }),
  line(5, {
    kind: "curve",
    name: "PairCurve",
    type: "Pair_t",
    shape: "curve",
    grid: false,
    own: [
      filed(5, "error", "type-kind", "a curve cannot name a structure"),
      filed(5, "info", "missing-id", "no id"),
    ],
  }),
  line(6, { scope: "output", name: "Sampled", type: "Pair_t", shape: null, grid: false }),
  line(7, { name: "declaration 8", kind: null, type: null, shape: null, grid: false }),
];

/** Holds its own selection, as the page does: a click in the table moves it. */
function Table({
  rows = ROWS,
  on,
  stopped = false,
}: {
  rows?: readonly DeclarationLine[];
  on?: string;
  stopped?: boolean;
}) {
  const [selected, setSelected] = useState<string | undefined>(on);
  return (
    <ComponentTableView
      name="Controller"
      rows={rows}
      rowsToCome={false}
      selected={new Set(selected === undefined ? [] : [selected])}
      stopped={stopped}
      onSelect={setSelected}
      onValues={() => {}}
      onUnit={() => {}}
    />
  );
}

/** Every column's cases: the Shape button where the server says a grid opens, the shape beside
 * it as plain text where it does not, and the Unit column reading the type's unit for a
 * declaration naming one. */
export const EveryColumn = () => <Table />;

/** The row of a declaration selected, as it is while its panel is open. */
export const Selected = () => <Table on={POINTER(3)} />;

/** The page stopped: its buttons disabled, every cell still read. */
export const Stopped = () => <Table stopped />;

/** An interface that declares nothing: the page draws a box with nothing in it, its header cut
 * away (`tableDrawn`, lib/filter.ts). */
export const NoDeclarations = () => <Table rows={[]} />;

/** A file that does not load: the server's reason where the table would be. */
export const FileDoesNotLoad = () => (
  <ComponentUnreadView
    error="C:/work/demo/components/controller.ddd.json is not valid JSON: Expecting ',' delimiter: line 12 column 5"
    readFailed={null}
  />
);

/** A newer read that failed over an answer kept for the file: its banner above the reason. */
export const ANewerReadFailed = () => (
  <ComponentUnreadView
    error="C:/work/demo/components/controller.ddd.json is not valid JSON: Expecting ',' delimiter: line 12 column 5"
    readFailed="ddd gui failed on this request; the terminal it runs in shows why"
  />
);
