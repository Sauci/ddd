import { useMemo, useState } from "react";
import type { State } from "../api/types";
import { useUpdating } from "../hooks/updating";
import { useDrawnRows } from "../hooks/useDrawnRows";
import { emptyProjectLine } from "../lib/files";
import { COMPONENTS, componentKey, componentsShown, filterLine, tableDrawn } from "../lib/filter";
import { tableLine } from "../lib/findings";
import { shownPath } from "../lib/paths";
import type { Route } from "../lib/route";
import { Button } from "../ui/Button";
import { FilterField } from "../ui/FilterField";
import { Sentence } from "../ui/Sentence";
import { also, Cell, Column, LongTable, Row, TableBody, TableHeader } from "../ui/Table";

interface Props {
  state: State;
  onComponent: (file: string) => void;
  /** Following a line's link to the page it leads to: an empty project's to New file. */
  onOpen: (route: Route) => void;
}

/**
 * The open project's `Table` tab: its components and how many findings each has. The project's name
 * is the heading above the tabs, so this screen and the canvas share it. A row's counts are not
 * marked while the findings update: the line above them is, and the heading says so. A row counts
 * what is filed on its file, a disagreement on each of the files it concerns, and the line the
 * project's statements, each once as `ddd check` counts them. The filter above the table leaves the
 * components whose name or file holds what is typed (`componentsShown`), and says how many of how
 * many; the line above it goes on counting the whole project's statements. Where it leaves no
 * component, the table is not drawn (`tableDrawn`).
 */
export function ProjectPage({ state, onComponent, onOpen }: Props) {
  const updating = useUpdating();
  const [filter, setFilter] = useState("");
  const components = useMemo(
    () => state.files.filter((file) => file.kind === "component"),
    [state.files],
  );
  const shown = useMemo(
    () => componentsShown(components, state.project, filter),
    [components, state.project, filter],
  );
  // The rows the table draws: those the filter leaves, put back a thousand at a time where it is
  // widened past the rows drawn (`useDrawnRows`).
  const drawn = useDrawnRows(shown, componentKey);
  const empty = emptyProjectLine(state.files);
  return (
    <>
      <p className="summary">{tableLine(state.statements, updating)}</p>
      {/* A project that includes no component lists none: the line says how to write one
          (`emptyProjectLine`), above the table's header. */}
      {empty !== null && (
        <p className="quiet">
          <Sentence parts={empty} onFollow={onOpen} />
        </p>
      )}
      <FilterField
        label="Filter components"
        value={filter}
        onChange={setFilter}
        line={filterLine(filter, shown.length, components.length, COMPONENTS)}
      />
      {tableDrawn(filter, shown.length) && (
        <LongTable
          aria-label="Components"
          // A press anywhere in a row opens its component, not only a press on the Name button, and
          // so does Enter on a focused row. A mouse dragged across a File cell selects its path, to
          // be copied, and opens nothing: React Aria's `usePress` turns text selection off on the
          // row pressed, which a cell's own `user-select` turns on again within it, and a press
          // that selected words is no press of the row (`Table`, ui/Table.tsx) - as a drag over an
          // entry of the Files tab selects it, and opens no panel. The Name button's own `onPress`
          // does not also fire the row's: `usePress` stops a press event from propagating past
          // whichever element handles it first, by default, and a `Button` never opts out of that
          // (`usePress.mjs`'s own `shouldStopPropagation`) - so the two never fire together over
          // one click.
          onRowAction={(key) => onComponent(String(key))}
        >
          <TableHeader>
            {/* Errors and Warnings are fixed at 70px and 90px, for their headers and any count -
              Errors with a `minWidth` of its own, as React Aria floors a column with none at
              75px. Component and File share the rest, 1fr to 3fr. A column never goes below its
              `minWidth`: in a narrower window Component keeps 110px, and a longer name is cut
              with an ellipsis, never wrapped (ui.css says how, for a name that is a button),
              while File takes what is left, 75px at the least. Each path is shown relative to
              the project's directory (`shownPath`) with the absolute one in its title. This table
              never sits beside a panel; its floors add up to 345px, and in a box narrower than
              that the box scrolls sideways. */}
            <Column isRowHeader width="1fr" minWidth={110}>
              Component
            </Column>
            <Column width={70} minWidth={70}>
              Errors
            </Column>
            <Column width={90}>Warnings</Column>
            <Column width="3fr" minWidth={75}>
              File
            </Column>
          </TableHeader>
          <TableBody items={drawn}>
            {(file) => (
              <Row
                id={componentKey(file)}
                className={also(file.findings.error > 0 ? "has-error" : "")}
              >
                <Cell>
                  <Button variant="link" onPress={() => onComponent(file.path)}>
                    {file.name ?? file.path}
                  </Button>
                </Cell>
                <Cell>{file.findings.error}</Cell>
                <Cell>{file.findings.warning}</Cell>
                {/* The path relative to the project's directory (`shownPath`), the absolute one in
                  its title. On a span: React Aria's `Cell` hands its element no `title`
                  (`filterDOMProps` passes on only `dir`, `lang`, `hidden`, `inert` and `translate`
                  of the global attributes), so the title shows over the path's text. */}
                <Cell className={also("path")}>
                  <span title={file.path}>{shownPath(state.project, file.path)}</span>
                </Cell>
              </Row>
            )}
          </TableBody>
        </LongTable>
      )}
    </>
  );
}
