import type {
  CompareReply,
  ConstantReply,
  ConstantUse,
  DeclarableName,
  DeclarableReply,
  FilesPlanReply,
  FilesReply,
  Finding,
  FindingsReply,
  FixReply,
  GridAxis,
  IncludedEntryReply,
  KindForm,
  ListedFinding,
  PlannedChange,
  PlanReply,
  ProjectUnit,
  RasterReply,
  RasterUse,
  Renamed,
  SectionReply,
  SectionUse,
  SettleReply,
  SharedEntry,
  SharedReply,
  SourceFile,
  State,
  TypeReply,
  TypesReply,
  UndoPreview,
  UnitReply,
  UnitsReply,
  ValuesReply,
  VariableKeyCarried,
  VariableKeyOffer,
  VariableKeyValue,
  VariableReply,
} from "../api/types";

// Paths as the spec's own examples spell them (docs/superpowers/specs/2026-09-18-gui-units-
// design.md, 4.3): absolute and posix, on a Windows checkout.
const SENSOR_HUB = "C:/work/demo/components/sensor_hub.ddd.json";
const CONTROLLER = "C:/work/demo/components/controller.ddd.json";
const USER_INTERFACE = "C:/work/demo/components/user_interface.ddd.json";
const PUMP = "C:/work/demo/components/pump.ddd.json";
const EVENT_LOGGER = "C:/work/demo/subsystems/logging/event_logger.ddd.json";
const TYPES = "C:/work/demo/types.ddd.json";
const DEMO = "C:/work/demo/demo.ddd.json";

const MISMATCH: Finding = {
  file: CONTROLLER,
  check: "definition-mismatch",
  severity: "error",
  message: "Controller states rpm and ×1, SensorHub states % and ×0.5",
  pointer: "component.interface[0].definition.unit",
  line: null,
  column: null,
  notes: [],
  route: { kind: "variable", name: "ValueA" },
};

/** One declaration's part of a key's answer: it may carry the key, as every declaration below
 * does for the keys it lists - `keyRows` reads `offer.carried` positionally against
 * `declarations`. */
function carried(required: boolean): VariableKeyCarried {
  return { allowed: true, required };
}

/** A kind that cannot carry the key at all, for the cell that reads "not on a parameter". */
const NOT_CARRIED: VariableKeyCarried = { allowed: false, required: false };

/** One value a key has among its declarations, as the server's `_in_play` orders them: the
 * producer's first. */
function inPlay(raw: string, components: string[], producer: boolean): VariableKeyValue {
  return { raw, components, producer };
}

/** The eleven datatypes DDD can allocate storage for (`ddd.models.common.Datatype`), in the
 * order the enum declares them - what a `datatype` key's chooser offers. */
const DATATYPES = [
  "boolean",
  "uint8",
  "sint8",
  "uint16",
  "sint16",
  "uint32",
  "sint32",
  "uint64",
  "sint64",
  "float32",
  "float64",
];

/** ValueA as the mockups show it: SensorHub produces %, Controller reads rpm, one finding;
 * Controller's conversion (×1) disagrees with the other two's (×0.5) as well, so a preview
 * carrying the producer's conversion onto it (PREVIEW_CONVERSION) is a real settlement, not a
 * no-op. Besides those two, a datatype, limits and volatile every declaration agrees about. */
export const DISAGREEING: VariableReply = {
  revision: 7,
  name: "ValueA",
  declarations: [
    {
      path: SENSOR_HUB,
      pointer: "component.interface[2].definition",
      component: "SensorHub",
      role: "produces",
      stated: {
        kind: '"measurement"',
        datatype: '"uint8"',
        unit: '"%"',
        conversion: '{"factor": 0.5}',
        limits: '{"min": 0, "max": 100}',
        volatile: "true",
      },
      type: null,
      fixed: {},
    },
    {
      path: CONTROLLER,
      pointer: "component.interface[0].definition",
      component: "Controller",
      role: "reads",
      stated: {
        kind: '"measurement"',
        datatype: '"uint8"',
        unit: '"rpm"',
        conversion: '{"factor": 1}',
        limits: '{"min": 0, "max": 100}',
        volatile: "true",
      },
      type: null,
      fixed: {},
    },
    {
      path: USER_INTERFACE,
      pointer: "component.interface[0].definition",
      component: "UserInterface",
      role: "reads",
      stated: {
        kind: '"measurement"',
        datatype: '"uint8"',
        unit: '"%"',
        conversion: '{"factor": 0.5}',
        limits: '{"min": 0, "max": 100}',
        volatile: "true",
      },
      type: null,
      fixed: {},
    },
  ],
  keys: [
    {
      key: "datatype",
      carried: [carried(true), carried(true), carried(true)],
      values: [inPlay('"uint8"', ["SensorHub", "Controller", "UserInterface"], true)],
      disagrees: false,
      editor: "datatype",
      choices: DATATYPES,
    },
    {
      key: "unit",
      carried: [carried(false), carried(false), carried(false)],
      values: [
        inPlay('"%"', ["SensorHub", "UserInterface"], true),
        inPlay('"rpm"', ["Controller"], false),
      ],
      disagrees: true,
      editor: "unit",
      choices: [],
    },
    {
      key: "conversion",
      carried: [carried(true), carried(true), carried(true)],
      values: [
        inPlay('{"factor": 0.5}', ["SensorHub", "UserInterface"], true),
        inPlay('{"factor": 1}', ["Controller"], false),
      ],
      disagrees: true,
      editor: "none",
      choices: [],
    },
    {
      key: "limits",
      carried: [carried(false), carried(false), carried(false)],
      values: [
        inPlay('{"min": 0, "max": 100}', ["SensorHub", "Controller", "UserInterface"], true),
      ],
      disagrees: false,
      editor: "limits",
      choices: [],
    },
    {
      key: "volatile",
      carried: [carried(true), carried(true), carried(true)],
      values: [inPlay("true", ["SensorHub", "Controller", "UserInterface"], true)],
      disagrees: false,
      editor: "volatile",
      choices: [],
    },
  ],
  findings: [MISMATCH],
};

/** The same declarations settled: Controller reads % and ×0.5 too, and both disagreements are
 * gone. */
export const AGREEING: VariableReply = {
  ...DISAGREEING,
  declarations: DISAGREEING.declarations.map((declaration) =>
    declaration.component === "Controller"
      ? {
          ...declaration,
          stated: { ...declaration.stated, unit: '"%"', conversion: '{"factor": 0.5}' },
        }
      : declaration,
  ),
  keys: DISAGREEING.keys.map((offer) => {
    if (offer.key === "unit") {
      return {
        ...offer,
        values: [inPlay('"%"', ["SensorHub", "Controller", "UserInterface"], true)],
        disagrees: false,
      };
    }
    if (offer.key === "conversion") {
      return {
        ...offer,
        values: [inPlay('{"factor": 0.5}', ["SensorHub", "Controller", "UserInterface"], true)],
        disagrees: false,
      };
    }
    return offer;
  }),
  findings: [],
};

/** ParameterA, the controller's own calibration parameter: declared by Controller alone, `local`,
 * so nothing disagrees - the panel a description is written from (DescriptionOfTheDeclaration). */
export const PARAMETER_A: VariableReply = {
  revision: 7,
  name: "ParameterA",
  declarations: [
    {
      path: CONTROLLER,
      pointer: "component.interface[8].definition",
      component: "Controller",
      role: "local",
      stated: {
        kind: '"parameter"',
        datatype: '"uint16"',
        unit: '"Hz"',
        conversion: '{"factor": 0.25}',
        limits: '{"min": 500, "max": 1500}',
      },
      type: null,
      fixed: {},
    },
  ],
  keys: [
    {
      key: "datatype",
      carried: [carried(true)],
      values: [inPlay('"uint16"', ["Controller"], true)],
      disagrees: false,
      editor: "datatype",
      choices: DATATYPES,
    },
    {
      key: "unit",
      carried: [carried(false)],
      values: [inPlay('"Hz"', ["Controller"], true)],
      disagrees: false,
      editor: "unit",
      choices: [],
    },
  ],
  findings: [],
};

/** ValueA declared by a type that fixes its unit: SensorHub names Speed_t and states no unit. */
export const FIXED_BY_TYPE: VariableReply = {
  revision: 7,
  name: "ValueA",
  declarations: [
    {
      path: SENSOR_HUB,
      pointer: "component.interface[2].definition",
      component: "SensorHub",
      role: "produces",
      stated: { kind: '"measurement"' },
      type: "Speed_t",
      fixed: { unit: '"rpm"' },
    },
  ],
  keys: [
    {
      key: "unit",
      carried: [carried(false)],
      values: [inPlay('"rpm"', ["SensorHub"], true)],
      disagrees: false,
      editor: "unit",
      choices: [],
    },
  ],
  findings: [],
};

/** An axis two components declare: SensorHub's 8 points index EngineSpeed, and Controller's
 * limits disagree with it - for a naming chooser (`input`) and a range (`limits`). */
export const SHAPED: VariableReply = {
  revision: 7,
  name: "Rpm_Axis",
  declarations: [
    {
      path: SENSOR_HUB,
      pointer: "component.interface[3].definition",
      component: "SensorHub",
      role: "produces",
      stated: {
        kind: '"axis"',
        datatype: '"uint16"',
        unit: '"rpm"',
        size: "8",
        input: '"EngineSpeed"',
        limits: '{"min": 0, "max": 8000}',
      },
      type: null,
      fixed: {},
    },
    {
      path: CONTROLLER,
      pointer: "component.interface[1].definition",
      component: "Controller",
      role: "reads",
      stated: {
        kind: '"axis"',
        datatype: '"uint16"',
        unit: '"rpm"',
        size: "8",
        input: '"EngineSpeed"',
        limits: '{"min": 0, "max": 6000}',
      },
      type: null,
      fixed: {},
    },
  ],
  keys: [
    {
      key: "size",
      carried: [carried(true), carried(true)],
      values: [inPlay("8", ["SensorHub", "Controller"], true)],
      disagrees: false,
      editor: "size",
      choices: ["ADC_SAMPLES", "PRESSURE_CELLS"],
    },
    {
      key: "limits",
      carried: [carried(false), carried(false)],
      values: [
        inPlay('{"min": 0, "max": 8000}', ["SensorHub"], true),
        inPlay('{"min": 0, "max": 6000}', ["Controller"], false),
      ],
      disagrees: true,
      editor: "limits",
      choices: [],
    },
    {
      key: "input",
      carried: [carried(false), carried(false)],
      values: [inPlay('"EngineSpeed"', ["SensorHub", "Controller"], true)],
      disagrees: false,
      editor: "name",
      choices: ["EngineSpeed", "OilPressure"],
    },
  ],
  findings: [],
};

/** A range up to the most a uint64 holds, as a file writes it: `JSON.parse` reads the maximum as
 * 18446744073709551616, which no uint64 holds. */
const WIDE_RANGE = '{"min": 0, "max": 18446744073709551615}';

/** Rpm_Axis made a uint64 whose two declarations state WIDE_RANGE: ARangeThePageCannotHold's
 * own fields, the file's digits in Max and the grid's sentence under them. */
export const WIDE_LIMITS: VariableReply = {
  ...SHAPED,
  declarations: SHAPED.declarations.map((declaration) => ({
    ...declaration,
    stated: { ...declaration.stated, datatype: '"uint64"', limits: WIDE_RANGE },
  })),
  keys: SHAPED.keys.map((key) =>
    key.key === "limits"
      ? {
          ...key,
          values: [inPlay(WIDE_RANGE, ["SensorHub", "Controller"], true)],
          disagrees: false,
        }
      : key,
  ),
};

/** SharedName as a measurement SensorHub produces, with dimensions, and as a parameter Pump
 * declares too: the "not on a parameter" cell. */
export const MIXED_KINDS: VariableReply = {
  revision: 7,
  name: "SharedName",
  declarations: [
    {
      path: SENSOR_HUB,
      pointer: "component.interface[5].definition",
      component: "SensorHub",
      role: "produces",
      stated: { kind: '"measurement"', datatype: '"uint8"', unit: '"%"', dimensions: "[4]" },
      type: null,
      fixed: {},
    },
    {
      path: PUMP,
      pointer: "component.interface[1].definition",
      component: "Pump",
      role: "local",
      stated: { kind: '"parameter"', datatype: '"uint8"', unit: '"%"' },
      type: null,
      fixed: {},
    },
  ],
  keys: [
    {
      key: "datatype",
      carried: [carried(true), carried(true)],
      values: [inPlay('"uint8"', ["SensorHub", "Pump"], true)],
      disagrees: false,
      editor: "datatype",
      choices: DATATYPES,
    },
    {
      key: "unit",
      carried: [carried(false), carried(false)],
      values: [inPlay('"%"', ["SensorHub", "Pump"], true)],
      disagrees: false,
      editor: "unit",
      choices: [],
    },
    {
      key: "dimensions",
      carried: [carried(false), NOT_CARRIED],
      values: [inPlay("[4]", ["SensorHub"], true)],
      disagrees: false,
      editor: "none",
      choices: [],
    },
  ],
  findings: [],
};

/** ValueA with a reader of text: SensorHub produces it as a uint16, and Controller reads it as a
 * string - a byte datatype and one dimension of eight - which a uint16 cannot hold. Its datatype,
 * conversion and dimensions disagree, and the plan that settles the producer's datatype on
 * Controller (PREVIEW_UNLOADABLE) is one the loader refuses. */
export const TEXT_READER: VariableReply = {
  revision: 7,
  name: "ValueA",
  declarations: [
    {
      path: SENSOR_HUB,
      pointer: "component.interface[2].definition",
      component: "SensorHub",
      role: "produces",
      stated: {
        kind: '"measurement"',
        datatype: '"uint16"',
        conversion: '{"factor": 0.5}',
        volatile: "true",
      },
      type: null,
      fixed: {},
    },
    {
      path: CONTROLLER,
      pointer: "component.interface[0].definition",
      component: "Controller",
      role: "reads",
      stated: {
        kind: '"measurement"',
        datatype: '"uint8"',
        conversion: '{"kind": "string"}',
        dimensions: "[8]",
        volatile: "true",
      },
      type: null,
      fixed: {},
    },
  ],
  keys: [
    {
      key: "datatype",
      carried: [carried(true), carried(true)],
      values: [inPlay('"uint16"', ["SensorHub"], true), inPlay('"uint8"', ["Controller"], false)],
      disagrees: true,
      editor: "datatype",
      choices: DATATYPES,
    },
    {
      key: "conversion",
      carried: [carried(true), carried(true)],
      values: [
        inPlay('{"factor": 0.5}', ["SensorHub"], true),
        inPlay('{"kind": "string"}', ["Controller"], false),
      ],
      disagrees: true,
      editor: "none",
      choices: [],
    },
    {
      key: "dimensions",
      carried: [carried(false), carried(false)],
      values: [inPlay("[8]", ["Controller"], false)],
      disagrees: true,
      editor: "none",
      choices: [],
    },
    {
      key: "volatile",
      carried: [carried(true), carried(true)],
      values: [inPlay("true", ["SensorHub", "Controller"], true)],
      disagrees: false,
      editor: "volatile",
      choices: [],
    },
  ],
  findings: [],
};

/** A preview that settles ValueA's conversion onto Controller too, beside DISAGREEING's own
 * unit mismatch: the table's "will change" tag, and Show changes, have something to draw. */
export const PREVIEW_CONVERSION: SettleReply = {
  revision: 7,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      operations: [
        {
          op: "set",
          pointer: "component.interface[0].definition.conversion",
          raw: '{"factor": 0.5}',
        },
      ],
      hunks: [
        {
          line: 14,
          before: ['          "conversion": {"factor": 1},'],
          after: ['          "conversion": {"factor": 0.5},'],
        },
      ],
    },
  ],
  unloadable: [],
};

/** A preview that settles Rpm_Axis's limits onto Controller too, resolving SHAPED's own
 * disagreement: the table's "will change" tag, and Show changes, have something to draw. */
export const PREVIEW_LIMITS: SettleReply = {
  revision: 7,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "3c9909afec25354d551dae21590bb26e38d53f2173b8d3dc3eee4c047e7ab1c1",
      operations: [
        {
          op: "set",
          pointer: "component.interface[1].definition.limits",
          raw: '{"min": 0, "max": 8000}',
        },
      ],
      hunks: [
        {
          line: 18,
          before: ['          "limits": {"min": 0, "max": 6000},'],
          after: ['          "limits": {"min": 0, "max": 8000},'],
        },
      ],
    },
  ],
  unloadable: [],
};

/** TEXT_READER's datatype settled on the producer's value, which Controller's string cannot hold:
 * the plan writes it all the same, and says in the server's words that the file would not load. */
export const PREVIEW_UNLOADABLE: SettleReply = {
  revision: 7,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "5f2d6ae7b5c19a3d0e4b8f7a1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d",
      operations: [
        {
          op: "set",
          pointer: "component.interface[0].definition.datatype",
          raw: '"uint16"',
        },
      ],
      hunks: [
        {
          line: 13,
          before: ['          "datatype": "uint8",'],
          after: ['          "datatype": "uint16",'],
        },
      ],
    },
  ],
  unloadable: [
    "the declaration of 'ValueA' in controller.ddd.json would not load with that datatype: a string conversion needs a byte datatype, uint8 or sint8, got 'uint16'",
  ],
};

/** A row of the Units tab, which the variable panel does not read: a unit variables state. */
function row(
  unit: string,
  variables: number,
  description: string | null = null,
  files: string[] = [],
): UnitsReply["units"][number] {
  return { unit, description, files, variables, types: 0, members: 0, findings: 0 };
}

/** A project with no units vocabulary: the picker's "Other units in this project" list. */
export const FREE_UNITS: UnitsReply = {
  revision: 7,
  vocabulary: null,
  used: [
    { unit: "Hz", variables: 4 },
    { unit: "%", variables: 3 },
    { unit: "V", variables: 3 },
    { unit: "degC", variables: 1 },
    { unit: "rpm", variables: 1 },
  ],
  units: [row("%", 3), row("Hz", 4), row("V", 3), row("degC", 1), row("rpm", 1)],
  adoptable: 5,
  adopts: "units.ddd.json",
};

const UNITS_FILE = "C:/work/demo/units.ddd.json";

/** A project's declared vocabulary, described, with how many variables use each. */
export const VOCABULARY: UnitsReply = {
  revision: 7,
  vocabulary: [
    { unit: "rpm", description: "rotational speed, revolutions per minute" },
    { unit: "Nm", description: "torque, newton metre" },
    { unit: "degC", description: "temperature" },
    { unit: "kPa", description: "pressure" },
  ],
  used: [{ unit: "rpm", variables: 1 }],
  units: [
    row("Nm", 0, "torque, newton metre", [UNITS_FILE]),
    row("degC", 0, "temperature", [UNITS_FILE]),
    row("kPa", 0, "pressure", [UNITS_FILE]),
    row("rpm", 1, "rotational speed, revolutions per minute", [UNITS_FILE]),
  ],
  adoptable: null,
  adopts: "units.ddd.json",
};

/** The one-hunk preview of chosen-design.html's "Show changes": controller.ddd.json, line 14. */
export const ONE_FILE: SettleReply = {
  revision: 7,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      operations: [{ op: "set", pointer: "component.interface[0].definition.unit", raw: '"%"' }],
      hunks: [
        { line: 14, before: ['          "unit": "rpm",'], after: ['          "unit": "%",'] },
      ],
    },
  ],
  unloadable: [],
};

/** Every declaration already agrees: nothing to change. */
export const NOTHING: SettleReply = { revision: 7, changes: [], unloadable: [] };

// The Units tab of part 2's mockups (docs/superpowers/specs/2026-09-19-gui-units-project/), whose
// DemoDevice states nine units, two of them outside its vocabulary.

/** RPM, outside the vocabulary: Controller reads EngineSpeed in it and the type Speed_t states
 * it, each with an `unknown-unit` finding. */
export const UNKNOWN_RPM: ProjectUnit = { ...row("RPM", 1), types: 1, findings: 2 };

/** rpm, which the vocabulary lists and describes, stated by two variables. */
export const LISTED_RPM = row("rpm", 2, "rotational speed, revolutions per minute", [UNITS_FILE]);

/** kPa, which the vocabulary lists and nothing states. */
export const UNUSED_KPA = row("kPa", 0, "pressure", [UNITS_FILE]);

/** The mockups' project: its vocabulary, and the nine units it states or lists. */
export const PROJECT_UNITS: UnitsReply = {
  revision: 7,
  vocabulary: [
    { unit: "%", description: "percentage" },
    { unit: "Hz", description: "frequency" },
    { unit: "rpm", description: "rotational speed, revolutions per minute" },
    { unit: "V", description: "voltage" },
    { unit: "degC", description: "temperature" },
    { unit: "ms", description: "time" },
    { unit: "kPa", description: "pressure" },
  ],
  used: [
    { unit: "%", variables: 4 },
    { unit: "Hz", variables: 3 },
    { unit: "V", variables: 2 },
    { unit: "degC", variables: 2 },
    { unit: "rpm", variables: 2 },
    { unit: "RPM", variables: 1 },
    { unit: "ms", variables: 1 },
    { unit: "°C", variables: 1 },
  ],
  units: [
    UNKNOWN_RPM,
    { ...row("°C", 1), findings: 1 },
    row("%", 4, "percentage", [UNITS_FILE]),
    row("Hz", 3, "frequency", [UNITS_FILE]),
    LISTED_RPM,
    row("V", 2, "voltage", [UNITS_FILE]),
    row("degC", 2, "temperature", [UNITS_FILE]),
    row("ms", 1, "time", [UNITS_FILE]),
    UNUSED_KPA,
  ],
  adoptable: null,
  adopts: "units.ddd.json",
};

/** The same project before it had a units file: its eight units in use, none of them checked. */
export const UNADOPTED_UNITS: UnitsReply = {
  revision: 7,
  vocabulary: null,
  used: PROJECT_UNITS.used,
  units: PROJECT_UNITS.units
    .filter((unit) => unit !== UNUSED_KPA)
    .map((unit) => ({ ...unit, description: null, files: [], findings: 0 })),
  adoptable: 8,
  adopts: "units.ddd.json",
};

/** The same project with a units file that declares nothing - what taking the last unit nothing
 * states out of its vocabulary leaves. The file opts the project in all the same, so each of its
 * eight units in use is outside the vocabulary with an `unknown-unit` at every place stating it,
 * and adopting is offered: it would fill that file (FILLING) rather than write a second. */
export const EMPTIED_UNITS: UnitsReply = {
  ...UNADOPTED_UNITS,
  vocabulary: [],
  units: UNADOPTED_UNITS.units.map((unit) => ({
    ...unit,
    findings: unit.variables + unit.types + unit.members,
  })),
};

const UNKNOWN: Finding = {
  file: CONTROLLER,
  check: "unknown-unit",
  severity: "error",
  message: "'RPM' is not a unit this project declares - did you mean 'rpm'?",
  pointer: "component.interface[3].definition.unit",
  line: null,
  column: null,
  notes: [],
  route: { kind: "unit", name: "RPM" },
};

/** RPM's panel: where it is stated, and its finding, filed at each place. */
export const UNKNOWN_RPM_PANEL: UnitReply = {
  revision: 7,
  unit: "RPM",
  description: null,
  entries: [],
  sites: [
    {
      path: CONTROLLER,
      pointer: "component.interface[3].definition.unit",
      kind: "variable",
      name: "EngineSpeed",
      component: "Controller",
      role: "reads",
    },
    {
      path: TYPES,
      pointer: "types[0].unit",
      kind: "type",
      name: "Speed_t",
      component: null,
      role: null,
    },
  ],
  findings: [UNKNOWN, { ...UNKNOWN, file: TYPES, pointer: "types[0].unit" }],
};

/** rpm's panel: its vocabulary entry, and the two variables stating it. */
export const LISTED_RPM_PANEL: UnitReply = {
  revision: 7,
  unit: "rpm",
  description: "rotational speed, revolutions per minute",
  entries: [{ file: UNITS_FILE, pointer: "units[2]" }],
  sites: [
    {
      path: SENSOR_HUB,
      pointer: "component.interface[4].definition.unit",
      kind: "variable",
      name: "EngineSpeed",
      component: "SensorHub",
      role: "produces",
    },
    {
      path: PUMP,
      pointer: "component.interface[0].definition.unit",
      kind: "variable",
      name: "PumpSpeed",
      component: "Pump",
      role: "local",
    },
  ],
  findings: [],
};

/** kPa's panel: its vocabulary entry, and nothing stating it. */
export const UNUSED_KPA_PANEL: UnitReply = {
  revision: 7,
  unit: "kPa",
  description: "pressure",
  entries: [{ file: UNITS_FILE, pointer: "units[6]" }],
  sites: [],
  findings: [],
};

/** RPM renamed onto rpm, which the vocabulary lists: the two spellings merge (merge.png). */
export const MERGE: PlanReply = {
  revision: 7,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "5e443ce41f14ce2c5cf6062cad6f583092f065e4901791ae8b63f8667f4bf78d",
      operations: [{ op: "set", pointer: "component.interface[3].definition.unit", raw: '"rpm"' }],
      hunks: [
        { line: 14, before: ['          "unit": "RPM",'], after: ['          "unit": "rpm",'] },
      ],
    },
    {
      file: TYPES,
      fingerprint: "cee6509cdb23a7a9d4daa23fa12f36312dc95ce558a20d8c74c93129bf8ac904",
      operations: [{ op: "set", pointer: "types[0].unit", raw: '"rpm"' }],
      hunks: [{ line: 6, before: ['      "unit": "RPM",'], after: ['      "unit": "rpm",'] }],
    },
  ],
};

/** rpm described anew: its entry in units.ddd.json. */
export const DESCRIPTION: PlanReply = {
  revision: 7,
  changes: [
    {
      file: UNITS_FILE,
      fingerprint: "f4dfde5af01af4f851acf7769078368fe5c90e74482b08df28b52451d7529d04",
      operations: [{ op: "set", pointer: "units[2].description", raw: '"revolutions per minute"' }],
      hunks: [
        {
          line: 6,
          before: [
            '    { "unit": "rpm", "description": "rotational speed, revolutions per minute" },',
          ],
          after: ['    { "unit": "rpm", "description": "revolutions per minute" },'],
        },
      ],
    },
  ],
};

/** RPM added to units.ddd.json, in the form its entries take. */
export const ADDITION: PlanReply = {
  revision: 7,
  changes: [
    {
      file: UNITS_FILE,
      fingerprint: "f4dfde5af01af4f851acf7769078368fe5c90e74482b08df28b52451d7529d04",
      operations: [
        { op: "insert", pointer: "units[7]", raw: '{"unit": "RPM", "description": ""}' },
      ],
      hunks: [
        {
          line: 10,
          before: ['    { "unit": "kPa", "description": "pressure" }'],
          after: [
            '    { "unit": "kPa", "description": "pressure" },',
            '    {"unit": "RPM", "description": ""}',
          ],
        },
      ],
    },
  ],
};

/** kPa taken out of units.ddd.json, with the comma before it. */
export const REMOVAL: PlanReply = {
  revision: 7,
  changes: [
    {
      file: UNITS_FILE,
      fingerprint: "f4dfde5af01af4f851acf7769078368fe5c90e74482b08df28b52451d7529d04",
      operations: [{ op: "remove", pointer: "units[6]", raw: null }],
      hunks: [
        {
          line: 9,
          before: [
            '    { "unit": "ms", "description": "time" },',
            '    { "unit": "kPa", "description": "pressure" }',
          ],
          after: ['    { "unit": "ms", "description": "time" }'],
        },
      ],
    },
  ],
};

/** The units file adoption writes for the project's eight units, line by line. */
const ADOPTED = [
  "{",
  '  "units": [',
  '    {"unit": "%", "description": ""},',
  '    {"unit": "Hz", "description": ""},',
  '    {"unit": "RPM", "description": ""},',
  '    {"unit": "V", "description": ""},',
  '    {"unit": "degC", "description": ""},',
  '    {"unit": "ms", "description": ""},',
  '    {"unit": "rpm", "description": ""},',
  '    {"unit": "°C", "description": ""}',
  "  ]",
  "}",
];

/** Adoption: the project description includes units.ddd.json, which is new (adopt.png). */
export const ADOPTION: PlanReply = {
  revision: 7,
  changes: [
    {
      file: DEMO,
      fingerprint: "c333b9667097f729ecfdadeb89b200663a6783290e4e2e65004cd74b4570a5c0",
      operations: [{ op: "insert", pointer: "project.includes[2]", raw: '"units.ddd.json"' }],
      hunks: [
        {
          line: 7,
          before: ['      "subsystems/logging/logging.ddd.json"'],
          after: ['      "subsystems/logging/logging.ddd.json",', '      "units.ddd.json"'],
        },
      ],
    },
    {
      file: UNITS_FILE,
      fingerprint: null,
      operations: [{ op: "set", pointer: "", raw: ADOPTED.join("\n") }],
      hunks: [{ line: 1, before: [], after: ADOPTED }],
    },
  ],
};

/** The eight units in use, in the order adopting lists them: sorted by code point, as the server
 * sorts them. */
const FILLED_UNITS = ["%", "Hz", "RPM", "V", "degC", "ms", "rpm", "°C"];

/** Adopting into EMPTIED_UNITS' file: the units in use inserted into its empty list - one file
 * changed, the project description and its `includes` untouched. The hunk is the one the server
 * answers for that file, `"$schema"` on its second line and `"units": []` on its third, laid out
 * by the edit engine's own insertions. */
export const FILLING: PlanReply = {
  revision: 7,
  changes: [
    {
      file: UNITS_FILE,
      fingerprint: "08c7a71c4c8c84aaa5baccebfa4b8352686c358503d583fd33a3712796b844a1",
      operations: FILLED_UNITS.map((unit, index) => ({
        op: "insert",
        pointer: `units[${index}]`,
        raw: `{"unit": ${JSON.stringify(unit)}, "description": ""}`,
      })),
      hunks: [
        {
          line: 3,
          before: ['  "units": []'],
          after: [
            '  "units": [',
            ...FILLED_UNITS.map(
              (unit, index) =>
                `    { "unit": ${JSON.stringify(unit)}, "description": "" }` +
                (index < FILLED_UNITS.length - 1 ? "," : ""),
            ),
            "  ]",
          ],
        },
      ],
    },
  ],
};

// The Findings tab (spec 5.1, 5.2): one finding of each severity, one leading to a variable, one
// to a unit, one to a component, and one leading nowhere because its file did not load.

/** SensorHub's ValueA, the one declaration with no id: leads to its variable's panel, and is the
 * finding `ID_FIX` carries a fix for. `missing-id`'s own default is info
 * (`src/ddd/diagnostics.py`). */
export const MISSING_ID: Finding = {
  file: SENSOR_HUB,
  check: "missing-id",
  severity: "info",
  message:
    "'ValueA' has no 'id', so a later delivery that renames it reports a removal and an " +
    "unrelated addition; 'ddd id --assign' writes one",
  pointer: "component.interface[2].definition.name",
  line: null,
  column: null,
  notes: [],
  route: { kind: "variable", name: "ValueA" },
};

/** RPM, where Controller's EngineSpeed states it: leads to its unit's panel, which is where
 * every other place stating it is listed - the check files one finding per place rather than
 * noting the others here (`_check_units` in `src/ddd/analysis.py`). `unknown-unit`'s own default
 * is error, and it is the one check whose route is ever a unit's (`src/ddd/finding_routes.py`'s
 * `UNIT_CHECKS`). */
export const UNKNOWN_RPM_FINDING: Finding = {
  file: CONTROLLER,
  check: "unknown-unit",
  severity: "error",
  message: "'RPM' is not a unit this project declares - did you mean 'rpm'?",
  pointer: "component.interface[3].definition.unit",
  line: null,
  column: null,
  notes: [],
  route: { kind: "unit", name: "RPM" },
};

/** UserInterface measuring in a raster no file of the project declares: filed on the component
 * itself rather than inside a declaration, at `component.raster` - the second of the two shapes a
 * raster is named at. It leads to the raster, not to the component it was filed on:
 * `RASTER_CHECKS` holds `unknown-raster`, and its arm in `src/ddd/finding_routes.py` reads the
 * name at whichever of the two pointers it was given and routes there, exactly as
 * `unknown-constant` does. `unknown-raster`'s own default is error.
 *
 * The name travels whether or not a file declares it, which is the point of the route rather than
 * a flaw in it: `SharedPage` asks `isDeclared` of the table it already has, finds nothing, and
 * opens the add form pre-filled with `20ms` - the very declaration ADD_RASTER below previews.
 *
 * This route read `{ kind: "component", name: null }` until this part's last task, which was true
 * when it was written and stopped being true when `RASTER_CHECKS` landed: the Findings tab's
 * stories were depicting a route the server could no longer answer. */
export const UNKNOWN_RASTER: Finding = {
  file: USER_INTERFACE,
  check: "unknown-raster",
  severity: "error",
  message:
    "component 'UserInterface' measures in '20ms', which is not a raster any file of this " +
    "project declares - did you mean '10ms'?",
  pointer: "component.raster",
  line: null,
  column: null,
  notes: [],
  route: { kind: "raster", name: "20ms" },
};

/** Controller and SensorHub presenting ValueB differently in the a2l: the producer's value wins,
 * and the finding is filed on the declaration that disagrees with it, with a note naming the one
 * it was compared against. `storage-mismatch`'s own default is warning, and it compares the a2l
 * keys alone (`_STORAGE_FIELDS` in `src/ddd/analysis.py`). */
export const STORAGE_MISMATCH: Finding = {
  file: CONTROLLER,
  check: "storage-mismatch",
  severity: "warning",
  message:
    "'ValueB': component 'Controller' specifies a different a2l format than 'SensorHub' " +
    "(a2l format: '%6.2' != '%6.3'); the value of 'SensorHub' is used",
  pointer: "component.interface[1].definition",
  line: null,
  column: null,
  notes: [
    {
      message: "reference declaration",
      file: SENSOR_HUB,
      pointer: "component.interface[1].definition",
    },
  ],
  route: { kind: "variable", name: "ValueB" },
};

/** Pump's file, which has no component name at all: a `schema` error is one of the four checks
 * that mean a file did not load (`ddd.lsp.navigation.LOAD_CHECKS`), so the analysis read no
 * document for the pointer to describe and the finding leads nowhere - the row says so instead
 * of leading nowhere silently. The file's own entry says as much: `loaded: false`, and no name,
 * since the key that names it is the one it is missing. */
export const DID_NOT_LOAD: Finding = {
  file: PUMP,
  check: "schema",
  severity: "error",
  message: "Field required",
  pointer: "component.name",
  line: null,
  column: null,
  notes: [],
  route: null,
};

/** The same file saved half-written, as an editor saves it while it is typed into: the loader
 * files `json-syntax` on it at the line and column the parser stopped, and no pointer, there
 * being no document to point into. */
export const HALF_WRITTEN: Finding = {
  file: PUMP,
  check: "json-syntax",
  severity: "error",
  message: "Expecting ',' delimiter",
  pointer: "",
  line: 15,
  column: 56,
  notes: [],
  route: null,
};

/** The project of spec 6's screenshots: every severity, every route a finding can lead to, and
 * one whose file did not load - pump.ddd.json, still listed as the analysis last read it. Its
 * findings, in the revision's own order, which is by file: controller's `unknown-unit` (error)
 * and `storage-mismatch` (warning), pump's `schema` (error), sensor_hub's `missing-id` (info),
 * and user_interface's `unknown-raster` (error) - each check's own default severity,
 * `src/ddd/diagnostics.py`. The state counts them; `PROJECT_FINDINGS_PAGE` lists them. Each is
 * listed on its own file alone - the copy of `storage-mismatch` the analysis also files on
 * SensorHub, the side its note names, is left out - so each row is a statement of its own. */
export const PROJECT_FINDINGS: State = {
  revision: 7,
  version: 14,
  project: DEMO,
  files: [
    {
      path: CONTROLLER,
      kind: "component",
      name: "Controller",
      loaded: true,
      fingerprint: "a",
      findings: { error: 1, warning: 1, info: 0 },
    },
    {
      path: PUMP,
      kind: "component",
      name: null,
      loaded: false,
      fingerprint: "b",
      findings: { error: 1, warning: 0, info: 0 },
    },
    {
      path: SENSOR_HUB,
      kind: "component",
      name: "SensorHub",
      loaded: true,
      fingerprint: "c",
      findings: { error: 0, warning: 0, info: 1 },
    },
    {
      path: USER_INTERFACE,
      kind: "component",
      name: "UserInterface",
      loaded: true,
      fingerprint: "d",
      findings: { error: 1, warning: 0, info: 0 },
    },
  ],
  counts: { error: 3, warning: 1, info: 1 },
  statements: { error: 3, warning: 1, info: 1 },
  failed: null,
  refused: [],
  undoable: null,
  analysing: false,
  edits: 0,
};

/** A finding as `GET /api/findings` lists it, its key made as the server makes one: its file,
 * severity, check, place and words, and which repeat of those it is, as a compact json array
 * (`ddd.gui.derived.key_of`). */
function listed(finding: Finding, repeat = 0): ListedFinding {
  const { file, severity, check, pointer, message } = finding;
  return { ...finding, key: JSON.stringify([file, severity, check, pointer, message, repeat]) };
}

/** PROJECT_FINDINGS' findings as `GET /api/findings` answers them, all on one page: worst first,
 * and within a severity in the revision's order - the three errors by file, then the warning,
 * then the note. */
export const PROJECT_FINDINGS_PAGE: FindingsReply = {
  revision: 7,
  total: 5,
  offset: 0,
  findings: [UNKNOWN_RPM_FINDING, DID_NOT_LOAD, UNKNOWN_RASTER, STORAGE_MISMATCH, MISSING_ID].map(
    (finding) => listed(finding),
  ),
};

/** A second rasters file the project includes, whose only raster - nothing sampled on it - was
 * taken out from the Shared files tab: what is left declares nothing, loads, and is reported. */
const BENCH = "C:/work/demo/bench.ddd.json";

/** `empty-vocabulary` on that file, filed at `rasters` - its own list, which is still there,
 * empty. Until part 16 it led nowhere, the finding being about the whole file rather than about a
 * place the file had moved on from; `routeOf`'s own `file` arm now sends it to that file's own row
 * on the Files tab instead (`ddd.finding_routes.FILE_CHECKS`). The check's own default is info
 * (`src/ddd/diagnostics.py`). */
export const EMPTY_RASTERS: Finding = {
  file: BENCH,
  check: "empty-vocabulary",
  severity: "info",
  message: "rasters file 'bench.ddd.json' declares no raster",
  pointer: "rasters",
  line: null,
  column: null,
  notes: [],
  route: { kind: "file", name: BENCH },
};

/** PROJECT_FINDINGS with bench.ddd.json among its files - a rasters file that loaded, with one
 * info - first, since `GET /api/state` sorts its files by path, and that info counted with the
 * rest. */
export const EMPTIED_FINDINGS: State = {
  ...PROJECT_FINDINGS,
  files: [
    {
      path: BENCH,
      kind: "rasters",
      name: null,
      loaded: true,
      fingerprint: "e",
      findings: { error: 0, warning: 0, info: 1 },
    },
    ...PROJECT_FINDINGS.files,
  ],
  counts: { error: 3, warning: 1, info: 2 },
  statements: { error: 3, warning: 1, info: 2 },
};

/** A `missing-id` finding's one fix, its identity, previewed onto SensorHub's ValueA. */
export const ID_FIX: FixReply = {
  revision: 7,
  fixes: [
    {
      title: "Give 'ValueA' an id",
      changes: [
        {
          file: SENSOR_HUB,
          fingerprint: "c",
          operations: [
            { op: "set", pointer: "component.interface[2].definition.id", raw: '"rbdtf7g2eey1"' },
          ],
          hunks: [
            {
              line: 13,
              before: ['          "name": "ValueA",'],
              after: ['          "name": "ValueA",', '          "id": "rbdtf7g2eey1",'],
            },
          ],
        },
      ],
    },
  ],
};

/** UserInterface's ValueE disagreeing with Controller, the variable's one producer, on both its
 * datatype and its unit - two keys to fix, each its own button (`ddd.finding_fixes._reconciled`).
 * Filed on the whole definition, with the producer's declaration noted as the reference, exactly
 * as a real `definition-mismatch` is (`ddd.analysis._compare`).
 *
 * `examples/demo` grounds every coordinate a reference screenshot prints as literal text: read
 * from the shipped files rather than invented. ValueE is UserInterface's first interface entry
 * (`component.interface[0].definition`, `user_interface.ddd.json:10`) and Controller's third,
 * where it is the one declaration with `"scope": "output"`
 * (`component.interface[2].definition`, `controller.ddd.json:36`) - the variable's real, single
 * producer. Only the disagreement itself is invented: both files really state `datatype:
 * "uint16"` and `unit: "Hz"`, agreeing with Controller. */
export const DEFINITION_MISMATCH: Finding = {
  file: USER_INTERFACE,
  check: "definition-mismatch",
  severity: "error",
  message:
    "'ValueE' is declared differently by component 'UserInterface' than by 'Controller' " +
    "(datatype: uint8 != uint16, unit: 'kHz' != 'Hz')",
  pointer: "component.interface[0].definition",
  line: null,
  column: null,
  notes: [
    {
      message: "reference declaration",
      file: CONTROLLER,
      pointer: "component.interface[2].definition",
    },
  ],
  route: { kind: "variable", name: "ValueE" },
};

/** The two fixes `DEFINITION_MISMATCH` carries, offered in the order UserInterface's own
 * declaration writes the keys: datatype, then unit (`reconciliations`' `wanted`).
 *
 * ValueE's real second reader is EventLogger (`examples/demo/subsystems/logging/
 * event_logger.ddd.json`), not SensorHub, which has no ValueE declaration at all - confirmed by
 * `grep -n ValueE examples/demo/components/*.ddd.json examples/demo/subsystems/logging/
 * *.ddd.json`. EventLogger's ValueE is its own first interface entry
 * (`component.interface[0].definition`, `event_logger.ddd.json:10`), stating the producer's own
 * datatype (`uint16`, real, line 13) but - fictionally, the disagreement this story exists to
 * show - the wrong unit. Taking the datatype therefore reaches UserInterface alone; taking the
 * unit reaches both files that still say `kHz`, in `operations_for`'s own path-sorted order
 * (`components/...` before `subsystems/...`) - a consumer's fix widened to every declaration of
 * the variable, not left at the one the finding is filed on (`_across`). */
export const DEFINITION_MISMATCH_FIX: FixReply = {
  revision: 7,
  fixes: [
    {
      title: "Use the datatype declared in controller (the code of the readers is not touched)",
      changes: [
        {
          file: USER_INTERFACE,
          fingerprint: "d",
          operations: [
            { op: "set", pointer: "component.interface[0].definition.datatype", raw: '"uint16"' },
          ],
          hunks: [
            {
              line: 13,
              before: ['          "datatype": "uint8",'],
              after: ['          "datatype": "uint16",'],
            },
          ],
        },
      ],
    },
    {
      title: "Use the unit declared in controller (the code of the readers is not touched)",
      changes: [
        {
          file: USER_INTERFACE,
          fingerprint: "d",
          operations: [
            { op: "set", pointer: "component.interface[0].definition.unit", raw: '"Hz"' },
          ],
          hunks: [
            {
              line: 14,
              before: ['          "unit": "kHz",'],
              after: ['          "unit": "Hz",'],
            },
          ],
        },
        {
          file: EVENT_LOGGER,
          fingerprint: "e",
          operations: [
            { op: "set", pointer: "component.interface[0].definition.unit", raw: '"Hz"' },
          ],
          hunks: [
            {
              line: 14,
              before: ['          "unit": "kHz",'],
              after: ['          "unit": "Hz",'],
            },
          ],
        },
      ],
    },
  ],
};

/** UserInterface's ValueF disagreeing with Controller on `kind` alone - the one of the three
 * reasons a `definition-mismatch` carries no fix that a reader can actually see in the panel:
 * `kind` is absent from `PROPAGATED_KEYS` (`ddd.lsp.edits`), so `reconciliations` never
 * considers it as a candidate key and no chooser can settle it either. Confirmed by running the
 * real pipeline rather than predicting it: a two-component project stating `ValueF` as
 * `"measurement"` in one and `"parameter"` in the other files exactly one `definition-mismatch`,
 * message `"'ValueF' is declared differently by component 'UserInterface' than by 'Controller'
 * (kind: parameter != measurement)"`, and `ddd.finding_fixes.fixes_for("definition-mismatch",
 * ...)` on it answers `()`.
 *
 * Grounded the same way as `DEFINITION_MISMATCH`: ValueF is Controller's fourth interface entry,
 * its second with `"scope": "output"` (`component.interface[3].definition`,
 * `controller.ddd.json:51`), and UserInterface's second (`component.interface[1].definition`,
 * `user_interface.ddd.json:29`). Both really state `kind: "measurement"`; only UserInterface's
 * is fictionally `"parameter"` here, the disagreement this story exists to show. Distinct from
 * `DEFINITION_MISMATCH`'s ValueE so the two stories never read as two contradictory findings
 * about one variable. */
export const KIND_MISMATCH: Finding = {
  file: USER_INTERFACE,
  check: "definition-mismatch",
  severity: "error",
  message:
    "'ValueF' is declared differently by component 'UserInterface' than by 'Controller' " +
    "(kind: parameter != measurement)",
  pointer: "component.interface[1].definition",
  line: null,
  column: null,
  notes: [
    {
      message: "reference declaration",
      file: CONTROLLER,
      pointer: "component.interface[3].definition",
    },
  ],
  route: { kind: "variable", name: "ValueF" },
};

/** A project with nothing to report. */
export const NO_FINDINGS: State = {
  revision: 7,
  version: 14,
  project: DEMO,
  files: [
    {
      path: CONTROLLER,
      kind: "component",
      name: "Controller",
      loaded: true,
      fingerprint: "a",
      findings: { error: 0, warning: 0, info: 0 },
    },
    {
      path: SENSOR_HUB,
      kind: "component",
      name: "SensorHub",
      loaded: true,
      fingerprint: "c",
      findings: { error: 0, warning: 0, info: 0 },
    },
  ],
  counts: { error: 0, warning: 0, info: 0 },
  statements: { error: 0, warning: 0, info: 0 },
  failed: null,
  refused: [],
  undoable: null,
  analysing: false,
  edits: 0,
};

/** How many findings a long table has: those of the project `tools/generate_project.py` writes for
 * 4,000 declarations in its many shape with half its input slots unread
 * (`generate(directory, 4000, "many", unread=0.5)`): 133 components, the first five of 32
 * declarations and the rest of 30, and 2,000 `unused-output` warnings, its only findings. */
export const LONG_TOTAL = 2000;

/** That project's findings, the first `count` of them as `GET /api/findings` answers them, its file
 * paths spelled as these fixtures spell paths. The generator numbers the project's outputs from 0
 * across its components, each component's own `_O` outputs first in its interface, then one entry
 * per input slot, numbered the same way: an odd-numbered slot is written as an output `_X` that
 * nobody reads, and an even-numbered one reads an even-numbered output - so every odd-numbered
 * `_O` output is read by nobody either. In each component's file, its unread `_O` outputs, then its
 * `_X` ones; and the files in order. Checked against a run of the generator: the first hundred are
 * the hundred that run's first page answered. */
function longFindings(count: number): ListedFinding[] {
  const found: ListedFinding[] = [];
  let numbered = 0;
  for (let component = 0; found.length < count; component += 1) {
    const half = component < 5 ? 16 : 15;
    const name = `C${String(component).padStart(5, "0")}`;
    const unread: [number, string][] = [];
    for (let at = 0; at < half; at += 1) {
      if ((numbered + at) % 2 === 1) unread.push([at, `${name}_O${String(at).padStart(4, "0")}`]);
    }
    for (let slot = 0; slot < half; slot += 1) {
      if ((numbered + slot) % 2 === 1) {
        unread.push([half + slot, `${name}_X${String(slot).padStart(4, "0")}`]);
      }
    }
    for (const [at, output] of unread.slice(0, count - found.length)) {
      found.push(
        listed({
          file: `C:/work/heavy/components/${name.toLowerCase()}.ddd.json`,
          check: "unused-output",
          severity: "warning",
          message: `'${output}' is written by component '${name}' but read by nobody`,
          pointer: `component.interface[${at}]`,
          line: null,
          column: null,
          notes: [],
          route: { kind: "variable", name: output },
        }),
      );
    }
    numbered += half;
  }
  return found;
}

/** The first page of a long table's findings: that project's first hundred, at its first
 * revision. */
export const LONG_FIRST_PAGE: FindingsReply = {
  revision: 1,
  total: LONG_TOTAL,
  offset: 0,
  findings: longFindings(100),
};

/** What `GET /api/undo` answers for an adoption: the project description put back a line, and
 * the units file that edit created taken away again - the two shapes a change of an undo has. */
export const UNDO_ADOPTION: UndoPreview = {
  revision: 7,
  at: 3,
  label: "the vocabulary adopted",
  changes: [
    {
      file: DEMO,
      gone: false,
      hunks: [
        {
          line: 6,
          before: ['      "components/pump.ddd.json",', '      "units.ddd.json"'],
          after: ['      "components/pump.ddd.json"'],
        },
      ],
    },
    {
      file: "C:/work/demo/units.ddd.json",
      gone: true,
      hunks: [
        {
          line: 1,
          before: ["{", '  "units": [', '    { "unit": "rpm", "description": "" }', "  ]", "}"],
          after: [],
        },
      ],
    },
  ],
};

/** The edit under the adoption on the stack: ValueA's unit settled in Controller's file, which the
 * strip offers once the adoption has left the stack. */
export const UNDO_UNIT: UndoPreview = {
  revision: 7,
  at: 2,
  label: "the unit of ValueA",
  changes: [
    {
      file: "C:/work/demo/components/controller.ddd.json",
      gone: false,
      hunks: [
        { line: 12, before: ['          "unit": "%",'], after: ['          "unit": "rpm",'] },
      ],
    },
  ],
};

/** Types modelled on examples/structures, as GET /api/types answers them - not transcribed from
 * it: SensorCal_t's `uses: 0` here (the real example names it once) gives the table's zero-count
 * blank-cell case a row to draw. */
export const PROJECT_TYPES: TypesReply = {
  revision: 7,
  types: [
    {
      name: "DriverStatus_t",
      kind: "external",
      description: "The raw state of the vendor's sensor driver",
      uses: 1,
      findings: 0,
    },
    {
      name: "Sample_t",
      kind: "struct",
      description: "One reading and the instant it was taken",
      uses: 1,
      findings: 0,
    },
    {
      name: "SensorCal_t",
      kind: "struct",
      description: "What one sensor exposes to the calibration tool",
      uses: 0,
      findings: 0,
    },
    {
      name: "Sensor_t",
      kind: "struct",
      description: "Everything one sensor measures",
      uses: 2,
      findings: 0,
    },
    {
      name: "Status_t",
      kind: "struct",
      description: "Flags packed into one word, as c bitfields",
      uses: 1,
      findings: 1,
    },
    {
      name: "Temperature_t",
      kind: "scalar",
      description: "A temperature as every component of this project agrees to see it",
      uses: 3,
      findings: 0,
    },
  ],
};

/** A project that declares none, for the story that says so. */
export const NO_TYPES: TypesReply = { revision: 7, types: [] };

// One type's own panel (spec 5.2), modelled on examples/structures/types.ddd.json - not
// transcribed from it, as PROJECT_TYPES already is not: the same six types, the same names and
// descriptions, Sensor_t's two components renamed to this file's own Windows-style paths.

/** Sensor_t is declared by two components: Sensing produces Inlet, Monitoring reads it - the
 * "Where it is used" table's two rows sharing one name, told apart by component and role. */
const SENSING = "C:/work/demo/components/sensing.ddd.json";
const MONITORING = "C:/work/demo/components/monitoring.ddd.json";

/** Temperature_t: its four keys, each an `offer_for` offer - one carried, at most one value,
 * `components: []` and `producer: false` since a type states a key itself, nothing "carries" it
 * the way a declaration does. Used three times, each a structure member, never as a variable. */
export const SCALAR_TYPE: TypeReply = {
  revision: 7,
  name: "Temperature_t",
  kind: "scalar",
  file: TYPES,
  pointer: "types[0]",
  description: "A temperature as every component of this project agrees to see it",
  header: null,
  keys: [
    {
      key: "datatype",
      carried: [carried(true)],
      values: [inPlay('"uint16"', [], false)],
      disagrees: false,
      editor: "datatype",
      choices: DATATYPES,
    },
    {
      key: "unit",
      carried: [carried(false)],
      values: [inPlay('"degC"', [], false)],
      disagrees: false,
      editor: "unit",
      choices: [],
    },
    {
      key: "conversion",
      carried: [carried(true)],
      values: [inPlay('{"factor": 0.1, "offset": -40}', [], false)],
      disagrees: false,
      editor: "none",
      choices: [],
    },
    {
      key: "limits",
      carried: [carried(false)],
      values: [inPlay('{"min": -40, "max": 150}', [], false)],
      disagrees: false,
      editor: "limits",
      choices: [],
    },
  ],
  uses: [
    {
      path: TYPES,
      pointer: "types[2].members[0].typename",
      kind: "member",
      name: "Sample_t.value",
      component: null,
      role: null,
    },
    {
      path: TYPES,
      pointer: "types[4].members[3].typename",
      kind: "member",
      name: "Sensor_t.history",
      component: null,
      role: null,
    },
    {
      path: TYPES,
      pointer: "types[5].members[0].typename",
      kind: "member",
      name: "SensorCal_t.warnLimit",
      component: null,
      role: null,
    },
  ],
  members: [],
  findings: [],
};

/** Mask_t, a uint64 bit mask stating WIDE_RANGE, the whole range a uint64 holds, read as it is
 * stored and in no unit, and named by one variable: ALimitThePageCannotHold's own fields and
 * sentence, which this panel's chooser shows as the variable panel's does. */
export const MASK_TYPE: TypeReply = {
  revision: 7,
  name: "Mask_t",
  kind: "scalar",
  file: TYPES,
  pointer: "types[6]",
  description: "A fault mask, one bit for each fault a sensor reports",
  header: null,
  keys: [
    {
      key: "datatype",
      carried: [carried(true)],
      values: [inPlay('"uint64"', [], false)],
      disagrees: false,
      editor: "datatype",
      choices: DATATYPES,
    },
    {
      key: "unit",
      carried: [carried(false)],
      values: [],
      disagrees: false,
      editor: "unit",
      choices: [],
    },
    {
      key: "conversion",
      carried: [carried(true)],
      values: [inPlay('{"kind": "identity"}', [], false)],
      disagrees: false,
      editor: "none",
      choices: [],
    },
    {
      key: "limits",
      carried: [carried(false)],
      values: [inPlay(WIDE_RANGE, [], false)],
      disagrees: false,
      editor: "limits",
      choices: [],
    },
  ],
  uses: [
    {
      path: SENSING,
      pointer: "component.interface[3].definition.typename",
      kind: "variable",
      name: "FaultMask",
      component: "Sensing",
      role: "produces",
    },
  ],
  members: [],
  findings: [],
};

/** Sensor_t filed as the second of two types sharing its name - Sensing's own inline types list,
 * left over from before types.ddd.json existed, still declares one too. The panel's Findings
 * section (part 4) needs a type carrying a real finding to be drawn at all; the table's own
 * fixture already counts one against Status_t (`PROJECT_TYPES`), so a structure carrying one
 * here is the same story told in full. */
const DUPLICATE_SENSOR: Finding = {
  file: TYPES,
  check: "duplicate-type",
  severity: "error",
  message: "type 'Sensor_t' is already declared",
  pointer: "types[4]",
  line: null,
  column: null,
  notes: [{ message: "first declared here", file: SENSING, pointer: "component.types[0]" }],
  route: { kind: "type", name: "Sensor_t" },
};

/** Sensor_t: no keys - a structure fixes nothing a chooser edits - four members, the last with
 * dimensions, the two declarations naming it, produced by Sensing and read by Monitoring, and
 * one finding. */
export const STRUCT_TYPE: TypeReply = {
  revision: 7,
  name: "Sensor_t",
  kind: "struct",
  file: TYPES,
  pointer: "types[4]",
  description: "Everything one sensor measures",
  header: null,
  keys: [],
  uses: [
    {
      path: SENSING,
      pointer: "component.interface[1].definition.typename",
      kind: "variable",
      name: "Inlet",
      component: "Sensing",
      role: "produces",
    },
    {
      path: MONITORING,
      pointer: "component.interface[0].definition.typename",
      kind: "variable",
      name: "Inlet",
      component: "Monitoring",
      role: "reads",
    },
  ],
  members: [
    {
      name: "latest",
      member: "value",
      typename: "Sample_t",
      datatype: null,
      unit: null,
      bits: null,
      dimensions: [],
    },
    {
      name: "status",
      member: "value",
      typename: "Status_t",
      datatype: null,
      unit: null,
      bits: null,
      dimensions: [],
    },
    {
      name: "driver",
      member: "value",
      typename: "DriverStatus_t",
      datatype: null,
      unit: null,
      bits: null,
      dimensions: [],
    },
    {
      name: "history",
      member: "value",
      typename: "Temperature_t",
      datatype: null,
      unit: null,
      bits: null,
      dimensions: ["8"],
    },
  ],
  findings: [DUPLICATE_SENSOR],
};

/** DriverStatus_t: an external type's own header, and its one use - Sensor_t's driver member. */
export const EXTERNAL_TYPE: TypeReply = {
  revision: 7,
  name: "DriverStatus_t",
  kind: "external",
  file: TYPES,
  pointer: "types[1]",
  description: "The raw state of the vendor's sensor driver",
  header: "driver_status.h",
  keys: [],
  uses: [
    {
      path: TYPES,
      pointer: "types[4].members[2].typename",
      kind: "member",
      name: "Sensor_t.driver",
      component: null,
      role: null,
    },
  ],
  members: [],
  findings: [],
};

/** Temperature_t's unit changed to K: the panel's own preview, for the key-chosen stories. */
export const SET_UNIT: PlanReply = {
  revision: 7,
  changes: [
    {
      file: TYPES,
      fingerprint: "d4a3f1c6b2e5978a0c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b",
      operations: [{ op: "set", pointer: "types[0].unit", raw: '"K"' }],
      hunks: [{ line: 9, before: ['      "unit": "degC",'], after: ['      "unit": "K",'] }],
    },
  ],
};

/** Temperature_t's unit chosen as "no unit": the `unit` line taken out of its entry, as
 * `GET /api/type-plan` answers it over examples/structures, for the no-unit story. */
export const UNIT_TAKEN_OFF: PlanReply = {
  revision: 7,
  changes: [
    {
      file: TYPES,
      fingerprint: "d4a3f1c6b2e5978a0c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b",
      operations: [{ op: "remove", pointer: "types[0].unit", raw: null }],
      hunks: [{ line: 9, before: ['      "unit": "degC",'], after: [] }],
    },
  ],
};

// Part 7's declare panel (spec 5.2): the real `GET /api/declarable` answer for examples/demo's
// Controller, transcribed from .superpowers/sdd/2026-09-23-gui-declarations/declarable-
// controller.json rather than written by hand.

/** One key a new declaration may state, as the endpoint offers it: nothing is in play yet, so
 * every key's `values` is empty and nothing disagrees. */
function keyOffer(
  key: string,
  required: boolean,
  editor: VariableKeyOffer["editor"],
  choices: string[] = [],
): VariableKeyOffer {
  return { key, carried: [carried(required)], values: [], disagrees: false, editor, choices };
}

const TYPENAMES = ["DriverState_t", "SensorDiagnosis_t"];
const AXES = ["AxisA", "AxisB"];

/** The five keys every one of the six kinds offers alike: the storage a declaration names
 * (`datatype` or `typename`), `unit`, a composed `conversion`, and `limits` - none of them
 * required, and none of them a field `DeclarePanelView` draws (`keysOf`, `gui/src/lib/
 * declarations.ts`). */
const STORAGE_AND_UNIT_KEYS: VariableKeyOffer[] = [
  keyOffer("datatype", false, "datatype", DATATYPES),
  keyOffer("typename", false, "typename", TYPENAMES),
  keyOffer("unit", false, "unit"),
  keyOffer("conversion", false, "none"),
  keyOffer("limits", false, "limits"),
];

/** What `examples/demo`'s Controller may declare: the nine names another component already
 * produces and Controller does not yet read, and the six kinds a new name may take. */
export const DECLARABLE: DeclarableReply = {
  revision: 1,
  file: CONTROLLER,
  names: [
    { name: "BlockA", kind: "value_block", producer: "UserInterface", scopes: ["input"] },
    { name: "CurveB", kind: "curve", producer: "UserInterface", scopes: ["input"] },
    { name: "Diagnosis", kind: "measurement", producer: "SensorHub", scopes: ["input"] },
    { name: "FlagA", kind: "measurement", producer: "SensorHub", scopes: ["input"] },
    { name: "ValueC", kind: "measurement", producer: "SensorHub", scopes: ["input"] },
    { name: "ValueD", kind: "measurement", producer: "SensorHub", scopes: ["input"] },
    { name: "ValueI", kind: "measurement", producer: "UserInterface", scopes: ["input"] },
    { name: "ValueJ", kind: "measurement", producer: "EventLogger", scopes: ["input"] },
    { name: "ValueK", kind: "measurement", producer: "EventLogger", scopes: ["input"] },
  ] satisfies DeclarableName[],
  kinds: [
    {
      kind: "measurement",
      keys: [
        ...STORAGE_AND_UNIT_KEYS,
        keyOffer("dimensions", false, "none"),
        keyOffer("volatile", true, "volatile"),
      ],
    },
    {
      kind: "parameter",
      keys: [...STORAGE_AND_UNIT_KEYS, keyOffer("volatile", true, "volatile")],
    },
    {
      kind: "value_block",
      keys: [
        ...STORAGE_AND_UNIT_KEYS,
        keyOffer("dimensions", true, "none"),
        keyOffer("volatile", true, "volatile"),
      ],
    },
    {
      kind: "curve",
      keys: [
        ...STORAGE_AND_UNIT_KEYS,
        keyOffer("volatile", true, "volatile"),
        keyOffer("axis", true, "name", AXES),
      ],
    },
    {
      kind: "map",
      keys: [
        ...STORAGE_AND_UNIT_KEYS,
        keyOffer("volatile", true, "volatile"),
        keyOffer("x_axis", true, "name", AXES),
        keyOffer("y_axis", true, "name", AXES),
      ],
    },
    {
      kind: "axis",
      keys: [
        ...STORAGE_AND_UNIT_KEYS,
        keyOffer("size", true, "size"),
        keyOffer("volatile", true, "volatile"),
        keyOffer("input", false, "name", [
          "Diagnosis",
          "FlagA",
          "StateA",
          "StateName",
          "ValueA",
          "ValueB",
          "ValueC",
          "ValueD",
          "ValueE",
          "ValueF",
          "ValueG",
          "ValueH",
          "ValueI",
          "ValueJ",
          "ValueK",
        ]),
      ],
    },
  ] satisfies KindForm[],
  scopes: ["output", "input", "local"],
  // Measured: `examples/demo` declares no constants, so a dimension of BlockC is a number
  // typed and nothing else. `DimensionsField`'s own stories carry the other case.
  constants: [],
};

// ValuesGridView (docs/superpowers/plans/2026-09-23-gui-values.md, task 5): GET /api/values
// answers, measured off the running server against examples/demo rather than read off its files
// directly - a file's own conversion is not what it reads back as once resolved (see task-5-
// brief.md's own prerequisites table, and objectValues.test.ts's own CurveA/MapA/BlockA answers,
// which these mirror field for field under this file's own C:/work/demo paths).

/** AxisA: Hz, ×0.25, the six points CurveA, CurveB and MapA's x_axis all read through - and, for
 * `position: "axis"`, MapA's y_axis is never this: an axis's own reference is never an axis. */
function axisA(position: string): GridAxis {
  return {
    position,
    name: "AxisA",
    unit: "Hz",
    breakpoints: [0, 3200, 6400, 12800, 19200, 32000],
    conversion: { kind: "linear", factor: 0.25, offset: 0 },
  };
}

/** AxisB: %, ×0.5, MapA's own y_axis alone. */
function axisB(position: string): GridAxis {
  return {
    position,
    name: "AxisB",
    unit: "%",
    breakpoints: [0, 60, 140, 200],
    conversion: { kind: "linear", factor: 0.5, offset: 0 },
  };
}

/** CurveA: one row against AxisA, both linear - ACurveAgainstItsAxis and ACurveInRawCounts'
 * shared fixture, the raw/physical toggle being the only thing that differs between them. Index
 * 2 (currently 800) is ACellMidChange's own edit, to 750. */
export const VALUES_CURVE: ValuesReply = {
  revision: 1,
  name: "CurveA",
  kind: "curve",
  datatype: "uint16",
  unit: "ms",
  conversion: { kind: "linear", factor: 0.01, offset: 0 },
  minimum: 0,
  maximum: 655.35,
  shape: [6],
  rows: [[1200, 900, 800, 750, 700, 650]],
  stated: "array",
  axes: [axisA("axis")],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "Controller",
  file: CONTROLLER,
  read_only: null,
  findings: [],
};

/** MapA: four rows of six, x_axis AxisA and y_axis AxisB - AMapWithBothHeaders exists to prove
 * its row labels are AxisB's own readings (0, 30, 70, 100 physical) and not indices. */
export const VALUES_MAP: ValuesReply = {
  revision: 1,
  name: "MapA",
  kind: "map",
  datatype: "sint8",
  unit: "%",
  conversion: { kind: "linear", factor: 0.5, offset: 0 },
  minimum: -64,
  maximum: 63.5,
  shape: [4, 6],
  rows: [
    [20, 24, 28, 30, 32, 30],
    [18, 22, 26, 28, 30, 28],
    [12, 16, 20, 22, 24, 22],
    [6, 10, 14, 16, 18, 16],
  ],
  stated: "array",
  axes: [axisA("x_axis"), axisB("y_axis")],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "Controller",
  file: CONTROLLER,
  read_only: null,
  findings: [],
};

/** BlockA: one row of eight against no axis at all, and the identity conversion, so physical and
 * raw read the same - AValueBlockOverIndices' own column header is plain indices. */
export const VALUES_BLOCK: ValuesReply = {
  revision: 1,
  name: "BlockA",
  kind: "value_block",
  datatype: "uint8",
  unit: "",
  conversion: { kind: "identity" },
  minimum: 0,
  maximum: 255,
  shape: [8],
  rows: [[0, 12, 28, 52, 84, 124, 180, 255]],
  stated: "array",
  axes: [],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "UserInterface",
  file: USER_INTERFACE,
  read_only: null,
  findings: [],
};

/** BlockA made a uint64 block of two whose file holds 9007199254740993 and 18446744073709551615.
 * The route answers each as the double nearest it, 2^53 and 2^64, and marks the block, so that
 * ABlockTheGridCannotShow draws its sentence and no grid. Built from BlockA's own answer, as
 * AReadOnlyGrid's is: no example holds a number past 2^53. */
export const VALUES_BLOCK_PAST_2_53: ValuesReply = {
  ...VALUES_BLOCK,
  datatype: "uint64",
  maximum: 2 ** 64,
  shape: [2],
  rows: [[2 ** 53, 2 ** 64]],
  unshown: "BlockA",
  maximum_text: "18446744073709551615",
};

/** BlockA made a uint32 block of four holding numbers of nine, ten, two and seven digits, each in
 * a field as wide as it (ABlockOfWideNumbers): fields of one width cut the first, second and
 * fourth short. Built from BlockA's own answer, as VALUES_BLOCK_PAST_2_53 is. */
export const VALUES_BLOCK_WIDE: ValuesReply = {
  ...VALUES_BLOCK,
  datatype: "uint32",
  maximum: 4294967295,
  shape: [4],
  rows: [[123456789, 4000000000, 42, 1000000]],
};

/** AxisA drawn as an object in its own right, rather than as CurveA's or MapA's own axis: it
 * carries no axis of its own, so AnAxisOnItsOwn's column header is plain indices too - what makes
 * it worth drawing beside AValueBlockOverIndices rather than redundant with it. */
export const VALUES_AXIS: ValuesReply = {
  revision: 1,
  name: "AxisA",
  kind: "axis",
  datatype: "uint16",
  unit: "Hz",
  conversion: { kind: "linear", factor: 0.25, offset: 0 },
  minimum: 0,
  maximum: 16383.75,
  shape: [6],
  rows: [[0, 3200, 6400, 12800, 19200, 32000]],
  stated: "array",
  axes: [],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "Controller",
  file: CONTROLLER,
  read_only: null,
  findings: [],
};

/** CurveB: one value, 200, standing for all six cells against AxisA - AScalarInitStatedOnce's
 * own "stated once" note. */
export const VALUES_CURVE_B: ValuesReply = {
  revision: 1,
  name: "CurveB",
  kind: "curve",
  datatype: "uint8",
  unit: "%",
  conversion: { kind: "linear", factor: 0.5, offset: 0 },
  minimum: 0,
  maximum: 127.5,
  shape: [6],
  rows: [[200, 200, 200, 200, 200, 200]],
  stated: "scalar",
  axes: [axisA("axis")],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "UserInterface",
  file: USER_INTERFACE,
  read_only: null,
  findings: [],
};

/** ValueD: SensorHub's own real absent init - a measurement declared with `dimensions: [8]` and
 * no `init` at all (sensor_hub.ddd.json), so the startup code zeroes it - AnAbsentInitHollow's
 * own "nothing is stated" note, over cells drawn hollow and no picture. No unit, the identity
 * conversion, and no axis: a plain shaped measurement, not a curve or a map. */
export const VALUES_VALUE_D: ValuesReply = {
  revision: 1,
  name: "ValueD",
  kind: "measurement",
  datatype: "uint16",
  unit: "",
  conversion: { kind: "identity" },
  minimum: 0,
  maximum: 65535,
  shape: [8],
  rows: [[0, 0, 0, 0, 0, 0, 0, 0]],
  stated: "none",
  axes: [],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "SensorHub",
  file: SENSOR_HUB,
  read_only: null,
  findings: [],
};

/** SoftwareLabel: initialised with text ("V1.2.3", `conversion: { kind: "string" }`) rather than
 * a grid at all - ATextInit's own line, with no grid under it. */
export const VALUES_SOFTWARE_LABEL: ValuesReply = {
  revision: 1,
  name: "SoftwareLabel",
  kind: "value_block",
  datatype: "uint8",
  unit: "",
  conversion: { kind: "string" },
  minimum: 0,
  maximum: 255,
  shape: [16],
  rows: [],
  stated: "text",
  axes: [],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "Controller",
  file: CONTROLLER,
  read_only: null,
  findings: [],
};

/** CurveA's own element [2] (controller.ddd.json:205, currently 800, inline with the rest of its
 * row) set to 750 - ACellMidChange's preview, the same cell objectValues.test.ts's cellSentence
 * test pins (750 raw reads 7.5 ms). */
export const CURVE_CELL_PLAN: PlanReply = {
  revision: 1,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8",
      operations: [
        { op: "set", pointer: "component.interface[12].definition.init[2]", raw: "750" },
      ],
      hunks: [
        {
          line: 205,
          before: ['          "init": [1200, 900, 800, 750, 700, 650],'],
          after: ['          "init": [1200, 900, 750, 750, 700, 650],'],
        },
      ],
    },
  ],
};

/** CurveA's first three elements, 1200, 900 and 800, set to 1300, 1400 and 1500 - 13, 14 and 15
 * ms typed into three cells - each where it stands (ThreeCellsTypedAsOneChange): three `set`s, one
 * line of the file, which a served copy of examples/demo answers with this one hunk. */
export const CURVE_CELLS_PLAN: PlanReply = {
  revision: 1,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "8878185dd8feae77366338050e33c9ec28f63d97ce6e722b242366993d7ddfe5",
      operations: [
        { op: "set", pointer: "component.interface[12].definition.init[0]", raw: "1300" },
        { op: "set", pointer: "component.interface[12].definition.init[1]", raw: "1400" },
        { op: "set", pointer: "component.interface[12].definition.init[2]", raw: "1500" },
      ],
      hunks: [
        {
          line: 205,
          before: ['          "init": [1200, 900, 800, 750, 700, 650],'],
          after: ['          "init": [1300, 1400, 1500, 750, 700, 650],'],
        },
      ],
    },
  ],
};

/** CurveA's six values replaced by a table pasted with its header row and column, 12.5, 9.5, 8.5,
 * 8, 7.5 and 7 ms (ATablePastedWithItsHeader): one `set` of the whole `init`, one line, which a
 * served copy of examples/demo answers `GET /api/values-plan?name=CurveA&raw=1250,950,850,800,750,
 * 700` with. */
export const CURVE_TABLE_PLAN: PlanReply = {
  revision: 1,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "8878185dd8feae77366338050e33c9ec28f63d97ce6e722b242366993d7ddfe5",
      operations: [
        {
          op: "set",
          pointer: "component.interface[12].definition.init",
          raw: "[1250, 950, 850, 800, 750, 700]",
        },
      ],
      hunks: [
        {
          line: 205,
          before: ['          "init": [1200, 900, 800, 750, 700, 650],'],
          after: ['          "init": [1250, 950, 850, 800, 750, 700],'],
        },
      ],
    },
  ],
};

/** ParameterA: the controller's own calibration parameter, no dimensions, `init: 3200` and a
 * factor of 0.25 - 3200 raw counts, 800 Hz. A scalar is a grid of one cell, and a served copy of
 * examples/demo answers this reply for it (AScalarAsOneCell's own). */
export const VALUES_PARAMETER_A: ValuesReply = {
  revision: 1,
  name: "ParameterA",
  kind: "parameter",
  datatype: "uint16",
  unit: "Hz",
  conversion: { kind: "linear", factor: 0.25, offset: 0 },
  minimum: 500,
  maximum: 1500,
  shape: [],
  rows: [[3200]],
  stated: "scalar",
  axes: [],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "Controller",
  file: CONTROLLER,
  read_only: null,
  findings: [],
};

/** ValueC: SensorHub's float32 measurement stating no `init`, so its one cell reads the zero the
 * startup code makes of it. */
export const VALUES_VALUE_C: ValuesReply = {
  revision: 1,
  name: "ValueC",
  kind: "measurement",
  datatype: "float32",
  unit: "degC",
  conversion: { kind: "identity" },
  minimum: -3.4028234663852886e38,
  maximum: 3.4028234663852886e38,
  shape: [],
  rows: [[0]],
  stated: "none",
  axes: [],
  unshown: null,
  minimum_text: null,
  maximum_text: null,
  owner: "SensorHub",
  file: SENSOR_HUB,
  read_only: null,
  findings: [],
};

/** ParameterA's one cell set to 4000 raw, 1000 Hz: one `set` at its own `init`, one line - what a
 * served copy of examples/demo answers `GET /api/value-plan?name=ParameterA&at=&raw=4000`. */
export const PARAMETER_CELL_PLAN: PlanReply = {
  revision: 1,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "8878185dd8feae77366338050e33c9ec28f63d97ce6e722b242366993d7ddfe5",
      operations: [{ op: "set", pointer: "component.interface[8].definition.init", raw: "4000" }],
      hunks: [
        {
          line: 142,
          before: ['          "init": 3200,'],
          after: ['          "init": 4000,'],
        },
      ],
    },
  ],
};

/** ValueC's one cell set to 21.5, which its file did not state: the preview shows the `init` the
 * declaration gains. */
export const VALUE_C_INIT_PLAN: PlanReply = {
  revision: 1,
  changes: [
    {
      file: SENSOR_HUB,
      fingerprint: "bfb9ade8086f084a007f05b91d160a6c327df0f43f05745ab0ea5a90f291b80f",
      operations: [{ op: "set", pointer: "component.interface[2].definition.init", raw: "21.5" }],
      hunks: [
        {
          line: 93,
          before: ['          "volatile": false'],
          after: ['          "volatile": false,', '          "init": 21.5'],
        },
      ],
    },
  ],
};

/** ParameterA's description set to "Engine speed gain": one `set` at the declaration's own
 * `description`, in the controller's file alone. */
export const DESCRIPTION_PLAN: PlanReply = {
  revision: 1,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "8878185dd8feae77366338050e33c9ec28f63d97ce6e722b242366993d7ddfe5",
      operations: [
        {
          op: "set",
          pointer: "component.interface[8].definition.description",
          raw: '"Engine speed gain"',
        },
      ],
      hunks: [
        {
          line: 137,
          before: ['          "description": "Single calibratable constant",'],
          after: ['          "description": "Engine speed gain",'],
        },
      ],
    },
  ],
};

/** The same description emptied: the key goes, the default of the model being the empty text. */
export const DESCRIPTION_REMOVED_PLAN: PlanReply = {
  revision: 1,
  changes: [
    {
      file: CONTROLLER,
      fingerprint: "8878185dd8feae77366338050e33c9ec28f63d97ce6e722b242366993d7ddfe5",
      operations: [
        { op: "remove", pointer: "component.interface[8].definition.description", raw: null },
      ],
      hunks: [
        {
          line: 137,
          before: ['          "description": "Single calibratable constant",'],
          after: [],
        },
      ],
    },
  ],
};

// The Compare tab (spec 2026-09-26-gui-compare-design.md §6): can examples/demo replace a
// baseline delivery archived somewhere under this session's own root? Every finding `compare`
// itself reports is filed at one shared location, the candidate's own project file with an
// empty pointer (`ddd.gui.compare.compared`'s own `where(revision.project)`) - never a place
// `route_of` can answer for, which is why each of them carries `file: DEMO, pointer: ""` alike
// (`../lib/compare`'s own docstring). The baseline's own findings carry no such rule -
// `read_baseline` forwards them from wherever its own analysis filed them, prefixed
// `"in the baseline: "` - so BASELINE_ROOT gives this one a directory of its own that mirrors
// examples/demo's own layout, which is what lets its file share a display name with the
// candidate's real sensor_hub.ddd.json: the exact case `../lib/compare`'s module docstring
// names, and the reason the File column reads this row `the baseline's sensor_hub.ddd.json`
// rather than plain `sensor_hub.ddd.json`.

/** Where the baseline of CANNOT_REPLACE is archived: a project description under the session
 * root, shaped like examples/demo itself. */
export const BASELINE_ROOT = "C:/work/demo/deliveries/released";

/** ValueC really is SensorHub's own float32 output, read by UserInterface alone and nobody else
 * (`grep -n ValueC examples/demo/components/*.ddd.json examples/demo/subsystems/logging/
 * *.ddd.json`: `sensor_hub.ddd.json:80`, `user_interface.ddd.json:48`). Only the baseline's own
 * `uint16` is invented - the disagreement this finding exists to show. */
const CHANGED_INTERFACE: Finding = {
  file: DEMO,
  check: "changed-interface",
  severity: "error",
  message:
    "'ValueC' is not the same object any more (datatype: float32 != uint16), read by " +
    "UserInterface",
  pointer: "",
  line: null,
  column: null,
  notes: [],
  route: null,
};

/** No file examples/demo ships declares this (`grep -rn OldSensorFault examples/demo` answers
 * nothing): the baseline's own object, gone from the candidate outright - `removed-object`
 * fires exactly when something the baseline offered has no counterpart left to pair it with. */
const REMOVED_OBJECT: Finding = {
  file: DEMO,
  check: "removed-object",
  severity: "error",
  message: "'OldSensorFault' is gone, but was read by Controller",
  pointer: "",
  line: null,
  column: null,
  notes: [],
  route: null,
};

/** ValueB really is SensorHub's own output, read by both Controller and UserInterface
 * (`grep -n ValueB examples/demo/components/*.ddd.json`: `controller.ddd.json:23`,
 * `user_interface.ddd.json:119`). Only the baseline's own spelling, `RawValueB`, is invented -
 * the rename this finding and RENAME_ROW below both exist to show. */
const RENAMED_OBJECT: Finding = {
  file: DEMO,
  check: "renamed-object",
  severity: "warning",
  message:
    "'RawValueB' is now called 'ValueB', read by Controller, UserInterface; every dataset, " +
    "recording and script keyed by the old spelling needs migrating",
  pointer: "",
  line: null,
  column: null,
  notes: [],
  route: null,
};

/** The pairing `compare` itself hands back for RENAMED_OBJECT above, exactly as
 * `ddd.compare.renames` shapes it: ValueB's own real id (`sensor_hub.ddd.json:62`), carried
 * across the name the baseline gave it. */
const RENAME_ROW: Renamed = { id: "4kr9hsh0b448", old: "RawValueB", new: "ValueB" };

/** The baseline's own `duplicate-id`, forwarded and captioned exactly as `read_baseline` writes
 * it - never re-derived from that prefix (`../lib/compare`'s own docstring). Filed on the
 * baseline's own copy of sensor_hub.ddd.json, at the position ValueC's declaration really holds
 * in that file today (`component.interface[2].definition`, `sensor_hub.ddd.json:80`); the note
 * points at ValueB's own, one entry earlier (`component.interface[1].definition`,
 * `sensor_hub.ddd.json:61`). ValueB's id is real (`sensor_hub.ddd.json:62`); only the baseline's
 * own duplicate of it is invented. */
const BASELINE_DUPLICATE_ID: Finding = {
  file: `${BASELINE_ROOT}/components/sensor_hub.ddd.json`,
  check: "duplicate-id",
  severity: "error",
  message:
    "in the baseline: 'ValueC' carries the id '4kr9hsh0b448', which 'ValueB' already carries; " +
    "an id is one object's alone, and two objects sharing one make a later comparison pair the " +
    "wrong pair",
  pointer: "component.interface[2].definition.id",
  line: null,
  column: null,
  notes: [
    {
      message: "first carries the id here",
      file: `${BASELINE_ROOT}/components/sensor_hub.ddd.json`,
      pointer: "component.interface[1].definition.id",
    },
  ],
  route: null,
};

/** A delivery examples/demo can replace cleanly: no finding from either side, nothing renamed. */
export const CAN_REPLACE: CompareReply = {
  revision: 7,
  verdict: true,
  own_errors: 0,
  findings: [],
  baseline_findings: [],
  statements: { error: 0, warning: 0, info: 0 },
  renames: [],
};

/** A delivery it cannot: two of `compare`'s own errors and a warning, one of the baseline's own
 * errors besides, and the one rename its own `renamed-object` reports. The baseline's error is
 * listed once - the copy the server also files at ValueB's declaration, where its note points, is
 * left out - so each row is a statement of its own. */
export const CANNOT_REPLACE: CompareReply = {
  revision: 7,
  verdict: false,
  own_errors: 0,
  findings: [CHANGED_INTERFACE, REMOVED_OBJECT, RENAMED_OBJECT],
  baseline_findings: [BASELINE_DUPLICATE_ID],
  statements: { error: 3, warning: 1, info: 0 },
  renames: [RENAME_ROW],
};

/** A delivery the comparison finds nothing against, which the open project still cannot replace:
 * PROJECT_FINDINGS' own three errors, which the verdict counts as `ddd compare`'s exit code does
 * (14:I1) - three rows, each its own statement there, so `own_errors` and the state's statements
 * agree. */
export const CANNOT_REPLACE_FOR_ITS_OWN_ERRORS: CompareReply = {
  revision: 7,
  verdict: false,
  own_errors: 3,
  findings: [],
  baseline_findings: [],
  statements: { error: 0, warning: 0, info: 0 },
  renames: [],
};

/** A baseline typed outside the directory `ddd gui` was started in - one of the spec's own four
 * refusals (§6), settled before `read_baseline` is ever asked to read anything
 * (`ddd.gui.compare._resolved_baseline`), in the words the tab says its reach in (16:M3). */
export const REFUSED_OUTSIDE_ROOT =
  "the baseline 'C:/archives/demo.ddd.json' is outside the directory ddd gui was started in, " +
  "'C:/work/demo'";

// examples/vocabulary's own two constants (spec 5.1): TREND_SAMPLES in constants.ddd.json,
// PRESSURE_CELLS declared inline in pump.ddd.json - modelled on it, not transcribed, as
// PROJECT_TYPES already is not: the real project uses each constant once, but PRESSURE_CELLS is
// used twice here, so the "Used by" column's plural ("2 places") has a row to draw beside
// TREND_SAMPLES's singular ("1 place").

/** Declared in constants.ddd.json, a constants file. `SharedEntry` carries no file, so nothing in
 * the row itself says so - which is the point the BothHomes story makes. */
const TREND_SAMPLES: SharedEntry = {
  kind: "constant",
  name: "TREND_SAMPLES",
  states: "16",
  uses: 1,
  findings: 0,
};

/** Declared inline in pump.ddd.json's own `component.constants`, the tab's other home for one. */
const PRESSURE_CELLS: SharedEntry = {
  kind: "constant",
  name: "PRESSURE_CELLS",
  states: "8",
  uses: 2,
  findings: 0,
};

/** Both homes a constant may be declared in, listed in the one table (spec 5.1): sorted by name,
 * as `GET /api/shared` sorts them, since both share the one kind the project declares today. */
export const PROJECT_SHARED: SharedReply = {
  revision: 7,
  entries: [PRESSURE_CELLS, TREND_SAMPLES],
};

/** TREND_SAMPLES carrying a finding. `SharedEntry.findings` is a count, not a list - it is filed
 * inside the entry or at any shape naming it (spec 4.2), and `dimension-value` is the latter: a
 * value no longer an array length, filed at PressureTrend's own `dimensions[0]`, not at the
 * constant's entry. */
export const SHARED_WITH_FINDING: SharedReply = {
  revision: 7,
  entries: [PRESSURE_CELLS, { ...TREND_SAMPLES, findings: 1 }],
};

/** A project that declares no constants, for the story that says so and offers to declare one. */
export const NO_SHARED: SharedReply = { revision: 7, entries: [] };

/** constants.ddd.json did not load: TREND_SAMPLES's entry is in no index and so in no row (spec
 * 5.4), but PRESSURE_CELLS still lists, declared inline in pump.ddd.json rather than in the file
 * that failed. */
export const SHARED_MISSING_FILE: SharedReply = { revision: 7, entries: [PRESSURE_CELLS] };

// examples/vocabulary's own two sections (spec 5.1 as part 14 extends it): .fast_ram in
// sections.ddd.json, tightly coupled memory PumpSpeed and ManifoldPressure both place themselves
// in, and .calib, the one section TorqueLimit does (examples/vocabulary/pump.ddd.json) - modelled
// on it, not transcribed, the way TREND_SAMPLES and PRESSURE_CELLS already are not.

/** .fast_ram: read-write, four byte aligned, two definitions placing themselves in it. Its States
 * cell ("read-write, align 4") is chosen, like .calib's, to be nothing a constant's own cell
 * ("16") could be mistaken for - the point BothVocabularies exists to make. */
const FAST_RAM: SharedEntry = {
  kind: "section",
  name: ".fast_ram",
  states: "read-write, align 4",
  uses: 2,
  findings: 0,
};

/** .calib: read-only from the running software's side, four byte aligned, the one section
 * TorqueLimit places itself in. */
const CALIB: SharedEntry = {
  kind: "section",
  name: ".calib",
  states: "read-only, align 4",
  uses: 1,
  findings: 0,
};

/** The two vocabularies part 14 shipped, in the one table (spec 5.1, extended by that part): the
 * same TREND_SAMPLES and PRESSURE_CELLS as PROJECT_SHARED, beside both sections - sorted kind then
 * name, as `GET /api/shared` answers them (`project_shared.shared_rows`), so every constant's row
 * precedes every section's. Two of the three the tab holds now; SHARED_ALL_VOCABULARIES below is
 * the one that shows all of them, and this is the table it grew from. */
export const SHARED_BOTH_KINDS: SharedReply = {
  revision: 7,
  entries: [PRESSURE_CELLS, TREND_SAMPLES, CALIB, FAST_RAM],
};

/** .calib carrying a finding, sections declared alone: the section table's own counterpart to
 * SHARED_WITH_FINDING, which is TREND_SAMPLES's - `SharedEntry.findings` is a count read the same
 * way whichever vocabulary the row belongs to. */
export const SHARED_SECTION_FINDING: SharedReply = {
  revision: 7,
  entries: [{ ...CALIB, findings: 1 }, FAST_RAM],
};

/** The smallest table that still holds a constant and a section both: TREND_SAMPLES, declared in
 * constants.ddd.json with nothing declared in its other home - no PRESSURE_CELLS-style inline
 * constant here - beside .fast_ram alone. No raster, which is what keeps it the smallest: the
 * point is one row per vocabulary, and the two that were here when it was written are the two
 * whose States cells it sets against each other. */
export const SHARED_ONE_OF_EACH: SharedReply = {
  revision: 7,
  entries: [TREND_SAMPLES, FAST_RAM],
};

/** One spelling, two vocabularies: a constant FOO and a section FOO, sorted kind then name as
 * `shared_rows` answers them, so the constant's row comes first.
 *
 * Legal, not contrived: `SECTION_NAME_PATTERN` is `[A-Za-z0-9_.$]+`, so the leading dot the
 * shipped example gives its sections is a convention and nothing more, and `FOO` is a name either
 * vocabulary may hold. Kept short and identical on purpose - a row told apart by its Vocabulary
 * cell alone is exactly the case a table keyed by name could not tell apart at all. */
export const SHARED_ONE_SPELLING: SharedReply = {
  revision: 7,
  entries: [
    { kind: "constant", name: "FOO", states: "4", uses: 1, findings: 0 },
    { kind: "section", name: "FOO", states: "read-write, align 4", uses: 1, findings: 0 },
  ],
};

// examples/vocabulary's own three rasters (spec 5.1, extended by this part): 1ms, 10ms and 100ms
// (examples/vocabulary/rasters.ddd.json) - modelled on it, not transcribed, the way TREND_SAMPLES,
// PRESSURE_CELLS, FAST_RAM and CALIB above already are not. Their States cells are real too:
// `ddd.project_shared._raster_states` composes "event {event}, {cycle}", or "event {event}" alone
// where an entry states no cycle (src/ddd/project_shared.py:813-830) - RASTER_1MS and RASTER_10MS
// below are the first shape, CRANK_RASTER the second.

/** 1ms: event 0, cyclic (rasters.ddd.json:4). PumpSpeed's own definition is its one real use
 * (pump.ddd.json:34, `"raster": "1ms"` inside `component.interface[0].definition`) - measuring
 * itself apart from Pump's own component default below. */
const RASTER_1MS: SharedEntry = {
  kind: "raster",
  name: "1ms",
  states: "event 0, 1ms",
  uses: 1,
  findings: 0,
};

/** 10ms: event 1, cyclic (rasters.ddd.json:5). Pump's own component default is its one real use
 * (pump.ddd.json:6, `"raster": "10ms"` inside `component` itself) - measured against the plan's
 * own claim that 10ms is used twice, which the controller's ruling corrects: no raster in the
 * shipped example is named both ways, and this is the one use 10ms really has.
 *
 * The citation that stood here said `grep -rn '"raster"' examples/vocabulary` answers exactly two
 * lines. Run, it answers five, and the difference is the thing worth knowing: the same key spells
 * two different facts. Three of the five are in rasters.ddd.json, where `"raster"` is a name being
 * declared (`RASTERS.name_key`); the other two are in pump.ddd.json, where it is a reference to
 * one. Only the second kind is a use, so the uses are two - and they name different rasters, 1ms
 * on PumpSpeed's definition and 10ms as Pump's default, which is what leaves each with one.
 *
 * Its States cell ("event 1, 10ms") is nothing a constant's own ("16") or a section's own
 * ("read-write, align 4") could be mistaken for - part of the point AllThreeVocabularies exists
 * to make. */
const RASTER_10MS: SharedEntry = {
  kind: "raster",
  name: "10ms",
  states: "event 1, 10ms",
  uses: 1,
  findings: 0,
};

/** 100ms: event 2, cyclic (rasters.ddd.json:6), named nowhere in the shipped example - a raster's
 * own counterpart to UNUSED_KPA's blank "Used by" cell. */
const RASTER_100MS: SharedEntry = {
  kind: "raster",
  name: "100ms",
  states: "event 2, 100ms",
  uses: 0,
  findings: 0,
};

/** A raster that states no cycle at all - crank synchronous, on change, on demand, a real kind of
 * raster and not an omission (`RasterDeclaration.cycle`'s own doc, schemas/ddd_rasters.schema.
 * json). Constructed, not copied: examples/vocabulary's own three rasters all state one
 * (rasters.ddd.json). Named for the kind of raster it is rather than reusing "100ms" for its
 * event number - giving a constructed entry a real raster's own name, stating a different cycle
 * from what that raster actually does, is exactly what would read as stale the next time someone
 * checked it against the file. */
const CRANK_RASTER: SharedEntry = {
  kind: "raster",
  name: "crank",
  states: "event 2",
  uses: 1,
  findings: 0,
};

/** Every vocabulary the tab holds, in the one table (spec 5.1, extended by this part): the same
 * four entries SHARED_BOTH_KINDS shows, beside all three of examples/vocabulary's own rasters -
 * sorted kind then name, as `GET /api/shared` answers them (`shared_rows`): every constant's row,
 * then every raster's ("raster" sorts between "constant" and "section"), then every section's.
 * Within the rasters, a plain string sort and not a numeric one - `sorted(["1ms", "10ms",
 * "100ms"])` answers `["100ms", "10ms", "1ms"]` in python exactly as it does here, "0" sorting
 * before "m" at the second character each time - so this is the order `GET /api/shared` would
 * really answer, not a mistake to straighten out. This is the story this part exists for. */
export const SHARED_ALL_VOCABULARIES: SharedReply = {
  revision: 7,
  entries: [PRESSURE_CELLS, TREND_SAMPLES, RASTER_100MS, RASTER_10MS, RASTER_1MS, CALIB, FAST_RAM],
};

/** 10ms carrying a finding, rasters declared alone: the raster table's own counterpart to
 * SHARED_WITH_FINDING (a constant's) and SHARED_SECTION_FINDING (a section's) -
 * `SharedEntry.findings` is a count read the same way whichever vocabulary the row belongs to. */
export const SHARED_RASTER_FINDING: SharedReply = {
  revision: 7,
  entries: [{ ...RASTER_10MS, findings: 1 }, RASTER_1MS],
};

/** 10ms beside crank: the only place a reader sees a raster's two States cell shapes together -
 * "event 1, 10ms" where an entry states a cycle, "event 2" alone where it does not
 * (`_raster_states`'s own two branches, src/ddd/project_shared.py:827-830). */
export const SHARED_RASTER_CYCLES: SharedReply = {
  revision: 7,
  entries: [RASTER_10MS, CRANK_RASTER],
};

// --- ConstantPanelView (Task 8, spec 5.2/5.4) -------------------------------------------------
//
// examples/vocabulary's own TREND_SAMPLES (constants.ddd.json, value 16), with a second use
// invented - Sensor_t.history, the structure member STRUCT_TYPE above already carries a
// dimension for - so the panel's "Used by" table has one row of each `ConstantUse` kind; the
// real project only names TREND_SAMPLES once.

const CONSTANTS_FILE = "C:/work/demo/constants.ddd.json";

const TREND_SAMPLES_VARIABLE_USE: ConstantUse = {
  path: PUMP,
  pointer: "component.interface[2].definition.dimensions[0]",
  kind: "variable",
  name: "PressureTrend",
  component: "Pump",
};

const TREND_SAMPLES_MEMBER_USE: ConstantUse = {
  path: TYPES,
  // Sensor_t's own position among STRUCT_TYPE's fixtures above (`types[4]`), its "history" member
  // dimensioned by TREND_SAMPLES here rather than by the literal "8" that scenario gives it - a
  // different scenario, the way SharedTableView's own fixtures give PRESSURE_CELLS 2 uses where
  // the real project has 1.
  pointer: "types[4].members[3].dimensions[0]",
  kind: "member",
  name: "Sensor_t.history",
  component: null,
};

/** TREND_SAMPLES as constants.ddd.json declares it: two shapes name it - a variable's dimension
 * and a structure member's - and nothing is wrong with it yet. */
export const CONSTANT_REPLY: ConstantReply = {
  revision: 7,
  name: "TREND_SAMPLES",
  value: "16",
  description:
    "sample slots of a pressure trend buffer, a device wide size no single component owns",
  file: CONSTANTS_FILE,
  pointer: "constants[0]",
  uses: [TREND_SAMPLES_VARIABLE_USE, TREND_SAMPLES_MEMBER_USE],
  findings: [],
};

/** `dimension-value`, filed at PressureTrend's own dimension rather than at the constant's entry
 * (measured on examples/vocabulary with TREND_SAMPLES's `value` changed to `2.5`: `ddd check`
 * then says "'PressureTrend' is dimensioned by 'TREND_SAMPLES', whose value is 2.5; a dimension
 * is a whole number of at least 1"). `ConstantReply.findings` carries both the entry's own and
 * its uses' (design §4.2), which is how this one reaches a panel that never touches pump.ddd.json. */
const DIMENSION_VALUE: Finding = {
  file: PUMP,
  check: "dimension-value",
  severity: "error",
  message:
    "'PressureTrend' is dimensioned by 'TREND_SAMPLES', whose value is 2.5; a dimension is a " +
    "whole number of at least 1",
  pointer: "component.interface[2].definition.dimensions[0]",
  line: null,
  column: null,
  notes: [],
  route: { kind: "constant", name: "TREND_SAMPLES" },
};

/** The same constant set to a value no shape can use: a legal edit of a legal file, so it is
 * reported rather than refused (design §4.5) - the state this tab exists to let a reader fix. */
export const CONSTANT_BAD_VALUE: ConstantReply = {
  ...CONSTANT_REPLY,
  value: "2.5",
  findings: [DIMENSION_VALUE],
};

/** A constant nothing names: Remove is offered rather than refused (§4.5 refuses it only while a
 * shape still names it), which needs a constant of its own - TREND_SAMPLES is named twice above. */
export const CONSTANT_UNUSED: ConstantReply = {
  revision: 7,
  name: "SPARE_TOLERANCE",
  value: "3",
  description: "kept in reserve; nothing reads it yet",
  file: CONSTANTS_FILE,
  pointer: "constants[1]",
  uses: [],
  findings: [],
};

/** Removing SPARE_TOLERANCE: its entry taken out of constants.ddd.json, and nothing else
 * (`remove_entry`'s own doc) - the plan the NothingNamesIt story's Remove is already offered
 * with, since nothing has to be typed first for a change with no field of its own to preview. */
export const REMOVE_CONSTANT: PlanReply = {
  revision: 7,
  changes: [
    {
      file: CONSTANTS_FILE,
      fingerprint: "1a2b3c4d5e6f70819a2b3c4d5e6f70819a2b3c4d5e6f70819a2b3c4d5e6f7081",
      operations: [{ op: "remove", pointer: "constants[1]", raw: null }],
      hunks: [
        {
          line: 6,
          before: [
            '    { "name": "SPARE_TOLERANCE", "value": 3, "description": "kept in reserve; nothing ' +
              'reads it yet" }',
          ],
          after: [],
        },
      ],
    },
  ],
};

// --- SectionPanelView and SharedAddView (Task 8, spec 5.2/5.4) --------------------------------
//
// examples/vocabulary's own .fast_ram (sections.ddd.json: read-write, four byte aligned), with a
// third definition invented - SensorHub's InletPressure - so that a panel showing three of them
// can be told at a glance from one showing none; the real project places two there, and .calib
// one. Modelled on it, not transcribed, exactly as TREND_SAMPLES's own uses above are not.

const SECTIONS_FILE = "C:/work/demo/sections.ddd.json";

/** A definition placing its data in a section: `component.interface[i].definition.section`, the
 * one shape that names one (`SectionUse.pointer`'s own doc), and always a variable's. */
const FAST_RAM_PUMP_SPEED: SectionUse = {
  path: PUMP,
  pointer: "component.interface[0].definition.section",
  kind: "variable",
  name: "PumpSpeed",
  component: "Pump",
};

const FAST_RAM_MANIFOLD_PRESSURE: SectionUse = {
  path: PUMP,
  pointer: "component.interface[1].definition.section",
  kind: "variable",
  name: "ManifoldPressure",
  component: "Pump",
};

/** The invented third, in a second component: two files under the panel's File column rather than
 * one, so a reader can see that a section is a device wide place several components write into. */
const FAST_RAM_INLET_PRESSURE: SectionUse = {
  path: SENSOR_HUB,
  pointer: "component.interface[3].definition.section",
  kind: "variable",
  name: "InletPressure",
  component: "SensorHub",
};

/** .fast_ram as sections.ddd.json declares it: three definitions place their data there, and
 * nothing is wrong with it. Its alignment is text, as the wire carries it - `4`, the whole number
 * the model wants, and never `4.0`. */
export const SECTION_REPLY: SectionReply = {
  revision: 7,
  name: ".fast_ram",
  access: "read-write",
  alignment: "4",
  description: "tightly coupled memory, single cycle access",
  file: SECTIONS_FILE,
  pointer: "sections[0]",
  uses: [FAST_RAM_PUMP_SPEED, FAST_RAM_MANIFOLD_PRESSURE, FAST_RAM_INLET_PRESSURE],
  findings: [],
};

/** A section nothing places data in, one of three its file declares: Remove is offered rather
 * than refused, which needs a section of its own - .fast_ram above is named three times, and
 * .calib once. */
export const SECTION_UNUSED: SectionReply = {
  revision: 7,
  name: ".eol_log",
  access: "read-write",
  alignment: "8",
  description: "end of line test log, written once on the bench",
  file: SECTIONS_FILE,
  pointer: "sections[2]",
  uses: [],
  findings: [],
};

/** Removing .eol_log: its entry taken out of sections.ddd.json, and nothing else - the plan the
 * NothingPlacesDataInIt story's Remove is already offered with. */
export const REMOVE_SECTION: PlanReply = {
  revision: 7,
  changes: [
    {
      file: SECTIONS_FILE,
      fingerprint: "70819a2b3c4d5e6f70819a2b3c4d5e6f70819a2b3c4d5e6f1a2b3c4d5e6f7081",
      operations: [{ op: "remove", pointer: "sections[2]", raw: null }],
      hunks: [
        {
          line: 8,
          before: [
            '    { "section": ".eol_log", "access": "read-write", "alignment": 8,',
            '      "description": "end of line test log, written once on the bench" }',
          ],
          after: [],
        },
      ],
    },
  ],
};

/** Renaming .calib to a name the project's sections already hold: `_section_problem`'s own
 * sentence. The format would load two sections of one name - `duplicate-section` is a check, not
 * a schema error - but each carries its own access and alignment, so a rename that merged them
 * would move data into memory with different properties. */
export const RENAME_SECTION_REFUSED = "'.fast_ram' is already a section this project declares";

/** .calib as pump.ddd.json's TorqueLimit finds it: read-only, the one definition placing data
 * there, which is what the rename story keeps on screen behind its refusal. */
export const SECTION_CALIB: SectionReply = {
  revision: 7,
  name: ".calib",
  access: "read-only",
  alignment: "4",
  description: "calibration flash, tool writable through the emulation overlay",
  file: SECTIONS_FILE,
  pointer: "sections[1]",
  uses: [
    {
      path: PUMP,
      pointer: "component.interface[3].definition.section",
      kind: "variable",
      name: "TorqueLimit",
      component: "Pump",
    },
  ],
  findings: [],
};

/** Declaring .eol_log into the sections file the project already includes: one entry appended
 * after the last, with the two keys `add` requires and the empty description the api supplies
 * itself (`_declared`), which the panel this form opens onto is where a reader fills in.
 *
 * Transcribed from a real plan, not imagined: `GET /api/section-plan?action=add` over a copy of
 * examples/vocabulary answers this insert, and an entry whose access lost its quotes or whose
 * alignment gained them would be a story showing a file the loader refuses. */
export const ADD_SECTION: PlanReply = {
  revision: 7,
  changes: [
    {
      file: SECTIONS_FILE,
      fingerprint: "5e6f70819a2b3c4d5e6f70819a2b3c4d1a2b3c4d5e6f70819a2b3c4d5e6f7081",
      operations: [
        {
          op: "insert",
          pointer: "sections[2]",
          raw: '{"section": ".eol_log", "access": "read-write", "alignment": 8, "description": ""}',
        },
      ],
      hunks: [
        {
          line: 7,
          before: [
            '      "description": "calibration flash, tool writable through the emulation overlay" }',
          ],
          after: [
            '      "description": "calibration flash, tool writable through the emulation overlay" },',
            '    { "section": ".eol_log", "access": "read-write", "alignment": 8, ' +
              '"description": "" }',
          ],
        },
      ],
    },
  ],
};

const RASTERS_FILE = "C:/work/demo/rasters.ddd.json";

/** Pump measuring everything it produces in 10ms: the shipped example's own component default
 * (examples/vocabulary/pump.ddd.json:6, `"raster": "10ms"` inside `component` itself). `name` is
 * the component's own, there being no variable between a component and its default to name
 * instead, and it is the same word `component` carries - which is why the panel's What column
 * says what the use covers rather than repeating whose it is. */
const RASTER_10MS_PUMP_DEFAULT: RasterUse = {
  path: PUMP,
  pointer: "component.raster",
  kind: "component",
  name: "Pump",
  component: "Pump",
};

/** The invented second use, in a second component: SensorHub's InletPressure measured in 10ms.
 *
 * Constructed, and this is the fixture the controller's ruling calls constructed: the shipped
 * example has no raster with two uses at all. `grep -rn '"raster"' examples/vocabulary` answers
 * five lines - three declarations in rasters.ddd.json, where the key spells a name, and two uses
 * in pump.ddd.json, where it spells a reference - and those two uses name different rasters, 10ms
 * as Pump's default and 1ms on PumpSpeed's definition.
 *
 * Invented all the same, and for the reason `RasterUse.kind` carries two words: a panel listing
 * only definitions would draw an empty table for the real 10ms, whose one use is a component
 * default, and a reader would have no way to tell that from a raster nothing names. This use and
 * the one above are the only place in the interface where the two kinds are seen side by side. */
const RASTER_10MS_INLET_PRESSURE: RasterUse = {
  path: SENSOR_HUB,
  pointer: "component.interface[2].definition.raster",
  kind: "variable",
  name: "InletPressure",
  component: "SensorHub",
};

/** 10ms as rasters.ddd.json declares it (event 1, cyclic at 10ms), with the two uses above: a
 * component naming it as its own default and a definition measured in it. Its event is text, as
 * the wire carries it - `1`, the whole number the model wants, and never `1.0`. */
export const RASTER_REPLY: RasterReply = {
  revision: 7,
  name: "10ms",
  event: "1",
  cycle: "10ms",
  description: "control task",
  file: RASTERS_FILE,
  pointer: "rasters[1]",
  uses: [RASTER_10MS_PUMP_DEFAULT, RASTER_10MS_INLET_PRESSURE],
  findings: [],
};

/** 100ms: the one raster of the shipped example nothing names at all (the controller's ruling
 * confirms it against the files), so Remove is offered rather than refused. */
export const RASTER_UNUSED: RasterReply = {
  revision: 7,
  name: "100ms",
  event: "2",
  cycle: "100ms",
  description: "diagnostic task",
  file: RASTERS_FILE,
  pointer: "rasters[2]",
  uses: [],
  findings: [],
};

/** Removing 100ms: its entry taken out of rasters.ddd.json, and nothing else - the plan the
 * NothingMeasuresInIt story's Remove is already offered with. */
export const REMOVE_RASTER: PlanReply = {
  revision: 7,
  changes: [
    {
      file: RASTERS_FILE,
      fingerprint: "3c4d5e6f70819a2b3c4d5e6f70819a2b1a2b3c4d5e6f70819a2b3c4d5e6f7081",
      operations: [{ op: "remove", pointer: "rasters[2]", raw: null }],
      hunks: [
        {
          line: 6,
          before: [
            '    { "raster": "100ms", "event": 2, "cycle": "100ms", ' +
              '"description": "diagnostic task" }',
          ],
          after: [],
        },
      ],
    },
  ],
};

/** 1ms as PumpSpeed's own definition finds it: event 0, cyclic at 1ms, the one definition measured
 * in it - which is what the rename and event stories keep on screen behind their refusals. */
export const RASTER_1MS_REPLY: RasterReply = {
  revision: 7,
  name: "1ms",
  event: "0",
  cycle: "1ms",
  description: "fast control task",
  file: RASTERS_FILE,
  pointer: "rasters[0]",
  uses: [
    {
      path: PUMP,
      pointer: "component.interface[0].definition.raster",
      kind: "variable",
      name: "PumpSpeed",
      component: "Pump",
    },
  ],
  findings: [],
};

/** Renaming 1ms to a name the project's rasters already hold: `_raster_problem`'s own sentence,
 * the same shape a section's is and refused for a kindred reason - `duplicate-raster` is a check
 * and not a schema error, so the format would load two rasters of one name, but each carries its
 * own event and cycle, and a rename that merged them would sample one signal on another's
 * channel. */
export const RENAME_RASTER_REFUSED = "'10ms' is already a raster this project declares";

/** Setting 1ms's event to 1, which 10ms already claims: `_event_taken`'s own sentence, and the
 * refusal no other vocabulary on this tab has. A section's `alignment` and a constant's `value`
 * are nobody's to hold; an event is a channel xcp addresses, so two rasters claiming one is two
 * signals on one channel - which is why `RASTERS.taken` carries a second judge beside the name's
 * (`project_shared._event_taken`). Nothing in `RasterReply` says which events are free, so the
 * panel meets this the only way it can: the plan is asked for and comes back refused. */
export const RASTER_EVENT_REFUSED = "event 1 is already claimed by raster '10ms'";

/** Declaring 20ms into the rasters file the project already includes: one entry appended after the
 * last, with the one key `add` requires and the empty description the api supplies itself
 * (`_declared`) - and no `cycle` at all, which is the key `_entry_text`'s own filter exists for:
 * the model defaults it, and an event that is not cyclic is a real kind of raster rather than an
 * omission. The panel this form opens onto is where a reader states either afterwards. */
export const ADD_RASTER: PlanReply = {
  revision: 7,
  changes: [
    {
      file: RASTERS_FILE,
      fingerprint: "819a2b3c4d5e6f70819a2b3c4d5e6f701a2b3c4d5e6f70819a2b3c4d5e6f7081",
      operations: [
        {
          op: "insert",
          pointer: "rasters[3]",
          raw: '{"raster": "20ms", "event": 3, "description": ""}',
        },
      ],
      hunks: [
        {
          line: 6,
          before: [
            '    { "raster": "100ms", "event": 2, "cycle": "100ms", ' +
              '"description": "diagnostic task" }',
          ],
          after: [
            '    { "raster": "100ms", "event": 2, "cycle": "100ms", ' +
              '"description": "diagnostic task" },',
            '    { "raster": "20ms", "event": 3, "description": "" }',
          ],
        },
      ],
    },
  ],
};

// --- FilesTableView (part 16, design §2) -------------------------------------------------------
//
// examples/vocabulary's own project.ddd.json: PumpDevice's five includes, in the order it lists
// them - units.ddd.json, sections.ddd.json, constants.ddd.json and rasters.ddd.json beside
// pump.ddd.json itself, every one a literal entry naming an existing file, no pattern and no
// sub-project among them. `ddd check examples/vocabulary/project.ddd.json` answers "ok: 4
// variables in 1 component are consistent", so every finding count below is 0 - the other five
// stories each construct the one thing the shipped example has none of: a pattern, an entry
// naming nothing, a sub-project, two rows of one key, and a route naming no row at all.

/** examples/vocabulary's own project.ddd.json - a fresh path rather than DEMO above, which is a
 * different project (examples/demo's own demo.ddd.json) sharing this file's one fake directory. */
const VOCABULARY_PROJECT = "C:/work/demo/project.ddd.json";

/** examples/vocabulary's own pump.ddd.json, flat beside project.ddd.json as the real example lays
 * it out - unlike `PUMP` above, nested under a `components/` directory `examples/vocabulary` has
 * no equivalent of, which this fixture's own literal entry ("pump.ddd.json", not
 * "components/pump.ddd.json") has to resolve against. Exported: `FilesTableView.stories.tsx`'s
 * own ASelectedRow needs this exact key to select. */
export const VOCABULARY_PUMP = "C:/work/demo/pump.ddd.json";

/** One literal entry: an existing file, named by the entry itself, its resolved path its own key
 * and the one file it brings (`IncludedEntryReply.files`' own doc says a literal's is always
 * itself alone). */
function literalEntry(index: number, entry: string, path: string): IncludedEntryReply {
  return { index, entry, names: true, key: path, files: [path], findings: 0 };
}

/** A file the analysis read and found nothing wrong with - every file below is, since PumpDevice
 * itself is. */
function cleanFile(
  path: string,
  kind: string,
  name: string | null,
  fingerprint: string,
): SourceFile {
  return {
    path,
    kind,
    name,
    loaded: true,
    fingerprint,
    findings: { error: 0, warning: 0, info: 0 },
  };
}

/** `ddd.file_plans.CREATABLE`: the kinds New file offers, as `FilesReply.creatable` sends them -
 * a reply's field here as in the page, which reads the list off the reply rather than restating
 * it (the plan's Rulings 26). */
const FILES_CREATABLE = ["component", "types", "units", "constants", "sections", "rasters"];

/** The project's own list (true to examples/vocabulary, as the block comment above says): five
 * literal entries, none of them a pattern, a miss or a sub-project - the table this tab draws for
 * the shipped example as it stands today. */
export const PROJECT_FILES: FilesReply = {
  revision: 7,
  project: VOCABULARY_PROJECT,
  entries: [
    literalEntry(0, "units.ddd.json", UNITS_FILE),
    literalEntry(1, "sections.ddd.json", SECTIONS_FILE),
    literalEntry(2, "constants.ddd.json", CONSTANTS_FILE),
    literalEntry(3, "rasters.ddd.json", RASTERS_FILE),
    literalEntry(4, "pump.ddd.json", VOCABULARY_PUMP),
  ],
  creatable: FILES_CREATABLE,
};

/** The five files `PROJECT_FILES`' entries resolve to: a vocabulary file carries no name of its
 * own (only a component's or a project's own top level key does), and pump.ddd.json's is "Pump" -
 * `examples/vocabulary/pump.ddd.json`'s own `component.name`. */
export const PROJECT_SOURCE_FILES: readonly SourceFile[] = [
  cleanFile(UNITS_FILE, "units", null, "a"),
  cleanFile(SECTIONS_FILE, "sections", null, "b"),
  cleanFile(CONSTANTS_FILE, "constants", null, "c"),
  cleanFile(RASTERS_FILE, "rasters", null, "d"),
  cleanFile(VOCABULARY_PUMP, "component", "Pump", "e"),
];

/** A file the last analysis did not read (constructed: every file `examples/vocabulary` includes
 * loads cleanly) - `PROJECT_FILES`' own five entries, pump.ddd.json's own file missing from
 * those the revision read. `FileRow.file`'s doc (lib/files.ts) gives ways that happens, among
 * them an entry the description gained since the revision the page holds. This is that one's
 * shape - one literal entry with no `SourceFile` to join, as the tab's own Add can leave where the
 * page asks for the entries before a revision made after the edit reaches it
 * (`IncludedEntryReply.files` says where that was measured) - without constructing the scenario
 * whole, and kept apart from an entry naming nothing: pump.ddd.json is still named by `includes`,
 * `PROJECT_FILES` untouched - only the file itself is missing here. */
export const FILES_SOURCE_MISSING: readonly SourceFile[] = PROJECT_SOURCE_FILES.filter(
  (file) => file.path !== VOCABULARY_PUMP,
);

// A pattern with its matched files (constructed: every one of examples/vocabulary's own five
// entries is literal, so a glob is invented here) - "sensors/*.ddd.json" brings in two more
// components, the shape `files.test.ts`'s own rowsOf fixtures already use, now drawn: the
// pattern's own row carries no file, and each match is a child row indented beneath it.

const SENSORS_INLET = "C:/work/demo/sensors/inlet.ddd.json";
const SENSORS_OUTLET = "C:/work/demo/sensors/outlet.ddd.json";

const SENSORS_PATTERN: IncludedEntryReply = {
  index: 5,
  entry: "sensors/*.ddd.json",
  names: false,
  key: "C:/work/demo/sensors/*.ddd.json",
  files: [SENSORS_INLET, SENSORS_OUTLET],
  findings: 0,
};

/** `PROJECT_FILES`' own five rows, with the pattern above appended as a sixth entry. */
export const FILES_WITH_PATTERN: FilesReply = {
  ...PROJECT_FILES,
  entries: [...PROJECT_FILES.entries, SENSORS_PATTERN],
};

export const FILES_WITH_PATTERN_SOURCES: readonly SourceFile[] = [
  ...PROJECT_SOURCE_FILES,
  cleanFile(SENSORS_INLET, "component", "Inlet", "f"),
  cleanFile(SENSORS_OUTLET, "component", "Outlet", "g"),
];

/** An entry naming nothing, carrying its finding (constructed: nothing in examples/vocabulary is
 * missing) - a plain path the loader cannot find, `file-not-found` filed at its own index (not
 * `include-empty`, which is a pattern's own word - matching no file, or unable to expand at all -
 * never a plain path's; `IncludedEntryReply.findings`'s own docstring and `finding_routes.py`
 * both say so, and `ddd check` on a project listing a missing plain path answers exactly
 * `error[file-not-found]`, measured), no kind to draw (`rowsOf` gave the row no `SourceFile` of
 * its own, having no file to join) and `cellsOf`'s own "names no file" for its State - spec §2's
 * "shows as such". */
const MISSING_ENTRY: IncludedEntryReply = {
  index: 5,
  entry: "missing.ddd.json",
  names: false,
  key: "C:/work/demo/missing.ddd.json",
  files: [],
  findings: 1,
};

export const FILES_WITH_MISSING: FilesReply = {
  ...PROJECT_FILES,
  entries: [...PROJECT_FILES.entries, MISSING_ENTRY],
};

/** A sub-project row (constructed: examples/vocabulary includes no other project) - a nested
 * description, a literal entry exactly as pump.ddd.json's own is, its `SourceFile.kind` "project"
 * and drawn no differently from any other kind, its own includes not expanded (design §2).
 * Managing its own includes belongs to opening it as a project (design §6). */
const SUBSYSTEM_PROJECT = "C:/work/demo/subsystem/subsystem.ddd.json";

const SUBSYSTEM_ENTRY: IncludedEntryReply = {
  index: 5,
  entry: "subsystem/subsystem.ddd.json",
  names: true,
  key: SUBSYSTEM_PROJECT,
  files: [SUBSYSTEM_PROJECT],
  findings: 0,
};

export const FILES_WITH_SUBPROJECT: FilesReply = {
  ...PROJECT_FILES,
  entries: [...PROJECT_FILES.entries, SUBSYSTEM_ENTRY],
};

export const FILES_WITH_SUBPROJECT_SOURCES: readonly SourceFile[] = [
  ...PROJECT_SOURCE_FILES,
  cleanFile(SUBSYSTEM_PROJECT, "project", "Subsystem", "h"),
];

/** A selected row (`selectedIndices`, lib/files.ts: a route's own `path` selects every row of
 * that key, which can be more than one) - constructed, and deliberately narrow: "*.ddd.json"
 * stands for a pattern that would in fact match every file beside it, thinned here to
 * pump.ddd.json alone so the photograph shows the one thing this story exists for. pump.ddd.json's
 * own key now belongs to two rows - its literal entry's own, and this pattern's one child - and
 * selecting it marks both, leaving the pattern's own summary row (a different key,
 * `"C:/work/demo/*.ddd.json"`) bare. */
const CATCH_ALL_PATTERN: IncludedEntryReply = {
  index: 5,
  entry: "*.ddd.json",
  names: false,
  key: "C:/work/demo/*.ddd.json",
  files: [VOCABULARY_PUMP],
  findings: 0,
};

export const FILES_SHARED_KEY: FilesReply = {
  ...PROJECT_FILES,
  entries: [...PROJECT_FILES.entries, CATCH_ALL_PATTERN],
};

/** A path no row of `PROJECT_FILES` carries (a sub-project's own `include-empty` or
 * `empty-vocabulary` can route here, naming a place only that sub-project's own table would list -
 * the plan's What was left open, "Routes that lead nowhere") - selecting it marks nothing, which
 * is not an error. */
export const NOTHING_AT_THAT_PATH = "C:/work/demo/subsystem/nested.ddd.json";

// A long table (part 17's task 9, brief step 3): "components/*.ddd.json" - spelled exactly as
// tools/generate_project.py writes it - matching 3,000 files, a round number standing for the
// "many" shape's own component count at 100,000 declarations (30 declarations a component, so
// 100,000 / 30 is 3,333 or 3,334, measured). The same imagined project `longFindings` above
// draws its own long table from, its components numbered and spelled the same way, each one as
// clean as `PROJECT_FILES`' own five - a table this long is the story, not a finding on it.

const LONG_PATTERN_COUNT = 3000;

const LONG_PATTERN_FILES: string[] = Array.from({ length: LONG_PATTERN_COUNT }, (_, at) => {
  const name = `C${String(at).padStart(5, "0")}`;
  return `C:/work/heavy/components/${name.toLowerCase()}.ddd.json`;
});

const LONG_PATTERN: IncludedEntryReply = {
  index: 0,
  entry: "components/*.ddd.json",
  names: false,
  key: "C:/work/heavy/components/*.ddd.json",
  files: LONG_PATTERN_FILES,
  findings: 0,
};

export const FILES_LONG: FilesReply = {
  revision: 1,
  project: "C:/work/heavy/project.ddd.json",
  entries: [LONG_PATTERN],
  creatable: FILES_CREATABLE,
};

export const FILES_LONG_SOURCES: readonly SourceFile[] = LONG_PATTERN_FILES.map((path, at) =>
  cleanFile(path, "component", `C${String(at).padStart(5, "0")}`, String(at)),
);

// --- FileActionsView (part 16, design §3) ------------------------------------------------------
//
// What the running api answered, over the tree the test it names in tests/test_gui_api.py builds or
// over a copy of examples/vocabulary, the temporary directory replaced by the fake one each fixture
// spells: `GET /api/files-plan`'s plans and refusals and `GET /api/files`' entries whole - only the
// revision of examples/vocabulary's plans set to match the table beside them - and, in the four
// `*_SOURCES`, `GET /api/state`'s files less the project description's own, which no row of these
// tables is about. Nothing is composed for a story. A sentence a test pins whole names that test, and
// is the test's own text: where the page shows one of the server's refusals or its `unjudged`, the
// story shows the server's sentence and no other.

/** examples/vocabulary's project.ddd.json as the api read it on a fresh copy of the example: what
 * `POST /api/edit` would check the plans below against. */
const VOCABULARY_FINGERPRINT = "62e91546add8266f2b83d25fe06d8b00f25ba9738035e87a15967e92e8abf290";

/** The edit appending `entry` to examples/vocabulary's includes, as every New file plan of it makes
 * it: a sixth entry, after pump.ddd.json on line 11. */
function vocabularyAppended(entry: string): PlannedChange {
  return {
    file: VOCABULARY_PROJECT,
    fingerprint: VOCABULARY_FINGERPRINT,
    operations: [{ op: "insert", pointer: "project.includes[5]", raw: JSON.stringify(entry) }],
    hunks: [
      {
        line: 11,
        before: ['      "pump.ddd.json"'],
        after: ['      "pump.ddd.json",', `      "${entry}"`],
      },
    ],
  };
}

/** A file a New file plan creates, whole: one `set` of its document root, written as its lines
 * joined and ended with a newline (`ddd.lsp.units.created_beside`), every line of it new. */
function createdFile(file: string, lines: readonly string[]): PlannedChange {
  return {
    file,
    fingerprint: null,
    operations: [{ op: "set", pointer: "", raw: `${lines.join("\n")}\n` }],
    hunks: [{ line: 1, before: [], after: [...lines] }],
  };
}

/** A plan with nothing beside its changes and the row it appends - `unjudged`, `brings`,
 * `kept_by` and `removed` all empty - as `GET /api/files-plan` answers every create: the sixth
 * entry of examples/vocabulary's includes, naming `file` beside the description. */
function planned(changes: PlannedChange[], file: string): FilesPlanReply {
  return {
    revision: PROJECT_FILES.revision,
    changes,
    unjudged: null,
    brings: [],
    kept_by: null,
    appended: literalEntry(5, file, `C:/work/demo/${file}`),
    removed: null,
  };
}

// New file on each kind, over examples/vocabulary: the changes in the order the api sorts them,
// by path - the new file first where its name sorts before project.ddd.json, second where after.

/** A component, `valve.ddd.json` declaring `Valve`: a name and an empty interface. */
export const CREATE_COMPONENT: FilesPlanReply = planned(
  [
    vocabularyAppended("valve.ddd.json"),
    createdFile("C:/work/demo/valve.ddd.json", [
      "{",
      '  "component": {',
      '    "name": "Valve",',
      '    "interface": []',
      "  }",
      "}",
    ]),
  ],
  "valve.ddd.json",
);

/** A types file, `sizes.ddd.json`, declaring nothing. */
export const CREATE_TYPES: FilesPlanReply = planned(
  [
    vocabularyAppended("sizes.ddd.json"),
    createdFile("C:/work/demo/sizes.ddd.json", ["{", '  "types": []', "}"]),
  ],
  "sizes.ddd.json",
);

/** A units file, `more_units.ddd.json`, declaring nothing: examples/vocabulary has units.ddd.json
 * already, so the project is opted in and a second units file is created empty (design §3) -
 * `TestCreatingAFile.test_a_units_file_of_a_project_a_sub_project_opted_in_is_created_empty` pins
 * the same empty file where the units file is a sub-project's. */
export const CREATE_UNITS: FilesPlanReply = planned(
  [
    createdFile("C:/work/demo/more_units.ddd.json", ["{", '  "units": []', "}"]),
    vocabularyAppended("more_units.ddd.json"),
  ],
  "more_units.ddd.json",
);

/** A constants file, `limits.ddd.json`, declaring nothing - the whole answer pinned by
 * `TestCreatingAFile.test_a_vocabulary_file_is_previewed_declaring_nothing`, its revision aside. */
export const CREATE_CONSTANTS: FilesPlanReply = planned(
  [
    createdFile("C:/work/demo/limits.ddd.json", ["{", '  "constants": []', "}"]),
    vocabularyAppended("limits.ddd.json"),
  ],
  "limits.ddd.json",
);

/** A sections file, `memory.ddd.json`, declaring nothing. */
export const CREATE_SECTIONS: FilesPlanReply = planned(
  [
    createdFile("C:/work/demo/memory.ddd.json", ["{", '  "sections": []', "}"]),
    vocabularyAppended("memory.ddd.json"),
  ],
  "memory.ddd.json",
);

/** A rasters file, `tasks.ddd.json`, declaring nothing. */
export const CREATE_RASTERS: FilesPlanReply = planned(
  [
    vocabularyAppended("tasks.ddd.json"),
    createdFile("C:/work/demo/tasks.ddd.json", ["{", '  "rasters": []', "}"]),
  ],
  "tasks.ddd.json",
);

/** New file refused over examples/vocabulary, a component named as `pump.ddd.json`'s own:
 * `TestCreatingAFile.test_a_refused_creation_says_why[a component's name taken]` pins it whole,
 * asked with exactly the story's fields - kind `component`, name `motor`, component `Pump`. */
export const COMPONENT_NAME_TAKEN = "this project has a component called 'Pump' already";

// A first units file (constructed: the tree of `TestCreatingAFile.test_a_first_units_file_lists_
// every_unit_the_project_states`) - a project whose one component states `rpm` and `%` and which
// has no units file anywhere, so the file created lists both rather than making each an
// `unknown-unit` (design §3). The test pins the file's text; the rest was read off the same run.

const FIRST_UNITS_PROJECT = "C:/work/first/p.ddd.json";
const FIRST_UNITS_A = "C:/work/first/a.ddd.json";

export const FIRST_UNITS_FILES: FilesReply = {
  revision: 1,
  project: FIRST_UNITS_PROJECT,
  entries: [literalEntry(0, "a.ddd.json", FIRST_UNITS_A)],
  creatable: FILES_CREATABLE,
};

/** Its one component, as `GET /api/state` answered: three findings, none an error. */
export const FIRST_UNITS_SOURCES: readonly SourceFile[] = [
  {
    path: FIRST_UNITS_A,
    kind: "component",
    name: "A",
    loaded: true,
    fingerprint: "10dfb64a7ebe4f00293bf98796cc77df4570484b46f5aa28d78b059ce64272b1",
    findings: { error: 0, warning: 1, info: 2 },
  },
];

export const CREATE_FIRST_UNITS: FilesPlanReply = {
  revision: 1,
  changes: [
    {
      file: FIRST_UNITS_PROJECT,
      fingerprint: "aee298e6d85cd3928e65c175f0e16d960912b92ac0d4312413103bfc61f6b7b6",
      operations: [{ op: "insert", pointer: "project.includes[1]", raw: '"units.ddd.json"' }],
      hunks: [
        {
          line: 5,
          before: ['      "a.ddd.json"'],
          after: ['      "a.ddd.json",', '      "units.ddd.json"'],
        },
      ],
    },
    createdFile("C:/work/first/units.ddd.json", [
      "{",
      '  "units": [',
      '    { "unit": "%", "description": "" },',
      '    { "unit": "rpm", "description": "" }',
      "  ]",
      "}",
    ]),
  ],
  unjudged: null,
  brings: [],
  kept_by: null,
  appended: literalEntry(1, "units.ddd.json", "C:/work/first/units.ddd.json"),
  removed: null,
};

// Add (constructed: tests/test_gui_api.py's ADDABLE) - a root listing a.ddd.json and the pattern
// lib/*.ddd.json, beside files a reader might add: b.ddd.json, whose component reads 'Torque' that
// nothing writes, and lib/l.ddd.json, which the pattern brings in already.

const ADDABLE_PROJECT = "C:/work/addable/p.ddd.json";
const ADDABLE_A = "C:/work/addable/a.ddd.json";
const ADDABLE_L = "C:/work/addable/lib/l.ddd.json";

export const ADDABLE_FILES: FilesReply = {
  revision: 1,
  project: ADDABLE_PROJECT,
  entries: [
    literalEntry(0, "a.ddd.json", ADDABLE_A),
    {
      index: 1,
      entry: "lib/*.ddd.json",
      names: false,
      key: "C:/work/addable/lib/*.ddd.json",
      files: [ADDABLE_L],
      findings: 0,
    },
  ],
  creatable: FILES_CREATABLE,
};

export const ADDABLE_SOURCES: readonly SourceFile[] = [
  {
    path: ADDABLE_A,
    kind: "component",
    name: "A",
    loaded: true,
    fingerprint: "e2c31f1130bf19644e9a17048a5ae3d2bd2b971c8911dcb4614f62ea3b80346d",
    findings: { error: 0, warning: 0, info: 1 },
  },
  {
    path: ADDABLE_L,
    kind: "component",
    name: "L",
    loaded: true,
    fingerprint: "6a80355081d7d984f082028436d03c1b23423fe55ac8c59feb4fff78cabeb390",
    findings: { error: 0, warning: 0, info: 0 },
  },
];

/** b.ddd.json added, bringing one error - the whole answer, its brought error's words included,
 * pinned by `TestAddingAFile.test_a_file_is_appended_with_the_errors_it_would_bring`. */
export const ADD_BRINGING: FilesPlanReply = {
  revision: 1,
  changes: [
    {
      file: ADDABLE_PROJECT,
      fingerprint: "c4b3ac676170017d3f031e9c5a3b458d2d6729cb4e35379ab02b57c5fcd0be6e",
      operations: [{ op: "insert", pointer: "project.includes[2]", raw: '"b.ddd.json"' }],
      hunks: [
        {
          line: 6,
          before: ['      "lib/*.ddd.json"'],
          after: ['      "lib/*.ddd.json",', '      "b.ddd.json"'],
        },
      ],
    },
  ],
  unjudged: null,
  brings: [
    {
      file: "C:/work/addable/b.ddd.json",
      check: "missing-producer",
      message: "'Torque' is read by component 'B' but no component declares it as output",
    },
  ],
  kept_by: null,
  appended: literalEntry(2, "b.ddd.json", "C:/work/addable/b.ddd.json"),
  removed: null,
};

/** lib/l.ddd.json refused, the pattern bringing it in already: pinned whole by
 * `TestAddingAFile.test_a_refused_addition_says_why[a pattern's file]`, asked with the story's own
 * path. */
export const ADDED_BY_A_PATTERN =
  "lib/l.ddd.json is part of this project already: the pattern 'lib/*.ddd.json' brings it in";

// Add refused for the plugins it would bring in (constructed: the tree of `TestAFilesPlanAsksThe
// PluginsRefusal.test_an_add_of_a_description_that_names_plugins_is_refused`) - a root including
// a.ddd.json, beside sub.ddd.json, a project description naming the plugin x.py. `ddd gui` changes
// no plugins list a description names, so the plan refuses the add before the reader presses.

const PLUGINS_A = "C:/work/plugins/a.ddd.json";

export const PLUGINS_FILES: FilesReply = {
  revision: 1,
  project: "C:/work/plugins/p.ddd.json",
  entries: [literalEntry(0, "a.ddd.json", PLUGINS_A)],
  creatable: FILES_CREATABLE,
};

/** Its one component, `empty-component` its one finding, at info. */
export const PLUGINS_SOURCES: readonly SourceFile[] = [
  {
    path: PLUGINS_A,
    kind: "component",
    name: "A",
    loaded: true,
    fingerprint: "224e4cee37d5adb44bf720c2007b342dac61a15869a89c66121adf54ac94202e",
    findings: { error: 0, warning: 0, info: 1 },
  },
];

/** sub.ddd.json refused, as that test pins it whole (its `REFUSED_INCLUDES`), asked with the
 * story's own path. */
export const ADDED_NAMING_PLUGINS =
  "ddd gui does not change which plugins the project's descriptions name; change the includes " +
  "in a text editor";

// Remove refused, over examples/vocabulary: its constants.ddd.json declares TREND_SAMPLES, which
// pump.ddd.json's PressureTrend is dimensioned by.

/** constants.ddd.json's own key, as the table and the request carry it. */
export const VOCABULARY_CONSTANTS = CONSTANTS_FILE;

/** Pinned whole by `TestRemovingAFile.test_a_file_whose_declaration_is_used_is_refused_naming_the_
 * error_it_would_leave` - the refusal `gui/e2e/files.spec.ts` reads too. */
export const REMOVE_LEAVES_AN_ERROR =
  "removing constants.ddd.json would leave one error more than the project has now at its place, " +
  "in pump.ddd.json: 'PressureTrend' is dimensioned by 'TREND_SAMPLES', which is not a constant " +
  "any file of this project declares";

// Remove unjudged (constructed: tests/test_gui_api.py's READER_OF_A_BROKEN_WRITER) - a component
// reading 'Speed', which only lib/b.ddd.json would write, and that file saved half-written: it did
// not load, so not every analysis of the project ran to its end, and removing it is allowed without
// a judgement - judged, it would be refused for the `missing-producer` its reader is left with, an
// error of an analysis the reader never saw (the plan's ruling 2).

const READER_PROJECT = "C:/work/reader/p.ddd.json";
const READER_A = "C:/work/reader/a.ddd.json";

/** The half-saved writer's key. */
export const READER_BROKEN = "C:/work/reader/lib/b.ddd.json";

export const READER_FILES: FilesReply = {
  revision: 1,
  project: READER_PROJECT,
  entries: [
    literalEntry(0, "a.ddd.json", READER_A),
    literalEntry(1, "lib/b.ddd.json", READER_BROKEN),
  ],
  creatable: FILES_CREATABLE,
};

/** As `GET /api/state` answered: the half-saved file has no kind the page can tell, and its one
 * error is that it does not parse. */
export const READER_SOURCES: readonly SourceFile[] = [
  {
    path: READER_A,
    kind: "component",
    name: "A",
    loaded: true,
    fingerprint: "55d0e480d33f8d00ebe0e88742ba0c1a11868df2f52a0e7805c6b7d7611305ab",
    findings: { error: 0, warning: 0, info: 0 },
  },
  {
    path: READER_BROKEN,
    kind: "unknown",
    name: null,
    loaded: false,
    fingerprint: "6dda7f451ce5b9ede0f09c689854171e7780e6b3d7747a728c444979758e5f68",
    findings: { error: 1, warning: 0, info: 0 },
  },
];

/** The broken writer removed, unjudged: its `unjudged` is tests/test_gui_api.py's
 * `UNJUDGED_REMOVING`, pinned by `TestRemovingAFile.test_a_broken_file_of_a_project_not_analysed_
 * is_removed_unjudged`. */
export const REMOVE_UNJUDGED: FilesPlanReply = {
  revision: 1,
  changes: [
    {
      file: READER_PROJECT,
      fingerprint: "f6d29a29e6bf5cfe950093a7a519349737666affa4af9d18212062cb4c999f9e",
      operations: [{ op: "remove", pointer: "project.includes[1]", raw: null }],
      hunks: [
        {
          line: 5,
          before: ['      "a.ddd.json",', '      "lib/b.ddd.json"'],
          after: ['      "a.ddd.json"'],
        },
      ],
    },
  ],
  unjudged:
    "not every analysis of this project ran to its end, so what removing lib/b.ddd.json leaves " +
    "cannot be judged",
  brings: [],
  kept_by: null,
  appended: null,
  removed: READER_BROKEN,
};

// Remove kept in by a pattern (constructed: the tree of `TestRemovingAFile.test_a_file_a_pattern_
// keeps_in_the_project_says_which`) - a root listing `*.ddd.json` and then `a.ddd.json`, which the
// pattern matches too: two rows of one key. Removing it takes out the literal entry, and the
// pattern left brings the file in all the same.

const KEPT_PROJECT = "C:/work/kept/p.ddd.json";

/** a.ddd.json's key: the literal's own row, and the pattern's one child. */
export const KEPT_A = "C:/work/kept/a.ddd.json";

export const KEPT_FILES: FilesReply = {
  revision: 1,
  project: KEPT_PROJECT,
  entries: [
    {
      index: 0,
      entry: "*.ddd.json",
      names: false,
      key: "C:/work/kept/*.ddd.json",
      files: [KEPT_A],
      findings: 0,
    },
    literalEntry(1, "a.ddd.json", KEPT_A),
  ],
  creatable: FILES_CREATABLE,
};

/** The one component, its one finding `empty-component`, at info. */
export const KEPT_SOURCES: readonly SourceFile[] = [
  {
    path: KEPT_A,
    kind: "component",
    name: "A",
    loaded: true,
    fingerprint: "224e4cee37d5adb44bf720c2007b342dac61a15869a89c66121adf54ac94202e",
    findings: { error: 0, warning: 0, info: 1 },
  },
];

/** The literal entry removed, the pattern keeping the file in: `kept_by` and the operation pinned
 * by that test; the hunk read off the same run. */
export const REMOVE_KEPT: FilesPlanReply = {
  revision: 1,
  changes: [
    {
      file: KEPT_PROJECT,
      fingerprint: "fe481d96b72a9897aeda604f24e2bf8c14a9dd95feabb3d926743ec8f72493e8",
      operations: [{ op: "remove", pointer: "project.includes[1]", raw: null }],
      hunks: [
        {
          line: 5,
          before: ['      "*.ddd.json",', '      "a.ddd.json"'],
          after: ['      "*.ddd.json"'],
        },
      ],
    },
  ],
  unjudged: null,
  brings: [],
  kept_by: "*.ddd.json",
  appended: null,
  removed: KEPT_A,
};
