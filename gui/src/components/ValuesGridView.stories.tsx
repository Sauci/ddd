import { type ReactNode, useState } from "react";
import type { PlanReply, ValuesReply } from "../api/types";
import { inPhysical, type TypedCell } from "../lib/objectValues";
import { withTyped } from "../lib/typedCells";
import { holdOf } from "../lib/valuesHold";
import {
  CURVE_CELL_PLAN,
  CURVE_CELLS_PLAN,
  CURVE_TABLE_PLAN,
  PARAMETER_CELL_PLAN,
  VALUE_C_INIT_PLAN,
  VALUES_AXIS,
  VALUES_BLOCK,
  VALUES_BLOCK_PAST_2_53,
  VALUES_BLOCK_WIDE,
  VALUES_CURVE,
  VALUES_CURVE_B,
  VALUES_CURVE_OVER_A_TABLE,
  VALUES_CURVE_TABLED,
  VALUES_MAP,
  VALUES_PARAMETER_A,
  VALUES_SOFTWARE_LABEL,
  VALUES_VALUE_C,
  VALUES_VALUE_D,
} from "../stories/fixtures";
import { Banner } from "../ui/Banner";
import { UndoStripView } from "./UndoStripView";
import { ValuesGridView } from "./ValuesGridView";
import { ValuesPlotView } from "./ValuesPlotView";

export default { title: "Components / ValuesGridView" };

interface Props {
  reply: ValuesReply;
  backTo: string;
  physical: boolean;
  typed?: TypedCell[];
  plan?: PlanReply | null;
  refusal?: string | null;
  /** Whether a table pasted had its first row and column taken for a header. */
  pasteHeader?: boolean;
  changesShown?: boolean;
  busy?: boolean;
  banner?: ReactNode;
}

/** The grid over one scenario's fixtures, with its own toggle, cells typed into and Show changes
 * - kept as ValuesPage.tsx keeps them. */
function View({
  reply,
  backTo,
  physical: initialChosen,
  typed: initialTyped = [],
  plan = null,
  refusal = null,
  pasteHeader = false,
  changesShown: initialChangesShown = false,
  busy = false,
  banner,
}: Props) {
  const [chosen, setChosen] = useState(initialChosen);
  const [typed, setTyped] = useState<readonly TypedCell[]>(initialTyped);
  const [changesShown, setChangesShown] = useState(initialChangesShown);
  return (
    <ValuesGridView
      reply={reply}
      backTo={backTo}
      banner={banner}
      physical={inPhysical(reply, chosen)}
      onPhysical={setChosen}
      typed={typed}
      onTyped={(cell) => setTyped((held) => withTyped(held, cell))}
      plan={plan}
      refusal={refusal}
      pasteHeader={pasteHeader}
      changesShown={changesShown}
      onChangesShown={setChangesShown}
      busy={busy}
      onApply={() => undefined}
      onBack={() => undefined}
      onPaste={() => undefined}
    />
  );
}

export const ACurveAgainstItsAxis = () => (
  <View reply={VALUES_CURVE} backTo="Controller" physical />
);

export const ACurveInRawCounts = () => (
  <View reply={VALUES_CURVE} backTo="Controller" physical={false} />
);

// CurveA under a table of points: no choice between physical and raw, a sentence saying why in its
// place, and the counts its file holds.
export const AnObjectUnderATable = () => (
  <View reply={VALUES_CURVE_TABLED} backTo="Controller" physical />
);

// CurveA's own conversion over an AxisA under a table: the sentence names the axis, and the values
// are in raw with the breakpoints, one reading holding for the whole grid.
export const ACurveAgainstAnAxisUnderATable = () => (
  <View reply={VALUES_CURVE_OVER_A_TABLE} backTo="Controller" physical />
);

export const AMapWithBothHeaders = () => <View reply={VALUES_MAP} backTo="Controller" physical />;

export const AnAxisOnItsOwn = () => <View reply={VALUES_AXIS} backTo="Controller" physical />;

export const AValueBlockOverIndices = () => (
  <View reply={VALUES_BLOCK} backTo="UserInterface" physical />
);

// Each field as wide as its column's longest number: 123456789 and 4000000000 whole, rather than
// fields of one width showing 123456 and 400000, smaller numbers than the ones held.
export const ABlockOfWideNumbers = () => (
  <View reply={VALUES_BLOCK_WIDE} backTo="UserInterface" physical />
);

export const AScalarInitStatedOnce = () => (
  <View reply={VALUES_CURVE_B} backTo="UserInterface" physical />
);

// A scalar is a grid of one cell: ParameterA's 3200 raw reads 800 Hz, with the toggle and the cell
// and no table to paste into and no picture of one point.
export const AScalarAsOneCell = () => (
  <View reply={VALUES_PARAMETER_A} backTo="Controller" physical />
);

export const AScalarInRawCounts = () => (
  <View reply={VALUES_PARAMETER_A} backTo="Controller" physical={false} />
);

// 1000 Hz typed into the one cell: one sentence naming the value, one line in the preview.
export const AScalarMidChange = () => (
  <View
    reply={VALUES_PARAMETER_A}
    backTo="Controller"
    physical
    typed={[{ row: 0, column: 0, typed: "1000", physical: true }]}
    plan={PARAMETER_CELL_PLAN}
    changesShown
  />
);

// A scalar stating no init states no value, so its one cell is hollow; the preview of a value
// typed shows the declaration gaining the line.
export const AScalarGainingAnInit = () => (
  <View
    reply={VALUES_VALUE_C}
    backTo="SensorHub"
    physical
    typed={[{ row: 0, column: 0, typed: "21.5", physical: true }]}
    plan={VALUE_C_INIT_PLAN}
    changesShown
  />
);

export const ACellMidChange = () => (
  <View
    reply={VALUES_CURVE}
    backTo="Controller"
    physical
    typed={[{ row: 0, column: 2, typed: "7.5", physical: true }]}
    plan={CURVE_CELL_PLAN}
    changesShown
  />
);

export const ARefusedCell = () => (
  <View
    reply={VALUES_MAP}
    backTo="Controller"
    physical={false}
    typed={[{ row: 0, column: 0, typed: "200", physical: false }]}
    refusal="200 does not fit into sint8 (-128 .. 127)"
  />
);

// 1,500 typed into CurveA's second cell: one and a half or fifteen hundred, which nothing in the
// text says, so the offer asks which, one press away - and holds Apply back until it is.
export const ACommaThatCouldBeEither = () => (
  <View
    reply={VALUES_CURVE}
    backTo="Controller"
    physical
    typed={[{ row: 0, column: 1, typed: "1,500", physical: true }]}
  />
);

// Three of CurveA's elements typed 13, 14 and 15 ms and held together: each field shows what was
// typed into it, and one sentence, one preview and one Apply cover all three.
export const ThreeCellsTypedAsOneChange = () => (
  <View
    reply={VALUES_CURVE}
    backTo="Controller"
    physical
    typed={[13, 14, 15].map((value, column) => ({
      row: 0,
      column,
      typed: String(value),
      physical: true,
    }))}
    plan={CURVE_CELLS_PLAN}
    changesShown
  />
);

// A table pasted into CurveA's grid with its header row and column, as it is copied off the drawn
// grid - AxisA's readings across the top, `CurveA (ms)` down the side - and its values 12.5 to 7
// ms: the sentence over the preview says the first row and column pasted are taken for a header and
// not written.
export const ATablePastedWithItsHeader = () => (
  <View
    reply={VALUES_CURVE}
    backTo="Controller"
    physical
    plan={CURVE_TABLE_PLAN}
    pasteHeader
    changesShown
  />
);

// ACellMidChange's 7.5 ms applied, its edit written and answered, its analysis not landed yet. The
// server still answers the values from before it, and the grid holds what it wrote (`holdOf`,
// `valuesShown`) - the undo offered after the way back, the findings said to be updating where they
// are listed.
export function AnAppliedValueHeld() {
  const [physical, setPhysical] = useState(true);
  return (
    <ValuesGridView
      reply={holdOf(2, VALUES_CURVE, { cells: [{ row: 0, column: 2, raw: 750 }] }).after}
      updating
      backTo="Controller"
      undoStrip={
        <UndoStripView
          label="Undo element 3 of CurveA"
          open={false}
          onOpen={() => {}}
          refusals={[]}
          preview={null}
          reading={false}
          onAskAgain={null}
          asking={false}
          changesShown={false}
          onChangesShown={() => {}}
          onUndo={() => {}}
          busy={false}
        />
      }
      physical={physical}
      typed={[]}
      plan={null}
      refusal={null}
      pasteHeader={false}
      changesShown={false}
      busy={false}
      onPhysical={setPhysical}
      onTyped={() => {}}
      onChangesShown={() => {}}
      onApply={() => {}}
      onBack={() => {}}
      onPaste={() => {}}
    />
  );
}

// An absent init, and a grid nothing produces. An absent init states no cell, so every cell is
// hollow, rather than a greyed 0, and no picture is drawn under them, rather than a line of those
// zeros.

export const AnAbsentInitHollow = () => <View reply={VALUES_VALUE_D} backTo="SensorHub" physical />;

// CurveA's six columns over an AxisA stating three breakpoints, its file writing two values: the
// grid draws the shape's six, the three past the axis's last unlabelled, and the four the file
// does not write hollow - rather than three cells with the values past them unreachable.
export const AShortInitOverAShortAxis = () => (
  <View
    reply={{
      ...VALUES_CURVE,
      rows: [[1200, 900]],
      axes: VALUES_CURVE.axes.map((axis) => ({
        ...axis,
        breakpoints: axis.breakpoints.slice(0, 3),
      })),
    }}
    backTo="Controller"
    physical
  />
);

// No object in examples/demo answers with `file: null`, so this is BlockA's own reply with its
// producing declaration taken away, and the sentence the server says it with - a story drawing its
// own props, not a server's real answer. `owner` goes with it: the analysis names no owner for a
// name nothing produces, which is the one cause of the two the sentence says.
export const AReadOnlyGrid = () => (
  <View
    reply={{
      ...VALUES_BLOCK,
      file: null,
      owner: null,
      read_only: "nothing produces 'BlockA', so it has no values to set",
    }}
    backTo="UserInterface"
    physical
  />
);

// The fourth and last `stated`, with no picture: a text init draws no grid at all.
export const ATextInit = () => <View reply={VALUES_SOFTWARE_LABEL} backTo="Controller" physical />;

// Nor does a block holding a whole number past 2^53: its numbers reach the page as the doubles
// nearest them, and a grid drawing those would offer them as the ones written.
export const ABlockTheGridCannotShow = () => (
  <View reply={VALUES_BLOCK_PAST_2_53} backTo="UserInterface" physical />
);

// The hint line under a writable grid, waiting for Ctrl-V - drawn straight from `ValuesGridView`
// rather than through `View`, since nothing here is mid-paste yet. CurveA rather than MapA, so its
// singular "Paste 1 row of 6" is a picture of its own rather than one AMapWithBothHeaders' updated
// picture already shows.
export function ATableWaitingForAPaste() {
  const [physical, setPhysical] = useState(true);
  return (
    <ValuesGridView
      reply={VALUES_CURVE}
      backTo="Controller"
      physical={physical}
      typed={[]}
      plan={null}
      refusal={null}
      pasteHeader={false}
      changesShown={false}
      busy={false}
      onPhysical={setPhysical}
      onTyped={() => {}}
      onChangesShown={() => {}}
      onApply={() => {}}
      onBack={() => {}}
      onPaste={() => {}}
    />
  );
}

// CurveA's grid as its page keeps it once the read of the project's next revision fails (`useKept`)
// - the last grid read, under the server's own sentence for a request it failed on, which the page
// draws under the heading (`banner`).
export const AGridKeptUnderAFailedRead = () => (
  <View
    reply={VALUES_CURVE}
    backTo="Controller"
    physical
    banner={
      <Banner tone="error">
        ddd gui failed on this request; the terminal it runs in shows why
      </Banner>
    }
  />
);

// The plot alone rather than the whole grid, since a grid's own picture is already the ones above -
// `View` wraps `ValuesGridView`, these draw `ValuesPlotView` direct.

export const ACurvePlotted = () => <ValuesPlotView reply={VALUES_CURVE} physical />;

export const ACurvePlottedInRawCounts = () => (
  <ValuesPlotView reply={VALUES_CURVE} physical={false} />
);

export const AMapAsAFamilyOfCurves = () => <ValuesPlotView reply={VALUES_MAP} physical />;

// BlockA's own limits, 0 and 255, are its own extremes - the one fixture in this file where both
// draw, ruled just inside the frame rather than clipped to its edge.
export const ABlockPlottedWithBothLimits = () => <ValuesPlotView reply={VALUES_BLOCK} physical />;

export const AFlatLineStatedOnce = () => <ValuesPlotView reply={VALUES_CURVE_B} physical />;

// ValueD's eight cells as though its file stated them zero - its absent init draws no picture -
// and its lower limit is zero too: the flat line and the limit line share one y, which is correct
// rather than a coincidence to hide.
export const AFlatLineAtItsOwnLowerLimit = () => (
  <ValuesPlotView reply={{ ...VALUES_VALUE_D, stated: "array" }} physical />
);
