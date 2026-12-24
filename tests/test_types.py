"""Tests for the type description file.

An entry of a types file is a tagged union on ``type``: a structure, which says where bytes
are, or a scalar type, which says what they mean. Every rule here exists to stop a type being
generated that the description does not describe, so each one is tested from both sides: the
shape it accepts and the shape it refuses.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from conftest import (
    bits_member,
    checks,
    component,
    declare,
    project,
    run_analysis,
    scalar_type,
    struct_type,
    types,
    value_member,
)
from ddd.diagnostics import Severity
from ddd.models import (
    MEMBER_OBJECT_KINDS,
    Datatype,
    IdentityConversion,
    Limits,
    Member,
    MemberKind,
    ObjectKind,
    ScalarType,
    StructType,
    TypesFile,
    bitfield_range,
    cannot_sign_extend,
)


class TestMemberShape:
    """Which shapes a member has at all, and what a member is therefore not allowed to say."""

    def test_a_member_is_a_value_or_a_bitfield(self) -> None:
        """The two layouts c has room for; a member describes layout and nothing else."""
        assert [kind.value for kind in MemberKind] == ["value", "bits"]

    def test_a_shape_is_stated_rather_than_inferred(self) -> None:
        """A file that forgets a key is told which shape it failed to describe."""
        payload = value_member()
        del payload["member"]
        with pytest.raises(ValidationError, match="Field required"):
            Member.model_validate(payload)

    def test_a_structure_is_no_longer_a_shape_of_its_own(self) -> None:
        """Nesting is a ``value`` naming the structure: one key names a type, everywhere."""
        with pytest.raises(ValidationError, match="Input should be 'value' or 'bits'"):
            Member.model_validate({"name": "Inner", "member": "struct", "typename": "Sample_t"})

    def test_a_member_states_no_storage_class(self) -> None:
        """``const`` qualifies a whole c object, so the declaration decides, not half a struct."""
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            Member.model_validate(value_member(kind="measurement"))

    @pytest.mark.parametrize(
        ("key", "stated"),
        [
            ("unit", "rpm"),
            ("conversion", {"factor": 0.5}),
            ("limits", {"min": 0, "max": 10}),
            ("a2l", {"export": False}),
        ],
    )
    def test_a_member_says_what_its_bytes_mean_as_well_as_where_they_are(
        self, key: str, stated: Any
    ) -> None:
        """Because after flattening a member *is* an a2l object, and needs what one needs.

        Requiring a named scalar type for every member that has a unit would put the friction
        in the wrong place: one timestamp should not cost a ``Milliseconds_t``.
        """
        member = Member.model_validate(value_member(**{key: stated}))
        assert getattr(member, key) is not None

    @pytest.mark.parametrize(
        ("key", "stated"),
        [("init", 0), ("volatile", True), ("kind", "measurement")],
    )
    def test_a_member_carries_nothing_that_belongs_to_a_variable(
        self, key: str, stated: Any
    ) -> None:
        """Two variables of one structure may start differently and only one be volatile.

        ``kind`` goes with them for the same reason a member states no storage class: ``const``
        qualifies a whole c object, so it cannot be decided a member at a time.
        """
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            Member.model_validate(value_member(**{key: stated}))

    @pytest.mark.parametrize("key", ["unit", "conversion", "limits"])
    def test_a_member_naming_a_type_may_not_restate_what_it_fixes(self, key: str) -> None:
        """The same rule as on a declaration, so one question has one answer in both places."""
        stated = {"unit": "rpm", "conversion": {"factor": 0.5}, "limits": {"min": 0, "max": 1}}
        with pytest.raises(ValidationError, match="already fixes what this value means"):
            Member.model_validate(value_member(typename="Speed_t", **{key: stated[key]}))

    def test_the_limits_of_a_bitfield_come_from_its_width(self) -> None:
        """Not from the storage carrying it, which is the whole point of stating a width.

        A two bit field offered to a calibration tool as ``0 .. 65535`` lets somebody enter a
        value the field cannot hold, and the software then reads back something else.
        """
        member = Member.model_validate(
            {"name": "mode", "member": "bits", "datatype": "uint16", "bits": 2, "conversion": {}}
        )
        assert member.physical_limits().as_tuple() == (0, 3)

    def test_the_limits_of_a_member_follow_its_conversion(self) -> None:
        member = Member.model_validate(
            value_member(datatype="uint16", conversion={"factor": 0.1, "offset": -40})
        )
        assert member.physical_limits().as_tuple() == (-40.0, 6513.5)

    def test_stated_limits_win_over_the_derivation(self) -> None:
        """State them to say the software handles less than the storage could."""
        member = Member.model_validate(value_member(limits={"min": 0, "max": 100}))
        assert member.physical_limits().as_tuple() == (0, 100)

    def test_only_a_measurement_or_a_parameter_may_instantiate_a_structure(self) -> None:
        """A curve, a map or an axis refers to other objects, which a structure cannot do."""
        assert MEMBER_OBJECT_KINDS == (ObjectKind.MEASUREMENT, ObjectKind.PARAMETER)


class TestValueMember:
    def test_a_scalar(self) -> None:
        member = Member.model_validate(value_member())
        assert member.member is MemberKind.VALUE
        assert member.dimensions == ()
        assert member.bits is None

    def test_an_array(self) -> None:
        assert Member.model_validate(value_member(dimensions=[2, 3])).dimensions == (2, 3)

    def test_a_nested_structure_is_a_value_whose_typename_names_it(self) -> None:
        """Nesting needs no shape of its own: naming a structure is what nests it."""
        member = Member.model_validate(value_member("latest", typename="Sample_t"))
        assert member.member is MemberKind.VALUE
        assert member.datatype is None
        assert member.typename == "Sample_t"

    def test_the_conversion_is_required_beside_a_datatype(self) -> None:
        """The same rule as on a definition: the identity is an answer, not a default."""
        payload = value_member()
        del payload["conversion"]
        with pytest.raises(ValidationError, match="comes with a 'conversion'"):
            Member.model_validate(payload)

    def test_storage_is_named_exactly_once(self) -> None:
        """Neither key is a silence to interpret, and both at once is a contradiction."""
        payload = value_member()
        del payload["datatype"]
        with pytest.raises(ValidationError, match="storage is named exactly once"):
            Member.model_validate(payload)
        # Written out rather than asked of the builder, which leaves the datatype off a
        # member that names a type - exactly as `declare` does for a declaration.
        both = {**value_member(typename="Sample_t"), "datatype": "uint16"}
        with pytest.raises(ValidationError, match="storage is named exactly once"):
            Member.model_validate(both)

    @pytest.mark.parametrize("datatype", ["boolean", "float64"])
    def test_an_enum_conversion_needs_an_integer_datatype(self, datatype: str) -> None:
        """The same rule as on a definition; boolean does not count as an integer."""
        with pytest.raises(
            ValidationError, match=f"requires an integer datatype, got '{datatype}'"
        ):
            Member.model_validate(
                value_member(
                    datatype=datatype,
                    conversion={"kind": "enum", "name": "E_t", "enumerators": {"A": 0}},
                )
            )

    @pytest.mark.parametrize("datatype", ["boolean", "float64"])
    def test_a_table_of_its_points_alone_needs_an_integer_datatype(self, datatype: str) -> None:
        with pytest.raises(
            ValidationError,
            match="a conversion table without interpolation requires an integer datatype, "
            f"got '{datatype}'",
        ):
            Member.model_validate(
                value_member(
                    datatype=datatype, conversion={"interpolate": False, "points": [[0, 1]]}
                )
            )

    def test_it_has_no_bits(self) -> None:
        """A width quietly ignored would generate a full width member and move every offset."""
        with pytest.raises(ValidationError, match="a 'value' member has no 'bits'"):
            Member.model_validate(value_member(bits=3))

    def test_a_dimension_of_zero_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            Member.model_validate(value_member(dimensions=[0]))


class TestBitsMember:
    def test_a_bitfield(self) -> None:
        member = Member.model_validate(bits_member(bits=2))
        assert member.member is MemberKind.BITS
        assert member.bits == 2
        assert member.dimensions == ()

    def test_a_width_is_required(self) -> None:
        """A forgotten width would turn a one bit flag into a full width member."""
        payload = bits_member()
        del payload["bits"]
        with pytest.raises(ValidationError, match="a 'bits' member needs a 'bits'"):
            Member.model_validate(payload)

    def test_it_has_no_dimensions(self) -> None:
        """An array of bitfields is not something c can express."""
        with pytest.raises(ValidationError, match="a 'bits' member has no 'dimensions'"):
            Member.model_validate(bits_member(dimensions=[4]))

    def test_it_fills_its_storage_exactly(self) -> None:
        assert Member.model_validate(bits_member(bits=16)).bits == 16

    def test_it_cannot_be_wider_than_its_storage(self) -> None:
        """A field wider than the type carrying it does not compile."""
        with pytest.raises(ValidationError, match="17 bits does not fit in 'uint16'"):
            Member.model_validate(bits_member(bits=17))

    @pytest.mark.parametrize("datatype", ["float32", "float64", "boolean"])
    def test_it_needs_an_integer(self, datatype: str) -> None:
        """C allows a bitfield in nothing else."""
        with pytest.raises(ValidationError, match="a bitfield needs an integer datatype"):
            Member.model_validate(bits_member(datatype=datatype))

    def test_it_cannot_name_a_declared_type(self) -> None:
        """A bitfield has no room for a structure, and a scalar type would carry limits the
        width contradicts."""
        with pytest.raises(ValidationError, match="got the declared type 'Flags_t'"):
            Member.model_validate(bits_member(typename="Flags_t", bits=2))

    def test_a_width_of_zero_is_refused(self) -> None:
        """A zero width field is a c alignment device, not a variable anybody addresses."""
        with pytest.raises(ValidationError):
            Member.model_validate(bits_member(bits=0))


class TestDatatypeReference:
    """``datatype`` is one of the eleven, ``typename`` a declared name - never mixed."""

    @pytest.mark.parametrize("name", ["boolean", "uint8", "sint16", "uint64", "float32"])
    def test_a_base_name_is_the_datatype(self, name: str) -> None:
        assert Member.model_validate(value_member(datatype=name)).datatype is Datatype(name)

    def test_a_declared_name_stays_a_name(self) -> None:
        """Nothing here can resolve it: the type it names may be declared in another file."""
        member = Member.model_validate(value_member(typename="Sample_t"))
        assert member.datatype is None
        assert member.typename == "Sample_t"

    def test_an_empty_name_is_neither(self) -> None:
        with pytest.raises(ValidationError):
            Member.model_validate(value_member(datatype=""))


class TestStructType:
    def test_a_structure(self) -> None:
        parsed = StructType.model_validate(
            struct_type("Engine_t", value_member("Speed"), bits_member("Ready"))
        )
        assert parsed.type == "struct"
        assert [member.name for member in parsed.members] == ["Speed", "Ready"]

    def test_the_type_key_is_required(self) -> None:
        """Every entry of a types file says which kind of entry it is."""
        payload = struct_type()
        del payload["type"]
        with pytest.raises(ValidationError, match="Field required"):
            StructType.model_validate(payload)

    def test_a_structure_needs_a_member(self) -> None:
        with pytest.raises(ValidationError, match="at least 1 item"):
            StructType.model_validate({"type": "struct", "name": "Engine_t", "members": []})

    def test_two_members_cannot_share_a_name(self) -> None:
        with pytest.raises(ValidationError, match="declares member 'Speed' twice"):
            StructType.model_validate(
                struct_type("Engine_t", value_member("Speed"), value_member("Speed"))
            )

    def test_an_unknown_key_is_refused(self) -> None:
        """Offsets and sizes are read back out of the build, never stated here."""
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            StructType.model_validate(struct_type(size=14))


class TestScalarType:
    def test_a_name_for_what_a_number_means(self) -> None:
        parsed = ScalarType.model_validate(
            scalar_type(unit="rpm", conversion={"factor": 0.25}, limits={"min": 0, "max": 8000})
        )
        assert parsed.type == "scalar"
        assert parsed.datatype is Datatype.UINT16
        assert parsed.unit == "rpm"
        assert parsed.conversion.to_physical(4) == 1.0
        assert parsed.limits == Limits(min=0, max=8000)

    def test_what_it_leaves_out_stays_open(self) -> None:
        """Limits are derived from datatype and conversion where the type does not state them."""
        parsed = ScalarType.model_validate(scalar_type())
        assert isinstance(parsed.conversion, IdentityConversion)
        assert parsed.unit == ""
        assert parsed.limits is None

    def test_the_type_key_is_required(self) -> None:
        payload = scalar_type()
        del payload["type"]
        with pytest.raises(ValidationError, match="Field required"):
            ScalarType.model_validate(payload)

    def test_it_needs_a_base_datatype(self) -> None:
        """A type defined in terms of a second one would chain, and could form a cycle."""
        with pytest.raises(ValidationError, match="Input should be 'boolean', 'uint8'"):
            ScalarType.model_validate(scalar_type(datatype="Other_t"))

    def test_an_enum_conversion_needs_an_integer_datatype(self) -> None:
        """The rule of a definition holds here, where the meaning is fixed for everybody."""
        with pytest.raises(ValidationError, match="requires an integer datatype, got 'float32'"):
            ScalarType.model_validate(
                scalar_type(
                    datatype="float32",
                    conversion={"kind": "enum", "name": "E_t", "enumerators": {"A": 0}},
                )
            )

    def test_a_table_of_its_points_alone_needs_an_integer_datatype(self) -> None:
        with pytest.raises(
            ValidationError,
            match="a conversion table without interpolation requires an integer datatype, "
            "got 'float32'",
        ):
            ScalarType.model_validate(
                scalar_type(
                    datatype="float32", conversion={"interpolate": False, "points": [[0, 1]]}
                )
            )

    @pytest.mark.parametrize(
        ("key", "stated"),
        [
            ("kind", "measurement"),
            ("dimensions", [4]),
            ("init", 0),
            ("volatile", True),
            ("a2l", {"export": False}),
        ],
    )
    def test_it_fixes_nothing_that_belongs_to_one_variable(self, key: str, stated: Any) -> None:
        """Two measurements of one type may differ in whether an interrupt writes one of them."""
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            ScalarType.model_validate(scalar_type(**{key: stated}))


class TestTypesFile:
    def test_a_file_of_structures_and_scalars(self) -> None:
        """A type is declared once and shared, so both kinds live in the same file."""
        parsed = TypesFile.model_validate(
            {"types": [struct_type(name="A_t"), scalar_type(name="B_t")]}
        )
        assert [type(entry) for entry in parsed.types] == [StructType, ScalarType]
        assert [entry.name for entry in parsed.types] == ["A_t", "B_t"]

    def test_an_entry_states_which_kind_it_is(self) -> None:
        """A file that omits the key is told so, rather than silently becoming the other kind."""
        payload = struct_type()
        del payload["type"]
        with pytest.raises(ValidationError, match="Unable to extract tag using discriminator"):
            TypesFile.model_validate({"types": [payload]})

    def test_an_unknown_kind_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="does not match any of the expected tags"):
            TypesFile.model_validate({"types": [{"type": "enum", "name": "State_t"}]})

    def test_a_file_declaring_no_type_loads_and_is_reported_at_info(self, tree: Path) -> None:
        """A types file may declare nothing: it loads, and the analysis says so.

        ``{"types": []}`` is accepted on purpose: the page cannot delete a file, so were it refused,
        a reader could never take a project from one type to none. A structure's ``members`` keep
        theirs - an empty struct is not c - which is ``test_a_structure_needs_a_member`` above.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
                "types.ddd.json": {"types": []},
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        assert [(found.check, found.severity, found.message) for found in bag] == [
            ("empty-vocabulary", Severity.INFO, "types file 'types.ddd.json' declares no type")
        ]

    def test_two_types_cannot_share_a_name(self) -> None:
        """Across both kinds: a name is what the whole project agrees on."""
        with pytest.raises(ValidationError, match="'Speed_t' is already declared"):
            TypesFile.model_validate(
                {"types": [struct_type(name="Speed_t"), scalar_type(name="Speed_t")]}
            )

    def test_the_schema_key_is_allowed(self) -> None:
        """Same editor binding as every other description file."""
        parsed = TypesFile.model_validate(
            {"$schema": "../schemas/ddd_types.schema.json", "types": [struct_type()]}
        )
        assert parsed.schema_reference == "../schemas/ddd_types.schema.json"

    def test_an_unknown_key_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            TypesFile.model_validate({"types": [struct_type()], "typos": []})


class TestBitfieldRange:
    """The raw values a bitfield holds, which is what its limits are derived from."""

    def test_an_unsigned_field_runs_from_zero(self) -> None:
        """A two bit mode offered as 0 .. 65535 lets a tool write a value the field loses."""
        assert bitfield_range(Datatype.UINT16, 2) == (0, 3)

    def test_a_signed_field_spends_a_bit_on_the_sign(self) -> None:
        """Four bits of a ``sint8`` is -8 .. 7, not 0 .. 15: c gives the field a sign bit."""
        assert bitfield_range(Datatype.SINT8, 4) == (-8, 7)

    def test_one_signed_bit_holds_only_minus_one_and_zero(self) -> None:
        """The single bit is the sign bit, which is what makes a signed flag a bad idea."""
        assert bitfield_range(Datatype.SINT16, 1) == (-1, 0)

    @pytest.mark.parametrize(
        ("datatype", "width", "expected"),
        [
            (Datatype.UINT8, 8, (0, 255)),
            (Datatype.SINT8, 8, (-128, 127)),
            (Datatype.UINT64, 64, (0, 18446744073709551615)),
            (Datatype.SINT64, 64, (-9223372036854775808, 9223372036854775807)),
        ],
    )
    def test_a_field_as_wide_as_its_storage_is_the_whole_range(
        self, datatype: Datatype, width: int, expected: tuple[int, int]
    ) -> None:
        """Both ends clamp to the storage, so the widest field states what the type states."""
        assert bitfield_range(datatype, width) == expected


class TestStringMembersAndTypes:
    """The same rules as on a definition, where a datatype and a conversion meet in a type."""

    def string(self, **extra: Any) -> dict[str, Any]:
        payload = {"datatype": "uint8", "conversion": {"kind": "string"}, "dimensions": [16]}
        return value_member("label", **{**payload, **extra})

    def test_a_string_member_is_a_value_member_of_one_dimension(self) -> None:
        member = Member.model_validate(self.string())
        assert member.conversion is not None
        assert member.conversion.describe() == "string"

    def test_a_bitfield_holds_no_string(self) -> None:
        with pytest.raises(ValidationError, match="holds no string"):
            Member.model_validate(
                bits_member("flag", datatype="uint8", conversion={"kind": "string"})
            )

    @pytest.mark.parametrize("dimensions", [[], [2, 8]])
    def test_a_string_member_states_exactly_one_dimension(self, dimensions: list[int]) -> None:
        with pytest.raises(ValidationError, match="exactly one dimension"):
            Member.model_validate(self.string(dimensions=dimensions))

    def test_a_string_member_needs_a_byte_datatype(self) -> None:
        with pytest.raises(ValidationError, match="needs a byte datatype"):
            Member.model_validate(self.string(datatype="uint16"))

    @pytest.mark.parametrize(
        ("key", "stated", "expected"),
        [
            ("unit", "s", "has no unit"),
            ("limits", {"min": 0, "max": 9}, "has no limits"),
            ("a2l", {"format": "%8.3"}, "has no display format"),
        ],
    )
    def test_a_string_member_states_nothing_text_lacks(
        self, key: str, stated: Any, expected: str
    ) -> None:
        with pytest.raises(ValidationError, match=expected):
            Member.model_validate(self.string(**{key: stated}))

    NO_LENGTH = (
        "a string member states exactly one dimension, its length in bytes, got none; an array "
        "of strings is written as an array of structures with a string member"
    )

    @staticmethod
    def naming_a_string(*declarations: dict[str, Any], **extra: Any) -> dict[str, Any]:
        """A project whose structure has a plain member and, after it, one naming ``Text_t``,
        a string; ``extra`` is what the second member states beside its type."""
        return {
            "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
            "types.ddd.json": types(
                scalar_type("Text_t", datatype="uint8", conversion={"kind": "string"}),
                struct_type(
                    "S_t", value_member("n", "uint8"), value_member("t", typename="Text_t", **extra)
                ),
            ),
            "a.ddd.json": component("A", *declarations),
        }

    def test_a_member_naming_a_string_type_with_no_length_is_refused_at_the_member(
        self, tree: Path
    ) -> None:
        """A member that names a string type and states no dimension has no size. The finding is
        filed at that member of the types file - the second of the structure, so that a finding
        at the first would not do - not at the type it names, and not at a declaration."""
        _, bag = run_analysis(tree, self.naming_a_string(declare("local", "V", typename="S_t")))
        (finding,) = bag
        assert finding.check == "schema"
        assert (finding.location.path.name, finding.location.pointer) == (
            "types.ddd.json",
            "types[1].members[1]",
        )
        assert finding.message == (
            f"member 't' of structure 'S_t' names 'Text_t', which is a string: {self.NO_LENGTH}"
        )

    def test_a_string_member_stating_its_length_is_accepted(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree, self.naming_a_string(declare("local", "V", typename="S_t"), dimensions=[8])
        )
        assert dictionary is not None
        assert checks(bag) == []

    def test_a_variable_of_a_string_type_with_no_length_is_refused_at_its_definition(
        self, tree: Path
    ) -> None:
        """The declaration of a variable whose type is a string and which states no dimension is
        refused where it is written: the definition, not the whole declaration and not the key
        that names the type."""
        files = {
            "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
            "types.ddd.json": types(
                scalar_type("Text_t", datatype="uint8", conversion={"kind": "string"})
            ),
            "a.ddd.json": component("A", declare("local", "L", typename="Text_t")),
        }
        _, bag = run_analysis(tree, files)
        (finding,) = bag
        assert finding.check == "schema"
        assert (finding.location.path.name, finding.location.pointer) == (
            "a.ddd.json",
            "component.interface[0].definition",
        )
        assert finding.message == (
            "'L' is declared as 'Text_t', which is a string: "
            "a string states exactly one dimension, its length in bytes, got none; an array of "
            "strings is written as an array of structures with a string member"
        )

    def test_a_scalar_type_may_be_a_string(self) -> None:
        parsed = ScalarType.model_validate(
            scalar_type("Label_t", datatype="uint8", conversion={"kind": "string"})
        )
        assert parsed.conversion.describe() == "string"

    def test_a_string_type_is_held_to_the_same_rules(self) -> None:
        with pytest.raises(ValidationError, match="needs a byte datatype"):
            ScalarType.model_validate(scalar_type("Label_t", conversion={"kind": "string"}))
        with pytest.raises(ValidationError, match="has no unit"):
            ScalarType.model_validate(
                scalar_type("Label_t", datatype="uint8", unit="s", conversion={"kind": "string"})
            )
        with pytest.raises(ValidationError, match="has no limits"):
            ScalarType.model_validate(
                scalar_type(
                    "Label_t",
                    datatype="uint8",
                    limits={"min": 0, "max": 9},
                    conversion={"kind": "string"},
                )
            )


@pytest.mark.parametrize(
    ("kind", "datatype", "bits", "expected"),
    [
        (ObjectKind.PARAMETER, Datatype.SINT8, 3, True),
        (ObjectKind.MEASUREMENT, Datatype.SINT8, 3, False),
        (ObjectKind.PARAMETER, Datatype.UINT8, 3, False),
        (ObjectKind.PARAMETER, Datatype.SINT8, None, False),
    ],
)
def test_only_a_signed_bitfield_of_a_characteristic_cannot_be_sign_extended(
    kind: ObjectKind, datatype: Datatype, bits: int | None, expected: bool
) -> None:
    assert cannot_sign_extend(kind, datatype, bits) is expected
