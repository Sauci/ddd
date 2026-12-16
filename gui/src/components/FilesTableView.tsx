import type { FilesReply, SourceFile } from "../api/types";
import { cellsOf, rowsOf, selectedIndices } from "../lib/files";
import { also, Cell, Column, LongTable, Row, TableBody, TableHeader } from "../ui/Table";

export interface FilesTableViewProps {
  reply: FilesReply;
  /** Every file the last analysis read (`State.files`), joined to `reply`'s entries by path -
   * `rowsOf` and `cellsOf` (lib/files.ts) are the two decisions this tab needs made; this view
   * only draws what they answer. */
  files: readonly SourceFile[];
  /** The row's key the address names (`Route`'s own `path`), or `undefined` for the bare tab.
   * One key can belong to more than one row - a literal entry and a pattern's child naming the
   * same file (`FileRow.key`'s own doc, lib/files.ts) - so every row whose `key` matches this is
   * marked, never only the first (`selectedIndices`, lib/files.ts). A `path` no row carries (a
   * sub-project's own entry, out of this tab's reach) marks nothing, which is not an error. */
  selected: string | undefined;
  onSelect: (key: string | undefined) => void;
}

/** The Files tab's table: a picture of `rowsOf`'s rows, each drawn through `cellsOf` (lib/files.ts)
 * - entry, kind, state and findings, in that order - a pattern's matched files indented beneath its
 * own row. Rows are keyed by their position in `rowsOf`'s list rather than by their own `key`,
 * since two rows may share one: a literal entry and a pattern's child can both name the same file
 * (New file appends a literal entry even where a pattern already names the file). Nothing here
 * decides anything `rowsOf`, `cellsOf` or `selectedIndices` did not already: a sub-project is a row
 * of kind `project`, drawn exactly as any other kind and never expanded. */
export function FilesTableView({ reply, files, selected, onSelect }: FilesTableViewProps) {
  const rows = rowsOf(reply, files);
  return (
    rows.length > 0 && (
      <LongTable
        aria-label="Files"
        selectionMode="single"
        selectedKeys={selected === undefined ? [] : selectedIndices(rows, selected)}
        onSelectionChange={(keys) => {
          const key = keys === "all" ? undefined : [...keys][0];
          const index = typeof key === "number" ? key : undefined;
          onSelect(index === undefined ? undefined : rows[index]?.key);
        }}
      >
        <TableHeader>
          {/* Widths. Kind and Findings are fixed: Kind's words are the file kinds the server's
              `kind_of` answers, and Findings a count. Entry and State share the rest, 3fr to 2fr,
              and a column never goes below its `minWidth`: Entry keeps 280px and State 60px, and a
              longer sentence is cut with an ellipsis. An entry longer than its column is cut with
              an ellipsis too, never wrapped. The floors sum to 520px (280 + 100 + 60 + 80): where
              the box is narrower than that, it scrolls sideways. */}
          <Column isRowHeader width="3fr" minWidth={280}>
            Entry
          </Column>
          <Column width={100}>Kind</Column>
          <Column width="2fr" minWidth={60}>
            State
          </Column>
          <Column width={80}>Findings</Column>
        </TableHeader>
        <TableBody>
          {rows.map((row, index) => {
            const cells = cellsOf(row, reply.project);
            return (
              // biome-ignore lint/suspicious/noArrayIndexKey: a row is its own position in rowsOf's list - two rows may share one `key`
              <Row key={index} id={index} className={also(row.child ? "child" : "")}>
                <Cell>{cells.entry}</Cell>
                <Cell>{cells.kind}</Cell>
                <Cell>{cells.state}</Cell>
                <Cell>{cells.findings}</Cell>
              </Row>
            );
          })}
        </TableBody>
      </LongTable>
    )
  );
}
