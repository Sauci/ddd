const SEGMENT = /\[(\d+)\]|([^.[\]]+)/g;

/** `a.b[2].c` -> `["a", "b", 2, "c"]`: the twin of `ddd.pointers.segments`. */
export function segments(pointer: string): (string | number)[] {
  return Array.from(pointer.matchAll(SEGMENT), (match) =>
    match[1] === undefined ? (match[2] as string) : Number(match[1]),
  );
}

/** The pointer the segments spell, the way ddd spells it. */
export function pointerOf(parts: readonly (string | number)[]): string {
  return parts.reduce<string>((pointer, part) => {
    if (typeof part === "number") return `${pointer}[${part}]`;
    return pointer === "" ? part : `${pointer}.${part}`;
  }, "");
}

/** Whether a finding at `pointer` is about the entry at `entry` or about something inside it. */
export function within(pointer: string, entry: string): boolean {
  return pointer === entry || pointer.startsWith(`${entry}.`) || pointer.startsWith(`${entry}[`);
}
