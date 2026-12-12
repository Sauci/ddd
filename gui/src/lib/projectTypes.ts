import type { TypeMember, TypeReply, TypesReply, TypeUse, VariableKeyOffer } from "../api/types";
import { baseName } from "./paths";
import { shortValue } from "./variableKeys";

/** What a kind is called on the page: the file says `struct`, a reader reads "structure". */
const KIND_WORDS: Record<string, string> = {
  scalar: "scalar",
  struct: "structure",
  external: "external",
};

/** The word for a type's kind, in the tab's table and on a type's panel alike (`KIND_WORDS`), and
 * "unknown" for a kind the page has no word for. */
export function kindWord(kind: string): string {
  return KIND_WORDS[kind] ?? "unknown";
}

export interface TypeRowShown {
  name: string;
  kind: string;
  kindWord: string;
  description: string;
  uses: number;
  findings: number;
}

/** Every type as the table draws it, in the order the server sorted them. */
export function typeRows(reply: TypesReply): TypeRowShown[] {
  return reply.types.map((entry) => ({ ...entry, kindWord: kindWord(entry.kind) }));
}

/** What the tab's meta line says: how many types, and how many of each kind there are any of. */
export function typesTitle(reply: TypesReply): string {
  if (reply.types.length === 0) return "This project declares no types";
  const counted = (["scalar", "struct", "external"] as const)
    .map((kind) => [kind, reply.types.filter((entry) => entry.kind === kind).length] as const)
    .filter(([, count]) => count > 0)
    .map(([kind, count]) => `${count} ${plural(KIND_WORDS[kind] as string, count)}`);
  return `${reply.types.length} ${plural("type", reply.types.length)} · ${counted.join(", ")}`;
}

/** The line under a type's name on its panel: the word for its kind and its file's own name, and
 * for an external type its header too - an external type fixes nothing a chooser edits, and its
 * header is the one fact that makes it external. "scalar · types.ddd.json", "external ·
 * types.ddd.json · sensor.h". */
export function typeMeta(type: Pick<TypeReply, "kind" | "file" | "header">): string {
  const meta = `${kindWord(type.kind)} · ${baseName(type.file)}`;
  return type.header === null ? meta : `${meta} · ${type.header}`;
}

export interface TypeKeyRow {
  key: string;
  label: string;
  text: string;
  offer: VariableKeyOffer;
}

/** A row per key a scalar fixes, in the order the answer lists them; none for the other kinds.
 *
 * The text reads the way `variableKeys.labelOfRaw` reads a value - "state nothing" for a key
 * nothing states, else its short form - but is not called through it: `labelOfRaw` takes a
 * `VariableReply` it never reads, carried only for symmetry with `startingRaw`, which a type
 * has no use for, since its offer already carries the one value it has, if it has one at all.
 * `shortValue` is `labelOfRaw`'s own formatter, and public for exactly this.
 */
export function keyRowsOfType(reply: TypeReply): TypeKeyRow[] {
  return reply.keys.map((offer) => ({
    key: offer.key,
    label: capitalised(offer.key),
    text: textOf(offer.key, offer.values[0]?.raw ?? null),
    offer,
  }));
}

/** `labelOfRaw`'s own reading of a key's value, without a `VariableReply` to call it with. */
function textOf(key: string, raw: string | null): string {
  return raw === null ? "state nothing" : shortValue(key, raw);
}

export interface TypeMemberRow {
  id: string;
  name: string;
  member: string;
  type: string;
  /** The type it names, for a link to that type's own panel; `null` when it carries a datatype
   * of its own, the way `type`'s text already reads. Carried on the row itself so a reader of
   * it never has to pair it back up with `reply.members` by position. */
  typename: string | null;
  unit: string;
  bits: string;
  dimensions: string;
}

/** A structure's members as the panel's columns read them. */
export function memberRows(reply: TypeReply): TypeMemberRow[] {
  return reply.members.map((member: TypeMember) => ({
    id: member.name,
    name: member.name,
    member: member.member,
    type: member.typename ?? member.datatype ?? "",
    typename: member.typename,
    unit: member.unit ?? "",
    bits: member.bits === null ? "" : String(member.bits),
    dimensions: member.dimensions.join(" × "),
  }));
}

/** What a row of a type's "Where it is used" says under What: the component declaring the
 * variable and what it does with it, or the one word "member" for a structure's member - never
 * which kind of member, a value or bits, which the structure's own Members table says. A
 * constant's uses say no role (`constantUseWhat`, lib/constantUses.ts). */
export function typeUseWhat(use: TypeUse): string {
  return use.kind === "member" ? "member" : `${use.component ?? ""} · ${use.role ?? ""}`;
}

/** One of the three writes a type's panel offers: a key it fixes, its description, or its name. */
export type TypeWrite = "key" | "describe" | "rename";

/** The description a type's panel would write, `null` while there is none: the text in its field
 * once it differs from the type's own, `typed` being `undefined` until anything is typed there. An
 * emptied field is a description too. What `activeWrite` takes as `described`, where it is not
 * `null`. */
export function descriptionDraft(
  typed: string | undefined,
  own: string | undefined,
): string | null {
  return typed !== undefined && typed !== own ? typed : null;
}

/**
 * Which of a type's panel's three writes is previewed and applied, `null` while none is: a key's
 * row open comes first, then a new name typed, then the description edited away from the type's
 * own (`described`). Typing a name clears the description and the row, and editing the description
 * clears the name and the row, so those two never stand together. Opening a row clears neither:
 * a name or a description typed before it waits behind the open row, still in its field, and is
 * previewed again once the row is closed. That is the one case the order decides.
 */
export function activeWrite(
  selected: string | undefined,
  renameTo: string | null,
  described: boolean,
): TypeWrite | null {
  if (selected !== undefined) return "key";
  if (renameTo !== null) return "rename";
  return described ? "describe" : null;
}

/** A noun in the count it is asked for: `plural("type", 1)` is `"type"`, `plural("type", 2)` is
 * `"types"`. `lib/plans.ts`, `lib/units.ts` and `lib/undo.ts` each already spell their own single noun's plural
 * inline; this tab counts four - `type` and each of the three kinds - which is worth one shared
 * helper instead of four. */
function plural(noun: string, count: number): string {
  return count === 1 ? noun : `${noun}s`;
}

/** `capitalised("datatype")` is `"Datatype"`: a key's label, from its own json spelling. */
function capitalised(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
