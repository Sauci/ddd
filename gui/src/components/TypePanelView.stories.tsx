import { useState } from "react";
import type { PlanReply, TypeReply } from "../api/types";
import { unsettled } from "../lib/typing";
import { textOf, unitLabel } from "../lib/units";
import { limitsNote, limitsOf, settledRaw } from "../lib/variableKeys";
import {
  EXTERNAL_TYPE,
  MASK_TYPE,
  PROJECT_UNITS,
  SCALAR_TYPE,
  SET_UNIT,
  STRUCT_TYPE,
  UNIT_TAKEN_OFF,
} from "../stories/fixtures";
import { TypePanelView } from "./TypePanelView";

export default { title: "Components / TypePanelView" };

interface Props {
  reply: TypeReply;
  /** The key whose chooser is open, or unopened when left out. */
  on?: string;
  /** What that chooser was settled on before the story opens: `null` for a pick of nothing ("no
   * unit"), and no pick at all when left out. */
  chosen?: string | null;
  preview?: PlanReply | null;
  shown?: boolean;
  refusal?: string;
  /** What the Rename field starts on: the type's own name, unless a scenario means to show it
   * already typed - a refusal only ever appears with the offending name still in the field. */
  renameTo?: string | null;
  /** When the chooser's list opens (`TypePanelView`'s own prop): as the panel opens it, unless a
   * scenario means to show what the list would cover. */
  pickerTrigger?: "input" | "focus" | undefined;
  /** The panel while the findings are being brought up to date. */
  updating?: boolean;
}

/** The panel over one scenario's fixtures, with its own selection, typing, description and rename
 * state - as TypePanel.tsx keeps them.
 *
 * As in VariablePanel.tsx: `typed` stays `undefined` until the reader edits the field, so it
 * shows the label of the type's own value until one is chosen. */
function PanelStory({
  reply,
  on,
  chosen: chosenSeed,
  preview = null,
  shown = false,
  refusal,
  renameTo: renameSeed = null,
  pickerTrigger = "focus",
  updating = false,
}: Props) {
  const [selected, setSelected] = useState<string | undefined>(on);
  const [typed, setTyped] = useState<string | undefined>(undefined);
  const [chosen, setChosen] = useState<string | null | undefined>(chosenSeed);
  const [edited, setEdited] = useState<{ min: string; max: string } | undefined>(undefined);
  const [description, setDescription] = useState(reply.description);
  const [renameTo, setRenameTo] = useState<string | null>(renameSeed);
  const [changesShown, setChangesShown] = useState(shown);
  const select = (key: string | undefined) => {
    setSelected(key);
    setTyped(undefined);
    setChosen(undefined);
    setEdited(undefined);
    setChangesShown(false);
  };
  // As in TypePanel.tsx: the two fields read the type's own range until they are edited, and
  // what they say is judged, the sentence under the chooser saying why it is no range to send.
  const range =
    edited ??
    (selected === undefined
      ? { min: "", max: "" }
      : limitsOf(reply.keys.find((entry) => entry.key === selected)?.values[0]?.raw ?? null));
  const note = selected === "limits" ? (limitsNote(range.min, range.max) ?? undefined) : undefined;
  return (
    <TypePanelView
      type={reply}
      updating={updating}
      units={PROJECT_UNITS}
      selected={selected}
      onSelect={select}
      typed={typed ?? startingLabel(reply, selected, chosen)}
      unsettled={unsettled(typed, startingLabel(reply, selected, chosen))}
      narrow={typed ?? ""}
      onTyped={setTyped}
      onChosen={(raw) => {
        setChosen(raw);
        setTyped(undefined);
      }}
      onPickerClosed={() => setTyped(undefined)}
      range={range}
      onRange={setEdited}
      note={note}
      description={description}
      onDescription={setDescription}
      renameTo={renameTo}
      onRenameTo={setRenameTo}
      preview={preview}
      changesShown={changesShown}
      onChangesShown={setChangesShown}
      onApply={() => undefined}
      onOpen={() => undefined}
      refusal={refusal ?? null}
      busy={false}
      onClose={() => undefined}
      pickerTrigger={pickerTrigger}
    />
  );
}

/** What the chooser's field reads while nothing is being typed: the value settled on, labelled the
 * way its editor shows one - only "unit" is ever opened here, but every editor at least falls back
 * to the raw text moved to json. */
function startingLabel(
  reply: TypeReply,
  key: string | undefined,
  chosen: string | null | undefined,
): string {
  if (key === undefined) return "";
  const offer = reply.keys.find((entry) => entry.key === key);
  const raw = settledRaw(chosen, offer?.values[0]?.raw ?? null);
  const value = textOf(raw ?? undefined);
  return offer?.editor === "unit" ? unitLabel(value) : (value ?? "");
}

/** Temperature_t: its four keys and their values, and Description - closed, nothing selected. */
export const AScalar = () => <PanelStory reply={SCALAR_TYPE} />;

/** The unit row selected: the picker open on degC, in play as the type's own value. */
export const AKeyChosen = () => <PanelStory reply={SCALAR_TYPE} on="unit" preview={SET_UNIT} />;

/** The same, with Show changes open: the one hunk that moves degC to K. */
export const ChangesShown = () => (
  <PanelStory reply={SCALAR_TYPE} on="unit" preview={SET_UNIT} shown />
);

/** The unit row's pick of "no unit", with Show changes open: the field reads "no unit", not degC,
 * and the one hunk takes the `unit` line out (`settledRaw`, `gui/src/lib/variableKeys.ts`). */
export const NoUnitChosen = () => (
  <PanelStory reply={SCALAR_TYPE} on="unit" chosen={null} preview={UNIT_TAKEN_OFF} shown />
);

/** A uint64 type's range up to the most it holds: Max holds the file's own digits, all twenty of
 * them, and the grid's sentence says why no range holding them is planned - the list left closed,
 * which open covers both. */
export const ALimitThePageCannotHold = () => (
  <PanelStory reply={MASK_TYPE} on="limits" pickerTrigger="input" />
);

/** Sensor_t: no "What it fixes" table, its four members, one with dimensions, its two uses. */
export const AStructure = () => <PanelStory reply={STRUCT_TYPE} />;

/** DriverStatus_t: an external's own header line, and its one use inside Sensor_t. */
export const AnExternal = () => <PanelStory reply={EXTERNAL_TYPE} />;

/** Renaming Temperature_t to a name already declared: `rename_problem`'s own sentence, where
 * the consequence line would otherwise stand - no Show changes, no Apply under it. */
export const RenameRefused = () => (
  <PanelStory
    reply={SCALAR_TYPE}
    renameTo="Sample_t"
    refusal="'Sample_t' is the name of the type 'Sample_t', which shares c's namespace with the variables"
  />
);

/** An edit waits for its analysis: the panel says its findings are updating where it lists them,
 * and lists them below as they were. */
export const FindingsUpdating = () => <PanelStory reply={STRUCT_TYPE} updating />;
