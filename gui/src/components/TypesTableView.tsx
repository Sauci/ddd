import type { TypesReply } from "../api/types";
import { typeRows, typesTitle } from "../lib/projectTypes";
import { Banner } from "../ui/Banner";
import { Cell, Column, LongTable, Row, TableBody, TableHeader } from "../ui/Table";

export interface TypesTableViewProps {
  types: TypesReply;
  /** The type whose panel is open, as the address names it. */
  selected: string | undefined;
  onSelect: (name: string | undefined) => void;
  /** The names of the types files that did not load, which declare types this list cannot show.
   * Empty when every file loaded. */
  unreadable: readonly string[];
  /** Names of files that did not load without saying what kind they are, so this tab
   * cannot claim their entries were its own. */
  untold: readonly string[];
}

/** The Types tab's table: a picture of its props. */
export function TypesTableView({
  types,
  selected,
  onSelect,
  unreadable,
  untold,
}: TypesTableViewProps) {
  const rows = typeRows(types);
  return (
    <>
      {/* One unreadable file does not blank the others: the list shows what loaded, and says
          which file's types are missing from it. */}
      {unreadable.length > 0 && (
        <Banner tone="warning">
          {unreadable.join(", ")} did not load, so the types declared there are not listed.
        </Banner>
      )}
      {/* A file nobody could read says nothing about what kind of file it is, so this tab cannot
          claim its entries were its own - only that whatever is declared there is missing. It is
          the commonest way a file fails, an editor saving it half-written, so the banner says so
          rather than leave the tab silent about it. */}
      {untold.length > 0 && (
        <Banner tone="warning">
          {untold.join(", ")} did not load, so whatever is declared there is not listed.
        </Banner>
      )}
      <p className="summary">{typesTitle(types)}</p>
      {rows.length > 0 && (
        <LongTable
          aria-label="Types"
          selectionMode="single"
          selectedKeys={selected === undefined ? [] : [selected]}
          onSelectionChange={(keys) => {
            const key = keys === "all" ? undefined : [...keys][0];
            onSelect(typeof key === "string" ? key : undefined);
          }}
        >
          <TableHeader>
            {/* Widths. Kind is fixed at 90px, its words `KIND_WORDS`' and "unknown". The other four
                share the rest - Type 2fr, Description 5fr, Used by and Findings 1fr each - and a
                column never goes below its `minWidth`: Type keeps 150px, Used by and Findings 80px,
                and Description takes what is left, its sentences cut with an ellipsis. A type's
                name longer than its column is cut with an ellipsis too, never wrapped. The floors
                sum to 500px (150 + 90 + 100 + 80 + 80): where the box is narrower than that, it
                scrolls sideways. */}
            <Column isRowHeader width="2fr" minWidth={150}>
              Type
            </Column>
            <Column width={90}>Kind</Column>
            <Column width="5fr" minWidth={100}>
              Description
            </Column>
            <Column width="1fr" minWidth={80}>
              Used by
            </Column>
            <Column width="1fr" minWidth={80}>
              Findings
            </Column>
          </TableHeader>
          <TableBody items={rows}>
            {(row) => (
              <Row id={row.name}>
                <Cell>{row.name}</Cell>
                <Cell>{row.kindWord}</Cell>
                <Cell>{row.description}</Cell>
                <Cell>{used(row.uses)}</Cell>
                <Cell>{row.findings === 0 ? "" : String(row.findings)}</Cell>
              </Row>
            )}
          </TableBody>
        </LongTable>
      )}
    </>
  );
}

/** "3 places", and nothing at all where a type is named nowhere - a count of zero is noise in a
 * column a reader scans for the ones that are used. */
function used(count: number): string {
  return count === 0 ? "" : `${count} place${count === 1 ? "" : "s"}`;
}
