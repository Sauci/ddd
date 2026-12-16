import type { UnitsReply } from "../api/types";
import { descriptionOf, findingCheck, isUnused, statedBy, unitRows } from "../lib/projectUnits";
import { Chip } from "../ui/Chip";
import { also, Cell, Column, LongTable, Row, TableBody, TableHeader } from "../ui/Table";

export interface UnitsTableViewProps {
  units: UnitsReply;
  /** The unit whose panel is open, or `undefined`. */
  selected: string | undefined;
  /** A row selected, or the selected one let go. */
  onSelect: (unit: string | undefined) => void;
}

/** The Units tab's table, drawn from what the api answered: a picture of its props. */
export function UnitsTableView({ units, selected, onSelect }: UnitsTableViewProps) {
  const rows = unitRows(units.units);
  const hasVocabulary = units.vocabulary !== null;
  return (
    <LongTable
      aria-label="Units"
      selectionMode="single"
      selectedKeys={new Set(selected === undefined ? [] : [selected])}
      onSelectionChange={(keys) => {
        const key = keys === "all" ? undefined : [...keys][0];
        onSelect(rows.find((row) => row.unit === key)?.unit);
      }}
    >
      <TableHeader>
        {/* Widths. Unit and Findings are fixed: a unit is free text, so one longer than Unit's 96px
            is cut with an ellipsis, never wrapped, and Findings holds one chip, "unknown-unit" or
            "duplicate-unit" (`findingCheck`), in its 130px. Description and Stated by share the
            rest, 3fr to 1fr, and a column never goes below its `minWidth`: Stated by keeps 135px,
            which holds "1 variable, 1 type" (`statedBy`), and Description takes what is left, a
            longer sentence cut with an ellipsis. The floors sum to 461px (96 + 100 + 135 + 130):
            where the box is narrower than that, it scrolls sideways. */}
        <Column isRowHeader width={96}>
          Unit
        </Column>
        <Column width="3fr" minWidth={100}>
          Description
        </Column>
        <Column className={also("stated")} width="1fr" minWidth={135}>
          Stated by
        </Column>
        <Column width={130}>Findings</Column>
      </TableHeader>
      <TableBody items={rows}>
        {(row) => {
          const check = findingCheck(row);
          const unused = isUnused(row);
          return (
            <Row id={row.unit} className={also(check === null ? "" : "has-error")}>
              <Cell className={also("unit")}>{row.unit}</Cell>
              <Cell className={also(row.files.length === 0 ? "quiet" : "")}>
                {descriptionOf(row, hasVocabulary)}
              </Cell>
              <Cell className={also(unused ? "stated quiet" : "stated")}>{statedBy(row)}</Cell>
              {/* Both checks are errors unless a build lowers them, which the row's count does
                  not say: the panel shows each finding at its own severity. */}
              <Cell>{check !== null && <Chip tone="error">{check}</Chip>}</Cell>
            </Row>
          );
        }}
      </TableBody>
    </LongTable>
  );
}
