import type { ListedFinding } from "../api/types";
import { declarationKey } from "../lib/filter";
import { Banner } from "../ui/Banner";
import { Button } from "../ui/Button";
import { Cell, Column, LongTable, Row, TableBody, TableHeader } from "../ui/Table";
import { FindingChip } from "./FindingChip";

/** One row of a component's table: what `GET /api/component` answers of a declaration
 * (`ComponentRow`), with the key the table knows it by and the findings filed on it. Nothing in it
 * is decided here: `shape` is the Shape column's text as the server put it together, `grid` says
 * whether that text is a button to the values page, and `unit` is the unit the declaration
 * means. */
export interface DeclarationLine {
  /** The key the row is known by: where the declaration is in its file (`ComponentRow.pointer`). */
  id: string;
  /** The declaration's name, or the placeholder the page names one that states none by. */
  name: string;
  scope: string | null;
  kind: string | null;
  type: string | null;
  unit: string;
  shape: string | null;
  grid: boolean;
  own: readonly ListedFinding[];
}

export interface ComponentTableViewProps {
  /** The component the table is of, for its label. */
  name: string;
  /** The rows to draw: those the filter leaves, as many as have been put back. */
  rows: readonly DeclarationLine[];
  /** Whether the table has rows still to come (`rowsToCome`, lib/filter.ts). */
  rowsToCome: boolean;
  /** The keys of the rows selected: the declaration whose panel is open. */
  selected: ReadonlySet<string>;
  /** The page is stopped: the buttons in the cells do nothing. */
  stopped: boolean;
  /** A row selected, or the selection cleared: the key of the row. */
  onSelect: (key: string | undefined) => void;
  /** The Shape button pressed: the declaration whose values page to open. */
  onValues: (name: string) => void;
  /** The Unit button pressed: the declaration whose unit to set. */
  onUnit: (name: string) => void;
}

/** A component's table, a picture of its props: a row for each declaration, its scope, name, kind,
 * type, shape, unit and findings. The Shape cell is a button to the declaration's values page where
 * its row says a grid opens, and plain text otherwise. */
export function ComponentTableView({
  name,
  rows,
  rowsToCome,
  selected,
  stopped,
  onSelect,
  onValues,
  onUnit,
}: ComponentTableViewProps) {
  return (
    <LongTable
      aria-label={`Declarations of ${name}`}
      rowsToCome={rowsToCome}
      selectionMode="single"
      selectedKeys={selected}
      onSelectionChange={(keys) => onSelect(keys === "all" ? undefined : [...keys][0]?.toString())}
    >
      <TableHeader>
        {/* Widths measured in Chrome (fix round 3) on scratch copies of examples/demo, of a
          generated project of 10,000 declarations and of examples/vocabulary. Scope and Kind
          are fixed, their words the schema's own: "output" takes 63px of Scope's 70px
          (`minWidth` repeats it, as React Aria floors a column with none of its own at 75px),
          "measurement" 109px of Kind's 115px. The other five share the rest - Name and Type
          3fr each, Shape 2fr, Unit 1fr, Findings 4fr - in a 1280px window 204px each for Name
          and Type, 135px for Shape and 272px for Findings, which hold the widest name
          (examples/vocabulary's ManifoldPressure, 132px), the widest type (the demo's
          SensorDiagnosis_t, 137px), the widest shape (a dimension naming a constant,
          examples/vocabulary's PRESSURE_CELLS, 120px) and a row's two chips (the generated
          project's unused-output and missing-id, 200px). A panel beside the table leaves it a
          box of about 552px, 537px once a browser draws the box's own vertical scrollbar; a
          column never goes below its `minWidth`, so Name keeps 140px there, every name of the
          three projects whole - a longer one is cut with an ellipsis, never wrapped - and
          Unit 55px, which holds "degC" and "none", while Type, Shape and Findings share what
          is left - 49px, 40px and 66px in a 535px box - each cut where it runs longer. The
          floors sum to 515px: beside a panel they fit a window down to about 1029px wide -
          1072px where a browser draws the box's own vertical scrollbar and the page's, 15px
          each - and narrower, until the panel moves under the table at 900px, the box scrolls
          sideways; with no panel the table fits a window down to about 547px (577px). */}
        <Column width={70} minWidth={70}>
          Scope
        </Column>
        <Column isRowHeader width="3fr" minWidth={140}>
          Name
        </Column>
        <Column width={115}>Kind</Column>
        <Column width="3fr" minWidth={45}>
          Type
        </Column>
        <Column width="2fr" minWidth={40}>
          Shape
        </Column>
        <Column width="1fr" minWidth={55}>
          Unit
        </Column>
        <Column width="4fr" minWidth={50}>
          Findings
        </Column>
      </TableHeader>
      <TableBody
        items={rows}
        // The cells' buttons are disabled with `stopped`, which a row does not hold: React Aria
        // keeps each row it has rendered for its item, and draws it again only when the item
        // changes or a value named here does.
        dependencies={[stopped]}
      >
        {(row) => (
          <Row
            id={declarationKey(row)}
            className={({ defaultClassName }) =>
              row.own.some((finding) => finding.severity === "error")
                ? `${defaultClassName} has-error`
                : (defaultClassName ?? "")
            }
          >
            <Cell>{row.scope}</Cell>
            <Cell>{row.name}</Cell>
            <Cell>{row.kind}</Cell>
            <Cell>{row.type}</Cell>
            <Cell>
              {row.grid ? (
                <Button
                  variant="link"
                  aria-label={`Show the values of ${row.name}`}
                  isDisabled={stopped}
                  onPress={() => onValues(row.name)}
                >
                  {row.shape}
                </Button>
              ) : (
                row.shape
              )}
            </Cell>
            <Cell>
              <Button
                variant="link"
                aria-label={`Set the unit of ${row.name}`}
                isDisabled={stopped}
                onPress={() => onUnit(row.name)}
              >
                {row.unit === "" ? <span className="quiet">none</span> : row.unit}
              </Button>
            </Cell>
            <Cell>
              {row.own.map((finding) => (
                <FindingChip key={finding.key} severity={finding.severity} check={finding.check} />
              ))}
            </Cell>
          </Row>
        )}
      </TableBody>
    </LongTable>
  );
}

/** What a component's page says in place of its table while its file is not read: the words the
 * server answers with (`ComponentReply.error`), and, where a newer read failed over a kept
 * answer, the failed read's own. */
export function ComponentUnreadView({
  error,
  readFailed,
}: {
  error: string;
  readFailed: string | null;
}) {
  return (
    <>
      {readFailed !== null && <Banner tone="error">{readFailed}</Banner>}
      <Banner tone="error">{error}</Banner>
    </>
  );
}
