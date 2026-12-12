import type { PlanReply, SettleReply, UnitsReply, VariableReply } from "../api/types";
import { removalSentence } from "../lib/declarations";
import { describeSentence, EDITED_ELSEWHERE } from "../lib/description";
import { distinctFindings, keyedFindings, namesThisVariable, routeHref } from "../lib/findings";
import {
  consequence,
  PLANNING,
  planning,
  sentenceKeys,
  settleConsequence,
  shownChanges,
  unloadableOf,
} from "../lib/plans";
import type { Offered } from "../lib/refusals";
import { declaredUnits } from "../lib/units";
import { describeVariable, offerOf } from "../lib/variableKeys";
import { Button } from "../ui/Button";
import { Panel } from "../ui/Panel";
import { UpdatingNote } from "../ui/UpdatingNote";
import { Changes } from "./Changes";
import { FindingChip } from "./FindingChip";
import { KeyChooser, type KeyChooserProps } from "./KeyChooser";
import { VariableKeysTable } from "./VariableKeysTable";

export interface VariablePanelViewProps
  extends Omit<KeyChooserProps, "keyName" | "units" | "offer" | "owner" | "inPlay"> {
  variable: VariableReply;
  units: UnitsReply;
  /** The key whose chooser is open, or `undefined` - the panel then shows the table alone. */
  selected: string | undefined;
  onSelect: (key: string | undefined) => void;
  /** Following a fixed key to the type that fixes it, without a reload. */
  onOpenType: (name: string) => void;
  /** Following a `dimensions` entry that names a constant to the Shared files tab, without a
   * reload. */
  onOpenConstant: (name: string) => void;
  preview: SettleReply | null;
  /** Whether the plan of the value chosen is asked for and has not come, with no refusal to say:
   * the panel then says `PLANNING` where its consequence stands (`planning`, lib/plans.ts). */
  planning?: boolean;
  /** Why the chosen value cannot be applied, or why applying it was refused. */
  refusal: string | null;
  changesShown: boolean;
  onChangesShown: (shown: boolean) => void;
  onApply: () => void;
  /** What removing this declaration from this component would take, and how to act on it.
   * Absent on a screen that offers no removal - the graph's panel, where no one component is
   * in view. */
  removal?:
    | {
        offer: Offered<PlanReply>;
        /** Which component the removal would take it from, for the sentence and the label. */
        from: string;
        /** The files of the project that did not load, as the banner under the masthead names
         * them: the sentence says no other file that loaded declares the variable, rather than
         * that no other component does (`removalSentence`, 16:I10). */
        unread: readonly string[];
        shown: boolean;
        onShown: (shown: boolean) => void;
        onRemove: () => void;
      }
    | undefined;
  /** The description of this declaration, the component's own: the field, and what writing it
   * would take. Absent on a screen that offers none - the graph's panel, where no one component
   * is in view, and so no declaration is the one meant. */
  description?:
    | {
        /** The component whose declaration it is, for the sentence. */
        from: string;
        /** What the field shows: what was typed, or the declaration's own. */
        value: string;
        onChange: (text: string) => void;
        offer: Offered<PlanReply>;
        shown: boolean;
        onShown: (shown: boolean) => void;
        onApply: () => void;
      }
    | undefined;
  onClose: () => void;
  /** Whether the findings may be about to change (spec 6): the panel says so where it lists them,
   * also while it lists none - an edit may be about to bring the first. */
  updating?: boolean;
}

/** One variable's panel, drawn from what the api answered: a picture of its props. */
export function VariablePanelView(props: VariablePanelViewProps) {
  const { variable, units, preview, refusal, selected, removal, description } = props;
  const changes = preview?.changes ?? [];
  const offer = selected === undefined ? undefined : offerOf(variable, selected);
  return (
    <Panel title={variable.name} meta={describeVariable(variable)} onClose={props.onClose}>
      <VariableKeysTable
        variable={variable}
        preview={preview}
        selected={selected}
        onSelect={props.onSelect}
        onOpenType={props.onOpenType}
        onOpenConstant={props.onOpenConstant}
      />
      <UpdatingNote updating={props.updating === true} />
      {variable.findings.length > 0 && (
        <ul className="panel-findings">
          {keyedFindings(distinctFindings(variable.findings)).map(([finding, key]) => {
            const href = namesThisVariable(finding, variable.name) ? null : routeHref(finding);
            return (
              <li key={key}>
                <FindingChip severity={finding.severity} check={finding.check} />{" "}
                {href === null ? (
                  <span className="quiet">{finding.message}</span>
                ) : (
                  <a className="button link" href={href}>
                    {finding.message}
                  </a>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {selected === undefined ? (
        <p className="quiet">Select a key to settle it on every declaration.</p>
      ) : (
        offer !== undefined && (
          <KeyChooser
            offer={offer}
            owner={variable.name}
            inPlay={declaredUnits(variable.declarations)}
            keyName={selected}
            units={units}
            typed={props.typed}
            narrow={props.narrow}
            onTyped={props.onTyped}
            onChosen={props.onChosen}
            onPickerClosed={props.onPickerClosed}
            unsettled={props.unsettled}
            range={props.range}
            onRange={props.onRange}
            note={props.note}
            busy={props.busy}
            focus={props.focus}
            pickerTrigger={props.pickerTrigger}
          />
        )
      )}
      {/* No `panel-offer` class here (unlike the removal section below): `.consequence` and
          `.panel-refusal` already carry the rhythm's own margin-top (ui.css), and adding a
          second one on top would move every `VariablePanelView` screenshot reference. This
          section exists so a reader - and a locator - can tell this block's "Show changes" from
          the removal offer's own, below. */}
      <section aria-label="Settle the key">
        {refusal !== null && (
          <p className="panel-refusal" role="status">
            {refusal}
          </p>
        )}
        {/* Under a refusal too, the plan the panel is given, and its Apply: what it offers beside
            one is the screen's rule (`offerShown`), which hands no plan its own ask refused. */}
        {selected !== undefined &&
          (preview !== null ? (
            <p className="consequence">{settleConsequence(changes)}</p>
          ) : (
            refusal === null && props.planning === true && <p className="consequence">{PLANNING}</p>
          ))}
        {/* What the server says of the files this plan would leave unable to load, in its words:
            drawn with the plan, above Apply, which stays - the value is the reader's to write. */}
        {sentenceKeys(unloadableOf(preview)).map(({ key, text }) => (
          <p key={key} className="panel-unloadable" role="status">
            {text}
          </p>
        ))}
        {changes.length > 0 && (
          <>
            {props.changesShown && <Changes changes={shownChanges(changes)} />}
            <div className="panel-actions">
              <Button variant="link" onPress={() => props.onChangesShown(!props.changesShown)}>
                {props.changesShown ? "Hide changes" : "Show changes"}
              </Button>
              <Button variant="primary" isDisabled={props.busy} onPress={props.onApply}>
                Apply to {changes.length} file{changes.length === 1 ? "" : "s"}
              </Button>
            </div>
          </>
        )}
      </section>
      {description !== undefined && (
        <section className="panel-offer" aria-label="Describe the declaration">
          <label className="panel-field">
            <span>Description in {description.from}</span>
            <input
              type="text"
              value={description.value}
              disabled={props.busy}
              onChange={(event) => description.onChange(event.target.value)}
            />
          </label>
          {description.offer.refusal !== null && (
            <p className="panel-refusal" role="status">
              {description.offer.refusal}
            </p>
          )}
          {planning(description.offer) && <p className="consequence">{PLANNING}</p>}
          {description.offer.plan !== null && description.offer.plan.changes.length > 0 && (
            <>
              <p className="consequence">
                {describeSentence(variable.name, description.from, description.value)}.{" "}
                {consequence(description.offer.plan.changes)}
              </p>
              {description.shown && (
                <Changes changes={shownChanges(description.offer.plan.changes)} />
              )}
              <div className="panel-actions">
                <Button variant="link" onPress={() => description.onShown(!description.shown)}>
                  {description.shown ? "Hide changes" : "Show changes"}
                </Button>
                <Button
                  variant="primary"
                  isDisabled={props.busy || description.offer.pending}
                  onPress={description.onApply}
                >
                  Apply to {description.offer.plan.changes.length} file
                  {description.offer.plan.changes.length === 1 ? "" : "s"}
                </Button>
              </div>
            </>
          )}
        </section>
      )}
      {/* The one offer that draws nothing to press under any refusal, its own plan's or one held of
          Remove: whether it should draw Remove under a held refusal's sentence, as every other
          offer draws its Apply, is a question left with the maintainer (P19b-24). */}
      {removal !== undefined && (
        <section className="panel-offer" aria-label="Remove the declaration">
          <p className="consequence">{removalSentence(variable, removal.from, removal.unread)}</p>
          {removal.offer.refusal !== null && (
            <p className="panel-refusal" role="status">
              {removal.offer.refusal}
            </p>
          )}
          {removal.offer.refusal === null &&
            removal.offer.plan !== null &&
            removal.offer.plan.changes.length > 0 && (
              <>
                {removal.shown && <Changes changes={shownChanges(removal.offer.plan.changes)} />}
                <div className="panel-actions">
                  <Button variant="link" onPress={() => removal.onShown(!removal.shown)}>
                    {removal.shown ? "Hide changes" : "Show changes"}
                  </Button>
                  <Button
                    variant="secondary"
                    isDisabled={props.busy || removal.offer.pending}
                    onPress={removal.onRemove}
                  >
                    Remove from {removal.from}
                  </Button>
                </div>
              </>
            )}
        </section>
      )}
      <p className="quiet panel-elsewhere">{EDITED_ELSEWHERE}</p>
    </Panel>
  );
}
