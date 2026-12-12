import { useState } from "react";
import type { PlanReply, SettleReply, UnitsReply, VariableReply } from "../api/types";
import type { Offered } from "../lib/refusals";
import { unsettled } from "../lib/typing";
import { outsideVocabulary, textOf } from "../lib/units";
import {
  labelOfRaw,
  limitsNote,
  limitsOf,
  limitsRaw,
  settledRaw,
  startingRaw,
} from "../lib/variableKeys";
import {
  AGREEING,
  DESCRIPTION_PLAN,
  DESCRIPTION_REMOVED_PLAN,
  DISAGREEING,
  FIXED_BY_TYPE,
  FREE_UNITS,
  MIXED_KINDS,
  NOTHING,
  ONE_FILE,
  PARAMETER_A,
  PREVIEW_CONVERSION,
  PREVIEW_LIMITS,
  PREVIEW_UNLOADABLE,
  SHAPED,
  TEXT_READER,
  VOCABULARY,
  WIDE_LIMITS,
} from "../stories/fixtures";
import { VariablePanelView } from "./VariablePanelView";

export default { title: "Components / VariablePanelView" };

// The removal offer's own plans, local to this file rather than the shared fixtures module:
// both take SensorHub's declaration of ValueA out of sensor_hub.ddd.json (DISAGREEING and
// FIXED_BY_TYPE both declare it at component.interface[2]), the two scenarios differing only in
// what removalSentence then has left to say.

/** DISAGREEING's own SensorHub declaration removed, leaving Controller and UserInterface - both
 * readers - behind. */
const REMOVAL_WITH_READERS_LEFT: PlanReply = {
  revision: 7,
  changes: [
    {
      file: "C:/work/demo/components/sensor_hub.ddd.json",
      fingerprint: "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2",
      operations: [{ op: "remove", pointer: "component.interface[2]", raw: null }],
      hunks: [
        {
          line: 12,
          before: [
            "        {",
            '          "scope": "output",',
            '          "definition": { "name": "ValueA", "kind": "measurement", "unit": "%" }',
            "        },",
          ],
          after: [],
        },
      ],
    },
  ],
};

/** FIXED_BY_TYPE's own SensorHub declaration removed - the only one it has, so nothing is left
 * declaring it afterwards. */
const REMOVAL_WITH_NOTHING_LEFT: PlanReply = {
  revision: 7,
  changes: [
    {
      file: "C:/work/demo/components/sensor_hub.ddd.json",
      fingerprint: "b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2c3",
      operations: [{ op: "remove", pointer: "component.interface[2]", raw: null }],
      hunks: [
        {
          line: 12,
          before: [
            "        {",
            '          "scope": "output",',
            '          "definition": { "name": "ValueA", "typename": "Speed_t" }',
            "        },",
          ],
          after: [],
        },
      ],
    },
  ],
};

interface Props {
  variable: VariableReply;
  units: UnitsReply;
  preview: SettleReply | null;
  /** The key whose chooser is open, or unopened when left out. */
  selected?: string;
  refusal?: string;
  /** The value the reader chose; the producer's is settled on until they do. */
  chosen?: string | null;
  changesShown?: boolean;
  pickerOpen?: boolean;
  /** Text already typed into the chooser's field and left there, which the reader has not taken:
   * the panel then withholds its plan and its Apply, and says how to go on. */
  typing?: string;
  /** What removing the variable from a component would take, and which component that is; left
   * out for a story that shows no removal offer at all - the way a screen with no component in
   * view never offers one either. */
  removal?: { from: string; offer: Offered<PlanReply>; unread?: readonly string[] };
  /** The description of the declaration in a component, which the field holds until the reader
   * types: what it states, and what writing a typed one would take; left out for a story that
   * shows none - the way the project screen's panel, with no component in view, never does. */
  description?: { from: string; stored: string; typing?: string; offer?: Offered<PlanReply> };
  /** The findings may be about to change: an edit waits for its analysis, or one runs. */
  updating?: boolean;
}

/** The panel over one scenario's fixtures, with its own selection, choice, draft and Show
 * changes state.
 *
 * As in VariablePanel.tsx: `typed` is `undefined` unless the reader is typing, so the field shows
 * the label of the value settled on (the producer's, `startingRaw`, until one is chosen), and the
 * chooser's sections are narrowed only by what is actually typed, never by the value shown. */
function View({
  variable,
  units,
  preview,
  selected: initialSelected,
  refusal,
  chosen: initialChosen,
  changesShown: initialChangesShown = false,
  pickerOpen = false,
  typing,
  removal,
  description,
  updating = false,
}: Props) {
  const [selected, setSelected] = useState<string | undefined>(initialSelected);
  const [chosen, setChosen] = useState<string | null | undefined>(initialChosen);
  const [typed, setTyped] = useState<string | undefined>(typing);
  const [edited, setEdited] = useState<{ min: string; max: string } | undefined>(undefined);
  const [changesShown, setChangesShown] = useState(initialChangesShown);
  const [removalShown, setRemovalShown] = useState(false);
  const [typedDescription, setTypedDescription] = useState<string | undefined>(description?.typing);
  const [descriptionShown, setDescriptionShown] = useState(false);
  // As in VariablePanel.tsx: for `limits` the two fields are the value, so what they say and
  // what would be applied are one thing, and a pair that is no range says so and offers none.
  // Derived here as the screen derives it - a story that seeded the fields instead would draw
  // a panel the screen cannot reach, which is how a row opening on two empty fields, a
  // removal, went unseen through forty screenshots.
  const range =
    edited ??
    (selected === undefined ? { min: "", max: "" } : limitsOf(startingRaw(variable, selected)));
  const broken = selected === "limits" ? limitsNote(range.min, range.max) : null;
  const target =
    selected === undefined || broken !== null
      ? null
      : selected === "limits"
        ? limitsRaw(range.min, range.max)
        : settledRaw(chosen, startingRaw(variable, selected));
  const select = (key: string | undefined) => {
    setSelected(key);
    setChosen(undefined);
    setTyped(undefined);
    setEdited(undefined);
    setChangesShown(false);
  };
  const onRange = (next: { min: string; max: string }) => {
    setEdited(next);
    setTyped(undefined);
  };
  const settledLabel =
    selected === undefined || broken !== null ? "" : labelOfRaw(variable, selected, target);
  return (
    <VariablePanelView
      variable={variable}
      units={units}
      selected={selected}
      onSelect={select}
      onOpenType={() => undefined}
      onOpenConstant={() => undefined}
      typed={typed ?? settledLabel}
      unsettled={unsettled(typed, settledLabel)}
      // Never the target: opening the list on the value settled on must still list everything,
      // not just the entries that happen to contain it (spec 5.3, and part 1's own journey).
      narrow={typed ?? ""}
      onTyped={setTyped}
      onChosen={(raw) => {
        setChosen(raw);
        setTyped(undefined);
        if (selected === "limits") setEdited(limitsOf(raw));
      }}
      onPickerClosed={() => setTyped(undefined)}
      range={range}
      onRange={onRange}
      note={
        broken ??
        (selected === "unit" && outsideVocabulary(units, textOf(target ?? undefined))
          ? "Not one of this project's units"
          : undefined)
      }
      preview={broken === null && !unsettled(typed, settledLabel) ? preview : null}
      refusal={refusal ?? null}
      changesShown={changesShown}
      onChangesShown={setChangesShown}
      onApply={() => undefined}
      busy={false}
      focus={pickerOpen ? 1 : null}
      pickerTrigger={pickerOpen ? "focus" : "input"}
      removal={
        removal === undefined
          ? undefined
          : {
              offer: removal.offer,
              from: removal.from,
              unread: removal.unread ?? [],
              shown: removalShown,
              onShown: setRemovalShown,
              onRemove: () => undefined,
            }
      }
      description={
        description === undefined
          ? undefined
          : {
              from: description.from,
              value: typedDescription ?? description.stored,
              onChange: setTypedDescription,
              offer: description.offer ?? { plan: null, refusal: null, pending: false },
              shown: descriptionShown,
              onShown: setDescriptionShown,
              onApply: () => undefined,
            }
      }
      onClose={() => undefined}
      updating={updating}
    />
  );
}

export const Disagreeing = () => (
  <View variable={DISAGREEING} units={FREE_UNITS} preview={ONE_FILE} selected="unit" />
);

export const NothingSelected = () => (
  <View variable={DISAGREEING} units={FREE_UNITS} preview={null} />
);

export const ChangesShown = () => (
  <View variable={DISAGREEING} units={FREE_UNITS} preview={ONE_FILE} selected="unit" changesShown />
);

export const PickerOpen = () => (
  <View variable={DISAGREEING} units={FREE_UNITS} preview={ONE_FILE} selected="unit" pickerOpen />
);

/** Text typed into the unit field and left there: what the panel planned for the unit settled on
 * is no longer drawn, nor its Apply, and the field says how to take the text. */
export const TextNotYetTaken = () => (
  <View
    variable={DISAGREEING}
    units={FREE_UNITS}
    preview={ONE_FILE}
    selected="unit"
    typing="km/h"
  />
);

export const TypedOutsideVocabulary = () => (
  <View variable={DISAGREEING} units={VOCABULARY} preview={null} selected="unit" chosen='"RPM"' />
);

export const FixedByType = () => (
  <View
    variable={FIXED_BY_TYPE}
    units={FREE_UNITS}
    preview={null}
    selected="unit"
    refusal="the declaration of 'ValueA' in sensor_hub.ddd.json names the type 'Speed_t', which fixes its unit"
  />
);

export const Agreeing = () => (
  <View variable={AGREEING} units={FREE_UNITS} preview={NOTHING} selected="unit" />
);

export const RefusedAsStale = () => (
  <View
    variable={DISAGREEING}
    units={FREE_UNITS}
    preview={null}
    selected="unit"
    refusal="A file changed on disk, so nothing was written. The panel now shows the files as they are."
  />
);

export const ConversionChosen = () => (
  <View
    variable={DISAGREEING}
    units={FREE_UNITS}
    preview={PREVIEW_CONVERSION}
    selected="conversion"
    pickerOpen
  />
);

export const RangeTyped = () => (
  <View variable={SHAPED} units={FREE_UNITS} preview={PREVIEW_LIMITS} selected="limits" />
);

/** A uint64's range up to the most it holds: Max holds the file's own digits, which no double
 * holds, and the grid's sentence says why no range holding them is applied - no preview, and no
 * Apply. */
export const ARangeThePageCannotHold = () => (
  <View variable={WIDE_LIMITS} units={FREE_UNITS} preview={PREVIEW_LIMITS} selected="limits" />
);

/** The producer's datatype chosen for a reader of text: the plan names the file it would write,
 * and says in the server's words that it would not load - above Apply, which stays. */
export const ValueThatLeavesAFileUnableToLoad = () => (
  <View
    variable={TEXT_READER}
    units={FREE_UNITS}
    preview={PREVIEW_UNLOADABLE}
    selected="datatype"
  />
);

/** The same plan, asked for again once applying it was refused: the panel says why, then the plan
 * of the files as they now are, what it says of them and Apply, one press away (`offerShown`). */
export const StaleAfterAValueThatLeavesAFileUnableToLoad = () => (
  <View
    variable={TEXT_READER}
    units={FREE_UNITS}
    preview={PREVIEW_UNLOADABLE}
    selected="datatype"
    refusal="A file changed on disk, so nothing was written. The panel now shows the files as they are."
  />
);

export const NameChosen = () => (
  <View variable={SHAPED} units={FREE_UNITS} preview={null} selected="input" pickerOpen />
);

export const NotOnThisKind = () => (
  <View variable={MIXED_KINDS} units={FREE_UNITS} preview={null} selected="dimensions" />
);

export const WithARemovalAndReadersLeft = () => (
  <View
    variable={DISAGREEING}
    units={FREE_UNITS}
    preview={null}
    removal={{
      from: "SensorHub",
      offer: { plan: REMOVAL_WITH_READERS_LEFT, refusal: null, pending: false },
    }}
  />
);

export const WithARemovalAndNothingLeft = () => (
  <View
    variable={FIXED_BY_TYPE}
    units={FREE_UNITS}
    preview={null}
    removal={{
      from: "SensorHub",
      offer: { plan: REMOVAL_WITH_NOTHING_LEFT, refusal: null, pending: false },
    }}
  />
);

/** Controller saved half-written (16:I10): SensorHub's removal says no other file that loaded
 * declares ValueA, naming the file that did not, and the server's refusal stands in Remove's place
 * - nothing tells it whether that file still names the variable. */
export const WithARemovalWhileAFileDidNotLoad = () => (
  <View
    variable={FIXED_BY_TYPE}
    units={FREE_UNITS}
    preview={null}
    removal={{
      from: "SensorHub",
      unread: ["controller.ddd.json"],
      offer: {
        plan: null,
        refusal:
          "controller.ddd.json did not load, so taking out 'ValueA' could not tell whether " +
          "anything still names it",
        pending: false,
      },
    }}
  />
);

/** An edit waits for its analysis: the panel says its findings are updating where it lists them,
 * and lists them below as they were. */
export const FindingsUpdating = () => (
  <View variable={DISAGREEING} units={FREE_UNITS} preview={null} updating />
);

// A declaration's description is its own, written in the component the panel is open from
// (16:I4): the field holds what the file states, and the line at the foot says what is edited
// elsewhere.
export const DescriptionOfTheDeclaration = () => (
  <View
    variable={PARAMETER_A}
    units={FREE_UNITS}
    preview={null}
    description={{ from: "Controller", stored: "Single calibratable constant" }}
  />
);

export const DescriptionMidChange = () => (
  <View
    variable={PARAMETER_A}
    units={FREE_UNITS}
    preview={null}
    description={{
      from: "Controller",
      stored: "Single calibratable constant",
      typing: "Engine speed gain",
      offer: { plan: DESCRIPTION_PLAN, refusal: null, pending: false },
    }}
  />
);

export const DescriptionCleared = () => (
  <View
    variable={PARAMETER_A}
    units={FREE_UNITS}
    preview={null}
    description={{
      from: "Controller",
      stored: "Single calibratable constant",
      typing: "",
      offer: { plan: DESCRIPTION_REMOVED_PLAN, refusal: null, pending: false },
    }}
  />
);

export const DescriptionRefusedAsStale = () => (
  <View
    variable={PARAMETER_A}
    units={FREE_UNITS}
    preview={null}
    description={{
      from: "Controller",
      stored: "Single calibratable constant",
      typing: "Engine speed gain",
      offer: {
        plan: null,
        refusal:
          "A file changed on disk, so nothing was written. The panel now shows the files as they are.",
        pending: false,
      },
    }}
  />
);
