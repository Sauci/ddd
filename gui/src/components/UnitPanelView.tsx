import { useMemo } from "react";
import type { PlanReply, ProjectUnit, UnitReply, UnitsReply } from "../api/types";
import { useDrawnRows } from "../hooks/useDrawnRows";
import { filterLine, PLACES, placeKey, placesShown, tableDrawn } from "../lib/filter";
import { distinctFindings, keyedFindings } from "../lib/findings";
import { baseName } from "../lib/paths";
import { consequence } from "../lib/plans";
import {
  offers,
  placeRole,
  placeRoute,
  renameConsequence,
  renameSections,
  unitMeta,
} from "../lib/projectUnits";
import type { Route } from "../lib/route";
import { FilterField } from "../ui/FilterField";
import { Panel } from "../ui/Panel";
import { Sentence } from "../ui/Sentence";
import { also, Cell, Column, LongTable, Row, TableBody, TableHeader } from "../ui/Table";
import { UpdatingNote } from "../ui/UpdatingNote";
import { FindingChip } from "./FindingChip";
import { Outcome } from "./Outcome";
import { UnitPicker } from "./UnitPicker";

/** A change a unit's panel applies. */
export type UnitAction = "describe" | "add" | "remove" | "rename";

/** Where one change stands: its plan once it has come, and why it cannot be applied. */
export interface Offer {
  /** The plan; `null` while it is being asked for, or when it was refused. */
  plan: PlanReply | null;
  /** Why the plan was refused, or why applying it was; `null` when neither was. */
  refusal: string | null;
  /** Whether `plan` is `null` because there is none to trust yet: a description's own debounced
   * request has not yet caught up with what the fields now say, or the server has not yet answered
   * the one that has (`planShown`, `lib/typing.ts` - never an earlier request's answer, kept on
   * screen in its place). `plan` is drawn, and Apply offered, only once this is `false`; until
   * then, with no refusal to say, the panel says `PLANNING` in its place (`planning`,
   * lib/plans.ts). */
  pending: boolean;
}

export interface UnitPanelViewProps {
  unit: ProjectUnit;
  reply: UnitReply;
  units: UnitsReply;
  /** What the filter of the places reads: those whose name or file holds it are drawn
   * (`placesShown`), and the line beside it says how many of how many. */
  placesFilter: string;
  onPlacesFilter: (text: string) => void;
  /** What the Description field reads: what is being typed, else the vocabulary's description. */
  description: string;
  onDescription: (text: string) => void;
  /** What the rename picker's field reads: what is being typed, else the spelling chosen, else
   * the unit's own. */
  typed: string;
  /** What narrows the picker's sections: "" unless the reader is typing - opening the picker lists
   * everything, not just what contains the spelling it shows. */
  narrow: string;
  onTyped: (text: string) => void;
  /** A spelling chosen from the picker, or typed and confirmed with Enter. */
  onChosen: (unit: string) => void;
  /** The picker's list closed or its field was left: what was typed there is dropped. */
  onPickerClosed: () => void;
  /** Whether the picker's text is not the spelling settled on (`unsettled`, lib/typing.ts): the
   * rename then says how to settle it, in place of its plan and Apply. */
  unsettled: boolean;
  /** The spelling chosen to rename the unit to, or `null` while none is. */
  to: string | null;
  /** Each change asked for, or `null` while it is not: the description left as it is, no
   * spelling chosen, or a change the unit's state does not offer. */
  describing: Offer | null;
  adding: Offer | null;
  removing: Offer | null;
  renaming: Offer | null;
  /** The change whose lines Show changes has opened, or `null`. */
  shown: UnitAction | null;
  onShown: (action: UnitAction | null) => void;
  onApply: (action: UnitAction) => void;
  /** Applying, or the server stopped: nothing can be changed or applied. */
  busy: boolean;
  onClose: () => void;
  /** A place's name followed to the page of what states the unit there (`placeRoute`). */
  onOpen: (route: Route) => void;
  /** Whether the findings may be about to change: the panel says so where it lists them, also while
   * it lists none - an edit may be about to bring the first. */
  updating?: boolean;
}

/** One unit's panel, drawn from what the api answered: a picture of its props. */
export function UnitPanelView(props: UnitPanelViewProps) {
  const { unit, reply, units, to } = props;
  const hasVocabulary = units.vocabulary !== null;
  const offered = offers(unit, hasVocabulary);
  const outcome = (
    action: UnitAction,
    offer: Offer | null,
    sentence: (plan: PlanReply) => string,
    label: (plan: PlanReply) => string,
  ) => (
    <Outcome
      offer={offer}
      sentence={sentence}
      label={label}
      // The rename is the one change every panel offers, and its button the panel's own.
      variant={action === "rename" ? "primary" : "secondary"}
      shown={props.shown === action}
      onShown={(shown) => props.onShown(shown ? action : null)}
      onApply={() => props.onApply(action)}
      busy={props.busy}
    />
  );
  const files = (plan: PlanReply) => consequence(plan.changes);
  const places = useMemo(
    () => placesShown(reply.sites, props.placesFilter),
    [reply.sites, props.placesFilter],
  );
  // The places the table draws: those the filter leaves, put back a thousand at a time where it
  // is widened past the rows drawn (`useDrawnRows`).
  const drawn = useDrawnRows(places, placeKey);
  return (
    <Panel title={unit.unit} meta={unitMeta(unit, reply, hasVocabulary)} onClose={props.onClose}>
      <UpdatingNote updating={props.updating === true} />
      {reply.findings.length > 0 && (
        <ul className="panel-findings">
          {keyedFindings(distinctFindings(reply.findings)).map(([finding, key]) => (
            <li key={key}>
              <FindingChip severity={finding.severity} check={finding.check} />{" "}
              <span className="quiet">{finding.message}</span>
            </li>
          ))}
        </ul>
      )}
      <h3 className="panel-heading">Where it is stated</h3>
      {reply.sites.length === 0 ? (
        <p className="quiet">Nothing in the project states {unit.unit}.</p>
      ) : (
        <>
          <FilterField
            label="Filter places"
            value={props.placesFilter}
            onChange={props.onPlacesFilter}
            line={filterLine(props.placesFilter, places.length, reply.sites.length, PLACES)}
          />
          {tableDrawn(props.placesFilter, places.length) && (
            // A unit may be stated thousands of times over, which makes this table as long as any
            // other long table, so it is virtualised the same way. `.panel-declarations` beside
            // `.long`, for this table alone: it draws in a panel, and keeps the look of a panel's
            // tables - its header's own size, the margin above the table - rather than `.long`'s
            // own, smaller, unmargined one.
            //
            // Widths. What is fixed at 140px: its words are `placeRole`'s, "structure member" the
            // widest. File and Where share the rest, 1fr each, and a column never goes below its
            // `minWidth`: File keeps 180px, for the demo's widest file name
            // (user_interface.ddd.json), and Where, whose names are short, takes what is left,
            // above a floor of 125px. A name longer than its column is cut with an ellipsis, never
            // wrapped. The floors sum to 445px (125 + 180 + 140): where the box is narrower than
            // that, it scrolls sideways.
            <LongTable aria-label={`Where ${unit.unit} is stated`} className="panel-declarations">
              <TableHeader>
                <Column isRowHeader width="1fr" minWidth={125}>
                  Where
                </Column>
                <Column width="1fr" minWidth={180}>
                  File
                </Column>
                <Column width={140}>What</Column>
              </TableHeader>
              <TableBody items={drawn}>
                {(site) => (
                  <Row id={placeKey(site)}>
                    <Cell>
                      <Sentence
                        parts={[{ text: site.name, to: placeRoute(site) }]}
                        onFollow={props.onOpen}
                      />
                    </Cell>
                    <Cell className={also("quiet")}>{baseName(site.path)}</Cell>
                    <Cell>{placeRole(site)}</Cell>
                  </Row>
                )}
              </TableBody>
            </LongTable>
          )}
        </>
      )}
      {offered.describe && (
        <section className="panel-offer" aria-label="Description">
          <label className="panel-field">
            Description
            <input
              type="text"
              value={props.description}
              disabled={props.busy}
              onChange={(event) => props.onDescription(event.target.value)}
            />
          </label>
          {outcome("describe", props.describing, files, () => "Save")}
        </section>
      )}
      {offered.remove && (
        <section className="panel-offer" aria-label="Remove from the vocabulary">
          {outcome("remove", props.removing, files, () => "Remove from the vocabulary")}
        </section>
      )}
      {offered.add && (
        <section className="panel-offer" aria-label="Add to the vocabulary">
          {outcome("add", props.adding, files, () => "Add to the vocabulary")}
        </section>
      )}
      <section className="panel-offer" aria-label="Rename">
        <UnitPicker
          label={`Rename ${unit.unit} to`}
          sections={renameSections(unit.unit, units, props.narrow)}
          typed={props.typed}
          onTyped={props.onTyped}
          onPick={(chosen) => {
            // Only Enter on the no-unit label answers `null`, and a unit cannot be renamed into
            // none: the rename lists no such entry, and ignores it.
            if (chosen !== null) props.onChosen(chosen);
          }}
          onClose={props.onPickerClosed}
          unsettled={props.unsettled}
          note={undefined}
          isDisabled={props.busy}
          autoFocus={null}
        />
        <p className="rename-note">
          Only the spelling changes; values, limits and conversions stay as they are.
        </p>
        {!props.unsettled &&
          to !== null &&
          outcome(
            "rename",
            props.renaming,
            (plan) => renameConsequence(plan, unit, to, units),
            (plan) => `Apply to ${plan.changes.length} file${plan.changes.length === 1 ? "" : "s"}`,
          )}
      </section>
    </Panel>
  );
}
