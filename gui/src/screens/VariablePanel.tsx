import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import {
  ApiError,
  getComponent,
  getDeclarationPlan,
  getDescriptionPlan,
  getSettle,
  getUnits,
  getVariable,
  postEdit,
} from "../api/client";
import { useUpdating } from "../app/updating";
import { useDebounced } from "../app/useDebounced";
import type { Offer } from "../components/UnitPanelView";
import { VariablePanelView } from "../components/VariablePanelView";
import {
  type Applied,
  appliedHeld,
  describeRequest,
  descriptionField,
  descriptionIn,
  descriptionShown,
} from "../lib/description";
import { planEdit } from "../lib/projectUnits";
import {
  heldOf,
  offerShown,
  panelReads,
  panelShows,
  pickedOnRefusal,
  type Refused,
  refusalSentence,
} from "../lib/refusals";
import { planShown, unsettled } from "../lib/typing";
import { removeLabel, settleLabel } from "../lib/undo";
import { editOf, outsideVocabulary, planning, textOf } from "../lib/units";
import {
  type Choice,
  type Held,
  heldFor,
  holdOn,
  keyRows,
  labelOfRaw,
  limitsOf,
  limitsRaw,
  settledLabel,
  settledRaw,
  settleNote,
  staleHold,
  startingRaw,
  variableDatatype,
} from "../lib/variableKeys";
import { Banner } from "../ui/Banner";
import { Panel } from "../ui/Panel";
import { UpdatingNote } from "../ui/UpdatingNote";

/** What a settle's preview is asked for: the key, and the json text to settle it on - a unit's
 * spelling, for one (`variableKeys.ts`'s own `startingRaw`) - `null` for "go from every
 * declaration", a value in its own right rather than "nothing to ask" (spec 5.1). */
interface SettleRequest {
  selected: string;
  target: string | null;
}

interface Props {
  name: string;
  /** The component page this panel is open from, absolute and posix-separated - `undefined` on
   * the project screen's own panel, where no one component is in view and so no removal is
   * offered. */
  file: string | undefined;
  revision: number | undefined;
  /** The files of the open project that did not load, as the banner under the masthead names
   * them (`unloadedNames`, lib/unloaded.ts): what the removal's sentence says it was not told of. */
  unread: readonly string[];
  stopped: boolean;
  /** A new value on every request to focus the picker; `null` asks for no focus. */
  focusPicker: number | null;
  onClose: () => void;
  /** No file of the open project declares the variable: the page closes the panel, saying why. */
  onUndeclared: () => void;
  /** Following a fixed key to the type that fixes it, without a reload - the project's Types
   * tab, since the type is the project's rather than this variable's own. */
  onOpenType: (name: string) => void;
  /** Following a `dimensions` entry that names a constant to the Shared files tab, without a
   * reload (spec 5.3). */
  onOpenConstant: (name: string) => void;
}

const STALE =
  "A file changed on disk, so nothing was written. The panel now shows the files as they are.";

/** One variable's panel: its keys, what each declaration says of them, and a key to settle. */
export function VariablePanel({
  name,
  file,
  revision,
  unread,
  stopped,
  focusPicker,
  onClose,
  onUndeclared,
  onOpenType,
  onOpenConstant,
}: Props) {
  const queries = useQueryClient();
  const updating = useUpdating();
  const variable = useQuery({
    queryKey: ["variable", name, revision],
    queryFn: () => getVariable(name),
    placeholderData: (previous) => previous,
  });
  const units = useQuery({
    queryKey: ["units", revision],
    queryFn: () => getUnits(),
    placeholderData: (previous) => previous,
  });
  // What the panel shows of that answer (`panelShows`): refused because a file an edit wrote has
  // not been analysed yet, it says the findings are updating rather than the refusal, over the
  // variable as it showed it, and never another variable's answer under this name. Its read of
  // the units failed with nothing to draw from, it says why (`panelReads`).
  const answer = panelReads(
    panelShows(variable, (shown) => shown.name, name, updating),
    units,
  );
  const reply = answer.shown === "reply" ? answer.reply : undefined;
  // Spec 5.5: a variable renamed or removed on disk - or named by an address no file declares,
  // such as an old bookmark - is not declared any longer, and its panel closes. It says why on
  // the page it was beside rather than in a panel of its own, which is about to go. While a file
  // does not load the server cannot say that, and answers `unreadable` instead: the panel then
  // stays, naming the file, and shows the variable again once the file loads.
  const undeclared = variable.error instanceof ApiError && variable.error.code === "not-found";
  useEffect(() => {
    if (undeclared) onUndeclared();
  }, [undeclared, onUndeclared]);
  // What removing this declaration from `file` would take - asked for only on a component's
  // page, which is what `file` being stated says; the project screen's own panel offers no
  // removal, and asks for no plan.
  const removal = useQuery({
    queryKey: ["declaration-plan", "remove", file, name, revision],
    queryFn:
      file === undefined ? skipToken : () => getDeclarationPlan({ action: "remove", file, name }),
  });
  // This component's own table, as its page reads it - the same query, so the same answer - for
  // the description the declaration states: `GET /api/variable` carries only the keys the
  // declarations share, and a description is no such key, two components describing one variable
  // in their own words. Asked for only on a component's page, as the removal is.
  const content = useQuery({
    queryKey: ["component", file, revision],
    queryFn: file === undefined ? skipToken : () => getComponent(file),
    placeholderData: (previous, previousQuery) =>
      previousQuery?.queryKey[1] === file ? previous : undefined,
  });
  // Which component the removal would take the declaration from - this file's own name among
  // the variable's declarations - for the offer's sentence and the label its undo would carry.
  // `undefined` before the variable has loaded, or on the project screen, where `file` matches
  // none of them because there is none to match.
  const from = reply?.declarations.find((entry) => entry.path === file)?.component;
  // The reader's own choice of key, kept as a tri-state: `undefined` until they choose, `null`
  // once they let a row go, a string for the key they picked.
  const [picked, setPicked] = useState<string | null | undefined>(undefined);
  // What the reader has chosen, typed, put in the two fields of a range, or opened the diff of,
  // for the key on screen, with that key (`lib/variableKeys.ts`, `Held`). Every one of them
  // starts as `undefined`: the chooser then settles on the producer's value, the direction the
  // tool's own rule reads in, and says what that would change. What the range fields read is
  // derived below rather than seeded by a handler, so that a `limits` row reached by any path - by
  // hand, or opened for the reader because it is the first row that disagrees - starts on the
  // value the chooser starts on; two empty fields are a removal, which a reader asks for, never
  // where a row opens. The held choice is let go the moment the key on screen is not its own, so
  // a row the panel opens by itself - the next that disagrees, or this one again after an undo or
  // an outside edit - starts afresh, as every row opened does.
  const [held, setHeld] = useState<Held | undefined>(undefined);
  // A settlement refused - a file changed on disk (`STALE`), a type fixing this key, a kind that
  // cannot carry one, the engine's own rule - and the key it was refused for: held until the
  // reader chooses again, exactly as every other choice made here, and never let go by a revision
  // landing (`Refused`, lib/refusals.ts). Kept with the key's own name, the way `UnitPanel` keeps
  // its refusal with the action it belongs to: the row the panel opens by itself, the first that
  // disagrees, can change as a revision lands, and another row is not given this one's sentence,
  // nor has its own Apply taken away by it.
  const [refused, setRefused] = useState<Refused<string | undefined> | null>(null);
  // The removal's own "Show changes" and refusal - the two the key chooser keeps for settling,
  // kept apart because the two write paths must not answer for each other. Its refusal, whatever
  // its code, is held the way the offer always held one that was not stale: the offer withdraws
  // Remove while it stands (P19b-24), so it goes when the reader settles a key, or closes the
  // panel, the one choice left there - never with a revision.
  const [removalShown, setRemovalShown] = useState(false);
  const [removalRefused, setRemovalRefused] = useState<string | null>(null);
  // The description's own, the same three: what was typed - `undefined` until then, so the field
  // shows the declaration's own - the diff of what writing it takes, and why it was refused. Kept
  // apart from the key chooser's and the removal's for the same reason theirs are kept apart.
  const [typedDescription, setTypedDescription] = useState<string | undefined>(undefined);
  // What the last Apply wrote, held by `descriptionShown` until the file read since states
  // something else.
  const [appliedDescription, setAppliedDescription] = useState<Applied | undefined>(undefined);
  const [descriptionShownDiff, setDescriptionShownDiff] = useState(false);
  const [descriptionRefused, setDescriptionRefused] = useState<string | null>(null);
  // What this declaration states of its description (`descriptionIn`): `null` where the file is not
  // read yet or does not declare the variable, and then the field is not drawn. The request - the
  // text typed, where it is not the declaration's own - is debounced as every field typed into is.
  const field = descriptionField(
    file,
    name,
    from,
    content.data === undefined ? null : descriptionIn(content.data.declarations, name),
  );
  // The hold ends for good once the file read states something else (`appliedHeld`).
  const heldApplied = field === null ? undefined : appliedHeld(appliedDescription, field.stored);
  if (heldApplied !== appliedDescription) setAppliedDescription(heldApplied);
  const describeRequested =
    field === null ? null : describeRequest(field.where, typedDescription, field.stored);
  const describeAsked = useDebounced(describeRequested);
  const describing = useQuery({
    queryKey: ["description-plan", describeAsked, revision],
    queryFn: describeAsked === null ? skipToken : () => getDescriptionPlan(describeAsked),
  });
  const shownDescription = planShown(describeAsked, describeRequested, describing);
  // What the table actually offers to settle (`kind` aside): what a key remembered from a
  // previous variable, or forced by `focusPicker`, has to be checked against before it is shown.
  const rows = reply === undefined ? [] : keyRows(reply, null).filter((row) => row.settleable);
  // The key actually shown: the reader's own choice, once made and still one the table lists;
  // else the first row that disagrees - spec 5.1's own order, and what a red arrow on the canvas
  // is about, since it opens this panel because something disagrees and a reader could settle it
  // from there in one press; else none.
  const selected =
    picked === null
      ? undefined
      : picked !== undefined
        ? rows.find((row) => row.key === picked)?.key
        : rows.find((row) => row.disagrees)?.key;
  // `limits` is the one key with fields of its own, and they are what the panel would write:
  // the target is read back from them rather than kept beside them, so that what the two
  // fields say and what Apply writes cannot drift apart. Two empty fields are "state nothing",
  // which the list offers too; anything else that is not a range is not a value at all, and
  // the chooser says so instead of previewing something the reader did not ask for.
  if (staleHold(held, selected)) setHeld(undefined);
  const { chosen, typed, range: edited, changesShown } = heldFor(held, selected);
  const hold = (patch: Partial<Choice>) => setHeld((before) => holdOn(before, selected, patch));
  const typedLimits = edited?.typed ?? false;
  const range =
    edited ??
    (selected === undefined || reply === undefined
      ? { min: "", max: "" }
      : limitsOf(startingRaw(reply, selected)));
  // The range is read by the datatype its declarations state (`variableDatatype`): a float's bound
  // as the double it is, any other's refused where the page would send another number.
  const datatype = reply === undefined ? "" : variableDatatype(reply);
  // What the chooser would settle on, read before anything is asked for it (`settleNote`): a
  // range the two fields do not make, or a unit with spaces around it (15:M10).
  const chosenRaw =
    selected === undefined || reply === undefined
      ? null
      : settledRaw(chosen, startingRaw(reply, selected));
  const broken =
    selected === undefined || reply === undefined
      ? null
      : settleNote(selected, range, datatype, chosenRaw);
  const target =
    selected === undefined || reply === undefined || broken !== null
      ? null
      : selected === "limits"
        ? limitsRaw(range.min, range.max, datatype)
        : chosenRaw;
  // `target` is typed into directly while `selected` is `limits` (the two range fields commit on
  // every keystroke, like every other plain field on this screen) and otherwise set discretely by
  // a chooser's pick or Enter. `typedLimits` says which this one is (fix round 2: `selected` and
  // `chosen`/`edited` alone cannot - a pick, including the first moment a `limits` row opens and
  // reads its starting range, takes effect at once; only typing into Min or Max waits). `null`
  // while there is nothing to ask for yet (`settleRequest`'s own doc); once there is, `target` on
  // its own can still legitimately be `null` - "go from every declaration" - so the gate is
  // `settleRequest` itself, never `target`.
  const settleRequest: SettleRequest | null =
    reply === undefined || selected === undefined || broken !== null ? null : { selected, target };
  const askedSettle = useDebounced(settleRequest, typedLimits);
  // What the field reads while nothing is being typed (`settledLabel`), and whether what is typed
  // is not that: text typed and left is no choice yet (decision 15.3), so while it stands nothing
  // is previewed - the table above says nothing of the earlier value either - and Apply is withheld.
  const fieldLabel =
    reply === undefined
      ? ""
      : settledLabel(selected, broken, target, chosenRaw, (key, raw) =>
          labelOfRaw(reply, key, raw),
        );
  const unsettledText = unsettled(typed, fieldLabel);
  const preview = useQuery({
    queryKey: ["settle", name, askedSettle, revision],
    queryFn:
      askedSettle === null
        ? skipToken
        : () => getSettle(name, askedSettle.selected, askedSettle.target),
  });
  // The settle plan to draw, why its own fetch was refused if it was, and whether it may still
  // change - `planShown`'s own, `lib/typing.ts` (review fix round 1): this screen has no
  // separate `pending` flag of its own (unlike `UnitPanel`'s `Offer`), so `preview`/`refusal`
  // below read `shownSettle` directly.
  const shownSettle = planShown(askedSettle, settleRequest, preview);
  // What the settle offers beside a refusal, the one rule every panel follows (`offerShown`): a
  // refusal of its Apply, held for the key it was refused for, said over the plan asked again,
  // and nothing to apply beside its plan's own refusal. While the fields make no value, nothing
  // was asked, and the note is the whole of what the panel has to say of the plan.
  const settleOffer = offerShown(heldOf(refused, selected), {
    plan: shownSettle.plan,
    refusal: broken !== null ? null : shownSettle.refusal,
    pending: shownSettle.pending,
  });
  // Selecting a row starts that key afresh - what was chosen for the last one means nothing for
  // this one. Letting a row go is a choice too, not a blank: it must show the table alone even
  // while a row still disagrees, not hand the reader straight back to it.
  const select = (key: string | undefined) => {
    setPicked(key ?? null);
    setHeld(undefined);
    setRefused(null);
  };
  // The unit cell of the component table hands the reader over to the unit's chooser, which is
  // what `focusPicker` has always asked for; it now says which row to open as well.
  // biome-ignore lint/correctness/useExhaustiveDependencies: select is rebuilt every render and reads only state setters and the latest data.
  useEffect(() => {
    if (focusPicker !== null) select("unit");
  }, [focusPicker]);
  // A range typed into the two fields is read straight back out of them by `target` above,
  // so there is nothing to remember here: a half-typed one leaves no whole one behind to be
  // applied in its place.
  const onRange = (next: { min: string; max: string }) => {
    hold({ range: { ...next, typed: true }, typed: undefined });
    setRefused(null);
  };
  // Pressed for the key on screen, which the refusal, if any, is of (`pickedOnRefusal`).
  const apply = useMutation({
    mutationFn: (key: string) => {
      const edit = preview.data === undefined ? null : editOf(preview.data, settleLabel(name, key));
      if (edit === null) throw new Error("there is nothing to change");
      return postEdit(edit);
    },
    // The two write paths must not answer for each other (part 6's task 9 lesson): settling a
    // key is about to change the very file a removal offer beside it reads, so starting one
    // leaves neither the other's refusal nor its open diff on screen.
    onMutate: () => {
      setRemovalRefused(null);
      setRemovalShown(false);
      setDescriptionRefused(null);
      setDescriptionShownDiff(false);
    },
    // The value chosen stays chosen: the panel then says there is nothing left to change. Let
    // go, it fell back on the producer's value in the declarations still on screen, which are
    // the ones the edit has just changed, and previewed undoing it. A success is a definite
    // answer, so it clears any refusal an earlier attempt left.
    onSuccess: () => {
      hold({ typed: undefined, changesShown: false });
      setRefused(null);
    },
    // Held of the key pressed for, whose row stays open where the panel had opened it by itself
    // (`pickedOnRefusal`): the analysis a stale refusal asks for can make that row agree, and the
    // panel would move on to another, the sentence going out of view with the row.
    onError: (error, key) => {
      setRefused({ about: key, text: refusalSentence(error, STALE) });
      setPicked((current) => pickedOnRefusal(current, key));
    },
    // An Apply changes this variable's declarations, the units the project uses and the preview
    // it was made from, whose fingerprints the edit spent: those are asked for again, and Apply
    // stays unavailable until they answer. It changes the same file the removal offer beside it
    // reads and the component's own table lists, so a success of either write path asks for all
    // four again - only the canvas is left keyed by revision alone, moving on with the edit made.
    onSettled: () =>
      Promise.all([
        queries.invalidateQueries({ queryKey: ["variable"] }),
        queries.invalidateQueries({ queryKey: ["units"] }),
        queries.invalidateQueries({ queryKey: ["settle", name] }),
        queries.invalidateQueries({ queryKey: ["component"] }),
        queries.invalidateQueries({ queryKey: ["declarable"] }),
        queries.invalidateQueries({ queryKey: ["declaration-plan"] }),
        queries.invalidateQueries({ queryKey: ["description-plan"] }),
      ]),
  });
  const describe = useMutation({
    mutationFn: (_applied: Applied) => {
      const edit =
        shownDescription.plan === null
          ? null
          : planEdit(shownDescription.plan, settleLabel(name, "description"));
      if (edit === null) throw new Error("there is nothing to change");
      return postEdit(edit);
    },
    // The write paths must not answer for each other, as above: writing a description changes the
    // file the other two read, and moves the line the key chooser's open diff was planned against.
    onMutate: () => {
      setRemovalRefused(null);
      setRemovalShown(false);
      setRefused(null);
      hold({ changesShown: false });
    },
    // What was typed is let go, as the panel's other typed keys let theirs, and what it wrote is
    // held until the file read since states something else (`descriptionShown`): the field never
    // shows the old description, and an undo then shows the earlier one, with no offer drawn.
    onSuccess: (_reply, written) => {
      setAppliedDescription(written);
      setTypedDescription(undefined);
      setDescriptionRefused(null);
      setDescriptionShownDiff(false);
    },
    onError: (error) => setDescriptionRefused(refusalSentence(error, STALE)),
    onSettled: () =>
      Promise.all([
        queries.invalidateQueries({ queryKey: ["variable"] }),
        queries.invalidateQueries({ queryKey: ["settle", name] }),
        queries.invalidateQueries({ queryKey: ["component"] }),
        queries.invalidateQueries({ queryKey: ["description-plan"] }),
        queries.invalidateQueries({ queryKey: ["declaration-plan"] }),
      ]),
  });
  const remove = useMutation({
    mutationFn: () => {
      const edit =
        removal.data === undefined || file === undefined || from === undefined
          ? null
          : planEdit(removal.data, removeLabel(name, from));
      if (edit === null) throw new Error("there is nothing to change");
      return postEdit(edit);
    },
    // Removing takes the whole declaration, so whatever the key chooser was showing is moot:
    // `select` is the very function letting a row go already calls, and closes the chooser the
    // same way, taking its refusal with it - the other half of the same part 6 lesson above.
    onMutate: () => {
      select(undefined);
      setDescriptionRefused(null);
      setDescriptionShownDiff(false);
    },
    // A success is a definite answer, so it clears any refusal of this offer an earlier attempt
    // left, mirroring `apply`'s onSuccess.
    onSuccess: () => {
      setRemovalRefused(null);
      setRemovalShown(false);
    },
    onError: (error) => setRemovalRefused(refusalSentence(error, STALE)),
    // Removing changes the same four queries a settle does, the variable's declarations chief
    // among them: with none of this file's left, `GET /api/variable` answers no declarations,
    // `undeclared` above turns true, and the effect near the top closes the panel through
    // `onUndeclared` - the path the component page already names above its table, so there is
    // nothing more to write here for that.
    onSettled: () =>
      Promise.all([
        queries.invalidateQueries({ queryKey: ["variable"] }),
        queries.invalidateQueries({ queryKey: ["component"] }),
        queries.invalidateQueries({ queryKey: ["declarable"] }),
        queries.invalidateQueries({ queryKey: ["declaration-plan"] }),
        queries.invalidateQueries({ queryKey: ["settle", name] }),
        queries.invalidateQueries({ queryKey: ["description-plan"] }),
      ]),
  });
  // What the removal offers, drawn the same way `UnitPanel`'s own actions are: the plan asked
  // for, and why it - or applying it - was refused. Never pending: the plan is asked anew for
  // each revision with nothing kept in its place (the query has no `placeholderData`), so a plan
  // drawn - and Remove is drawn only beside one - is always this revision's own. While a
  // revision's plan is asked for the first time there is none, and nothing to offer. Asked again
  // after the panel's own Apply or Remove, the old one stays drawn while the panel is busy -
  // until every query that edit asks again has answered - and the answer replaces it: refused,
  // where the edit wrote this file, until that edit's analysis has landed.
  const removalOffer: Offer = {
    plan: removal.data ?? null,
    refusal: removalRefused ?? removal.error?.message ?? null,
    pending: false,
  };

  if (undeclared) return null;
  if (answer.shown === "refusal") {
    return (
      <Panel title={name} onClose={onClose}>
        <Banner tone="error">{answer.refusal}</Banner>
      </Panel>
    );
  }
  if (answer.shown === "updating") {
    return (
      <Panel title={name} onClose={onClose}>
        <UpdatingNote updating />
      </Panel>
    );
  }
  if (reply === undefined || units.data === undefined) {
    return (
      <Panel title={name} onClose={onClose}>
        <p className="quiet">Reading {name}…</p>
      </Panel>
    );
  }
  return (
    <VariablePanelView
      variable={reply}
      units={units.data}
      updating={updating}
      selected={selected}
      onSelect={select}
      onOpenType={onOpenType}
      onOpenConstant={onOpenConstant}
      // A range the fields do not make is no value, so the field above them reads empty and
      // the note says why, rather than naming a value nothing would be settled on.
      typed={typed ?? fieldLabel}
      unsettled={unsettledText}
      // Never the target: opening the list on the producer's value must still list everything,
      // not just the entries that happen to contain it (spec 5.3, and part 1's own journey).
      narrow={typed ?? ""}
      onTyped={(text) => hold({ typed: text })}
      onChosen={(raw) => {
        hold({ chosen: raw, typed: undefined });
        setRefused(null);
        // A range chosen from the list - one in play, or "state nothing", which empties them -
        // is settled on by writing it into the two fields, since they are what is applied. It is
        // the reader's own choice, so it counts as an edit of the fields - a picked one, not a
        // typed one: `typedLimits` stays `false`, so this takes effect at once, the same as
        // every other pick here.
        if (selected === "limits") {
          hold({ range: { ...limitsOf(raw), typed: false } });
        }
      }}
      onPickerClosed={() => hold({ typed: undefined })}
      range={range}
      onRange={onRange}
      note={
        broken ??
        (selected === "unit" && outsideVocabulary(units.data, textOf(target ?? undefined))
          ? "Not one of this project's units"
          : undefined)
      }
      // Nothing is previewed while the fields say nothing to apply, whatever this key was
      // previewed on before: the query is not asked, and an answer it kept is not shown. Nor is
      // the debounced request's own answer, while it is not yet what `target` now says
      // (`shownSettle.plan`) - that answer is an earlier target's, same as while any plan loads.
      preview={broken === null && !unsettledText ? settleOffer.plan : null}
      // Said while that plan is on its way, as long as nothing is said in its place instead.
      planning={broken === null && !unsettledText && planning(settleOffer)}
      // A settlement refused is about the value that was asked for; while the fields make no
      // value, nothing was asked, and the note is the whole of what the panel has to say - nor
      // once the fields have moved past the target this refusal was about (`shownSettle.refusal`).
      refusal={unsettledText ? null : settleOffer.refusal}
      changesShown={changesShown}
      onChangesShown={(shown) => hold({ changesShown: shown })}
      onApply={() => {
        if (selected !== undefined) apply.mutate(selected);
      }}
      // Left out on the project screen's own panel (`file` is `undefined` there, and so is
      // `from`, since nothing in `variable.declarations` can match a file that names none):
      // Task 7's optional prop then draws no offer at all.
      removal={
        file === undefined || from === undefined
          ? undefined
          : {
              offer: removalOffer,
              from,
              unread,
              shown: removalShown,
              onShown: setRemovalShown,
              onRemove: () => remove.mutate(),
            }
      }
      description={
        field === null
          ? undefined
          : {
              from: field.from,
              value: descriptionShown(typedDescription, field.stored, appliedDescription),
              onChange: (text) => {
                setTypedDescription(text);
                setDescriptionRefused(null);
              },
              offer: offerShown(descriptionRefused, shownDescription),
              shown: descriptionShownDiff,
              onShown: setDescriptionShownDiff,
              onApply: () => {
                if (typedDescription !== undefined) {
                  describe.mutate({ text: typedDescription, before: field.stored });
                }
              },
            }
      }
      busy={stopped || apply.isPending || remove.isPending || describe.isPending}
      focus={focusPicker}
      onClose={onClose}
    />
  );
}
