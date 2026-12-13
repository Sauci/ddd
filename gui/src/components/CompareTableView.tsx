import type { FindingRow } from "../lib/findings";
import { also, Cell, Column, LongTable, Row, TableBody, TableHeader } from "../ui/Table";
import { FindingLine } from "./FindingChip";

export interface CompareTableViewProps {
  rows: readonly FindingRow[];
  /** The key of the row whose panel is open, or `undefined`. */
  selected: string | undefined;
  onSelect: (key: string | undefined) => void;
}

/** The Compare tab's table of findings, worst first: every row a comparison answers, of which only
 * the rows in view are drawn (`LongTable`), as every long table but the Findings tab's is - its
 * findings come in one reply, so no page of them is asked for as the reader scrolls, and a verdict
 * filing thousands drew every one into the document, each key and each selection then waiting on
 * all of them. A picture of its props. */
export function CompareTableView({ rows, selected, onSelect }: CompareTableViewProps) {
  return (
    <LongTable
      aria-label="Findings"
      selectionMode="single"
      selectedKeys={new Set(selected === undefined ? [] : [selected])}
      onSelectionChange={(keys) => {
        const key = keys === "all" ? undefined : [...keys][0];
        onSelect(rows.find((row) => row.key === key)?.key);
      }}
    >
      <TableHeader>
        {/* Widths. Check is the Findings tab's 200px (`.findings-window`, ui.css), which holds a
            check's chip and its severity's word side by side for all but the few longest of ddd's
            checks, whose names are then cut short in their chips, never the word (`FindingLine`).
            File keeps 232px, for the baseline's sensor_hub.ddd.json and its cell's padding. Message
            takes the rest, a longer message cut with an ellipsis, never wrapped, and read whole in
            the panel its row opens. The floors sum to 532px (200 + 100 + 232): where the box is
            narrower than that, it scrolls sideways. */}
        <Column isRowHeader width={200}>
          Check
        </Column>
        <Column width="2fr" minWidth={100}>
          Message
        </Column>
        <Column width="1fr" minWidth={232}>
          File
        </Column>
      </TableHeader>
      <TableBody items={rows}>
        {(row) => (
          <Row id={row.key} className={also(row.finding.severity === "error" ? "has-error" : "")}>
            <Cell>
              <FindingLine severity={row.finding.severity} check={row.finding.check} />
            </Cell>
            <Cell>{row.finding.message}</Cell>
            <Cell className={also("quiet")}>{row.file}</Cell>
          </Row>
        )}
      </TableBody>
    </LongTable>
  );
}
