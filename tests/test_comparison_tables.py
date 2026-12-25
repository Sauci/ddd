"""The comparison tables are an allowlist, so something has to watch the list.

Two declarations of one object are compared field by field, against a table
(:data:`ddd.analysis._INTERFACE_FIELDS` and ``_STORAGE_FIELDS`` inside a project,
:data:`ddd.compare._INTERFACE_FIELDS` and ``_STORAGE_FIELDS`` between two deliveries).
A table is an allowlist, and an allowlist fails open: add a field to a model and nothing
compares it, nothing fails, and two components disagreeing about it are reported consistent.

The tests below close that hole. Every field of every data object, and every field of the
resolved form the backends receive, has to be accounted for in exactly one of three ways:

* it is named in a comparison table,
* it reaches a table through a derived property under another name - ``dimensions`` is
  compared as ``shape``, ``axis``/``x_axis``/``y_axis``/``input`` as ``references`` - and the
  mapping below records which,
* it is deliberately not compared, and :data:`_NOT_COMPARED` says why in one line.

Adding a field to a model therefore fails here until somebody has decided which of the three
it is. That decision is the point; the test only insists that it is taken.

The second half of the file pins the deliberate *differences* between the two tables, which
are otherwise indistinguishable from oversights - and were, until they were written down.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from ddd import analysis, compare
from ddd.ir import ResolvedInstance, ResolvedLeaf, ResolvedObject, ResolvedRaster
from ddd.models import (
    Axis,
    ConstantDeclaration,
    Curve,
    DataObject,
    Map,
    Measurement,
    Parameter,
    ValueBlock,
)

OBJECT_KINDS = (Measurement, Parameter, ValueBlock, Axis, Curve, Map)


def table_names(*tables: tuple[object, ...]) -> set[str]:
    """The ``name`` of every field in the given comparison tables."""
    return {field.name for table in tables for field in table}  # type: ignore[attr-defined]


# A model field that is compared under a different name, and the name it is compared under.
# The value extractor of that table entry has to actually read this field - which is what
# makes the mapping a claim rather than a comment.
DERIVED_AS: dict[str, str] = {
    "dimensions": "shape",
    "size": "shape",
    "input": "references",
    "axis": "references",
    "x_axis": "references",
    "y_axis": "references",
    # The datatype comparison reads whichever of the two storage keys is stated, so a
    # declaration naming a structure disagrees with one spelling a base datatype.
    "typename": "datatype",
    # The block is compared one presentation key at a time, so that a declaration leaving one
    # of them unstated defers on that key alone; export is deliberately not compared at all,
    # see resolve_export.
    "a2l": "a2l format",
}

# Fields that are deliberately not compared, and the reason.
_NOT_COMPARED: dict[str, str] = {
    "name": "the name is what identifies the object; two declarations that differ in it are "
    "two different objects, not one object described twice",
    "id": "only a producer may state one, exactly like section and raster: a consumer "
    "stating an id claims an identity it does not own and is reported as consumer-identity "
    "where the claim is written",
    "description": "documentation. Two components may describe the same variable in their own "
    "words without disagreeing about it, and the producer's text is the one generated",
    "kind": "compared, but as a table field of its own - listed here only for ResolvedObject, "
    "see below",
    "init": "only a producer may state one, so there are never two to compare. A component "
    "that reads a variable has no say in what it starts as, and stating one is reported "
    "where it is written as consumer-storage rather than reconciled here afterwards",
    "section": "only a producer may state one, exactly like init: a consumer stating a "
    "section claims storage it does not own and is reported as consumer-storage where the "
    "claim is written",
    "raster": "only a producer may state one, exactly like section: a consumer stating a "
    "raster claims an event it does not own and is reported as consumer-raster where the "
    "claim is written",
    "limits": "compared by a hand-written deference branch, _compare_limits: the resolved "
    "limits are the producer's stated ones, else the first stated set in load order, and "
    "every other stated set is compared against that reference - a table entry could only "
    "compare against the reference declaration, whose limits may be the omitted ones",
    "extensions": "a plugin's block is the plugin's to compare: only a producer may state one, "
    "exactly like section and id, so there are never two to reconcile; a consumer stating "
    "one is reported as consumer-extension where the claim is written",
}

# ResolvedObject carries the *result* of the analysis as well as the declaration, and the
# derived parts are not compared because they are not claims anybody makes.
_NOT_COMPARED_RESOLVED: dict[str, str] = {
    "name": _NOT_COMPARED["name"],
    "id": "an identity is the key a comparison is joined on, never a thing compared once the "
    "join is made - the same is true of ResolvedLeaf.instance_id, excused below. Putting "
    "either in a table would make the single commit that stamps ids across a project report a "
    "changed-interface or changed-storage finding on every object it touches, since the old "
    "side of that first comparison never has one to agree or disagree with",
    "description": _NOT_COMPARED["description"],
    "consumers": "derived: who reads the object is a fact about the project, not a property "
    "of the object that could disagree",
    "owner": "compared by _report_owner_change, which phrases it as changed-owner rather "
    "than as an interface change",
    "condition": "compared by a hand-written branch, because the finding is graded "
    "differently (changed-condition) and its message depends on the direction of the change",
    "a2l": "compared by a hand-written branch so that the finding is changed-a2l rather than "
    "changed-interface",
    "limits": "compared by a hand-written directional branch: narrowing warns, widening is "
    "deliberately silent, and neither is expressible as an equality",
    "references": "compared by a hand-written branch, _compare_references, for the same reason "
    "limits is: the answer is not a property of the entry alone. A referent is named, and "
    "whether two names stand for one object is what the pairing of the two deliveries says, "
    "which no table entry, built from one entry at a time, can reach",
    "extensions": "a plugin's block is compared by that plugin's compare hook and by nothing "
    "built in: putting it in a table would turn the commit that stamps a project into a "
    "changed-interface on every object, and DDD does not know what a change inside one means",
}

# A leaf is a Comparable like a plain object and is compared with the same tables, minus the
# fields it only carries because its variable does - so every field it adds to ResolvedObject,
# and every field taken off it, needs an answer of its own. Everything else it carries is in a
# table or excused above, and reusing that dict is what says the two forms are compared by one
# set of rules rather than two.
_BELONGS_TO_THE_VARIABLE = (
    "a property of the whole variable, which the analysis copies onto every member: comparing "
    "it per leaf turned one edit into one finding per member, so it is compared once at the "
    "instance instead"
)
_NOT_COMPARED_LEAF: dict[str, str] = {
    "path": "the path is what a leaf is called - ResolvedLeaf.name returns it - and its part "
    "below the variable is the key the leaf is paired on inside that variable, never a thing "
    "compared once the pairing is made",
    "instance": "the variable the leaf is a member of, which is paired first and is where the "
    "leaf is looked for; a leaf whose variable was renamed is the same leaf under a new path, "
    "which is a finding of its own",
    "instance_id": _NOT_COMPARED_RESOLVED["id"],
    "kind": _BELONGS_TO_THE_VARIABLE,
    "local": _BELONGS_TO_THE_VARIABLE,
    "volatile": _BELONGS_TO_THE_VARIABLE,
    "section": _BELONGS_TO_THE_VARIABLE,
    "raster": _BELONGS_TO_THE_VARIABLE,
}

# A structured variable is compared as a variable, with a table of its own: what it is a
# variable *of* is on nothing else, and what its members carry only because it does is
# compared here once instead of once per member.
_NOT_COMPARED_INSTANCE: dict[str, str] = {
    "a2l": "compared on every leaf, which carries the resolved answer: the analysis folds the "
    "variable's export into each member's, and the variable's own format and display "
    "identifier reach no record at all - the a2l backend reads a structured object only "
    "through its leaves",
}

# A variable that passes between a plain object and a structured one is compared on what the two
# forms both state. Everything else is one form's alone, which the one entry ``form`` stands for.
_NOT_COMPARED_ACROSS_THE_FORMS: dict[str, str] = {
    "a2l": "a plain object asks for one entry in the a2l and a structured one leaves its own to "
    "its members, so there is nothing to hold it against; the change of form is the finding to "
    "act on",
}


# One pair of values per derived field, different from each other and valid where the model
# holds the key to a pattern. What the pair is does not matter; that the entry the field is
# excused by tells the two apart does.
DERIVED_VALUES: dict[str, tuple[Any, Any]] = {
    "dimensions": ([2], [3]),
    "size": (4, 8),
    "input": ("In1", "In2"),
    "axis": ("Ax1", "Ax2"),
    "x_axis": ("Ax1", "Ax2"),
    "y_axis": ("Ay1", "Ay2"),
    "typename": ("A_t", "B_t"),
    "a2l": ({"format": "%8.2"}, {"format": "%8.3"}),
}

_KIND_OF: dict[type[DataObject], dict[str, Any]] = {
    Measurement: {"kind": "measurement"},
    Parameter: {"kind": "parameter"},
    ValueBlock: {"kind": "value_block", "dimensions": [4]},
    Axis: {"kind": "axis", "size": 4},
    Curve: {"kind": "curve", "axis": "Ax"},
    Map: {"kind": "map", "x_axis": "Ax", "y_axis": "Ay"},
}


def declared(model: type[DataObject], **overrides: Any) -> DataObject:
    """The smallest valid declaration of this kind, with these keys replaced.

    A `typename` names a structure, which carries its own storage, so the two keys that
    spell a base datatype come off when one is asked for.
    """
    storage = {} if "typename" in overrides else {"datatype": "uint8", "conversion": {}}
    payload = {"name": "X", "volatile": False, **storage, **_KIND_OF[model], **overrides}
    return model.model_validate(payload)


def resolved_object(**overrides: Any) -> ResolvedObject:
    return ResolvedObject(
        name="X",
        kind="measurement",
        datatype="uint8",
        conversion={"kind": "identity"},
        limits={"min": 0, "max": 255},
        **overrides,
    )


def resolved_leaf(**overrides: Any) -> ResolvedLeaf:
    return ResolvedLeaf(
        path="V.a",
        instance="V",
        kind="measurement",
        datatype="uint8",
        conversion={"kind": "identity"},
        limits={"min": 0, "max": 255},
        **overrides,
    )


def resolved_instance(**overrides: Any) -> ResolvedInstance:
    return ResolvedInstance(name="V", type="S_t", kind="measurement", **overrides)


RESOLVED_FORMS: dict[str, Callable[..., Any]] = {
    "object": resolved_object,
    "leaf": resolved_leaf,
    "instance": resolved_instance,
}


class TestEveryModelFieldIsAccountedFor:
    """The guard against the allowlist failing open."""

    @pytest.mark.parametrize("model", OBJECT_KINDS, ids=lambda m: m.__name__)
    def test_every_field_of_every_object_kind(self, model: type[DataObject]) -> None:
        compared = table_names(analysis._INTERFACE_FIELDS, analysis._STORAGE_FIELDS)
        for name in model.model_fields:
            accounted = (
                name in compared or DERIVED_AS.get(name) in compared or name in _NOT_COMPARED
            )
            assert accounted, (
                f"{model.__name__}.{name} is compared by nothing: two components could "
                f"declare it differently and DDD would report them consistent. Add it to "
                f"_INTERFACE_FIELDS or _STORAGE_FIELDS in ddd/analysis.py, or to "
                f"DERIVED_AS/_NOT_COMPARED here with the reason."
            )

    def test_every_field_of_the_resolved_object(self) -> None:
        compared = table_names(compare._INTERFACE_FIELDS, compare._STORAGE_FIELDS)
        for name in ResolvedObject.model_fields:
            accounted = (
                name in compared
                or DERIVED_AS.get(name) in compared
                or name in _NOT_COMPARED_RESOLVED
            )
            assert accounted, (
                f"ResolvedObject.{name} is compared by nothing: a delivery could change it "
                f"and 'ddd compare' would report the candidate a valid replacement. Add it "
                f"to a table in ddd/compare.py, or to _NOT_COMPARED_RESOLVED here."
            )

    def test_every_field_of_the_resolved_leaf(self) -> None:
        """The same guard over the other half of ``Comparable``.

        ``ddd.compare`` compares a member of a structured variable with the tables it compares
        a plain object with, less what belongs to the variable, and ``ResolvedLeaf`` carries
        four fields ``ResolvedObject`` has not. Walking only the plain form left them
        unaccounted, which is the fail-open this file exists to prevent: ``bits`` - the width
        of a bitfield, which moves every member after it and changes the value read out of the
        word - was in no table, in no excuse and compared by nothing at all.
        """
        compared = table_names(compare._LEAF_INTERFACE_FIELDS, compare._LEAF_STORAGE_FIELDS)
        for name in ResolvedLeaf.model_fields:
            accounted = (
                name in compared
                or DERIVED_AS.get(name) in compared
                or name in _NOT_COMPARED_RESOLVED
                or name in _NOT_COMPARED_LEAF
            )
            assert accounted, (
                f"ResolvedLeaf.{name} is compared by nothing: a delivery could change it on "
                f"a member of a structured variable and 'ddd compare' would report the "
                f"candidate a valid replacement. Add it to a table in ddd/compare.py, or to "
                f"_NOT_COMPARED_LEAF here."
            )

    def test_every_field_of_the_resolved_instance(self) -> None:
        """A structured variable is compared as a variable, and has a table of its own.

        ``DataDictionary.comparable`` offers the objects and the leaves, so an instance is
        reached through neither guard above - and the field that is on nothing but an
        instance, ``type``, was compared by nothing at all: a delivery that renamed the
        structure with its members untouched changed every consumer's header and reported
        nothing.
        """
        compared = table_names(compare._INSTANCE_INTERFACE_FIELDS, compare._INSTANCE_STORAGE_FIELDS)
        for name in ResolvedInstance.model_fields:
            accounted = (
                name in compared
                or DERIVED_AS.get(name) in compared
                or name in _NOT_COMPARED_RESOLVED
                or name in _NOT_COMPARED_INSTANCE
            )
            assert accounted, (
                f"ResolvedInstance.{name} is compared by nothing: a delivery could change it "
                f"on a structured variable and 'ddd compare' would report the candidate a "
                f"valid replacement. Add it to an instance table in ddd/compare.py, or to "
                f"_NOT_COMPARED_INSTANCE here."
            )

    def test_every_field_the_two_forms_of_a_variable_share(self) -> None:
        """A plain object and a structured one are one variable in two forms, compared across the
        forms on what both state - so a field that one of the two models gains and the other has
        is asked for here as it is for a pair of one form."""
        compared = table_names(compare._FORM_INTERFACE_FIELDS, compare._INSTANCE_STORAGE_FIELDS)
        for name in ResolvedObject.model_fields.keys() & ResolvedInstance.model_fields.keys():
            accounted = (
                name in compared
                or DERIVED_AS.get(name) in compared
                or name in _NOT_COMPARED_RESOLVED
                or name in _NOT_COMPARED_ACROSS_THE_FORMS
            )
            assert accounted, (
                f"'{name}' is on a plain object and on a structured variable and is compared by "
                f"nothing where one becomes the other. Add it to a table of the two forms in "
                f"ddd/compare.py, or to _NOT_COMPARED_ACROSS_THE_FORMS here."
            )

    def test_every_field_of_a_constant(self) -> None:
        """A constant is compared as an entry, by its name, on its value; its description is a
        note for a human that reaches no output a reader is compiled against."""
        compared = table_names(compare._CONSTANT_FIELDS)
        key_or_note = {"name": "the key the entries are paired by", "description": "a note"}
        for name in ConstantDeclaration.model_fields:
            assert name in compared or name in key_or_note, (
                f"ConstantDeclaration.{name} is compared by nothing: a delivery could change it "
                f"and 'ddd compare' would report the candidate a valid replacement. Add it to "
                f"_CONSTANT_FIELDS in ddd/compare.py, or say here why it is not."
            )

    def test_every_field_of_a_raster(self) -> None:
        """A raster is compared as an entry, by its name, on its event and its period, which the
        dictionary carries twice: as written and as nanoseconds, the second being compared."""
        compared = table_names(compare._RASTER_FIELDS)
        accounted = {
            "raster": "the key",
            "cycle_ns": "compared as the cycle",
            "description": "a note",
        }
        for name in ResolvedRaster.model_fields:
            assert name in compared or name in accounted, (
                f"ResolvedRaster.{name} is compared by nothing: a delivery could change it and "
                f"'ddd compare' would report the candidate a valid replacement. Add it to "
                f"_RASTER_FIELDS in ddd/compare.py, or say here why it is not."
            )

    @pytest.mark.parametrize("field", sorted(DERIVED_AS))
    def test_the_derived_mapping_is_executed(self, field: str) -> None:
        """Two declarations differing only in this field, weighed by the entry it maps to.

        The mapping is an excuse: a field is accounted for because some other entry is said to
        read it. Checking the two names exist leaves the claim itself unchecked - a `shape`
        entry that stopped reading `dimensions`, or an `a2l format` entry that stopped reading
        `a2l`, would keep every name valid while the field went back to being compared by
        nothing, which is the fail-open this file exists to prevent.
        """
        target = DERIVED_AS[field]
        entries = [
            entry
            for table in (analysis._INTERFACE_FIELDS, analysis._STORAGE_FIELDS)
            for entry in table
            if entry.name == target
        ]
        assert entries, f"no entry of the analysis tables is called '{target}'"
        kinds = [model for model in OBJECT_KINDS if field in model.model_fields]
        assert kinds, f"no object kind declares '{field}'"
        one, other = DERIVED_VALUES[field]
        for model in kinds:
            first, second = declared(model, **{field: one}), declared(model, **{field: other})
            assert any(entry.value(first) != entry.value(second) for entry in entries), (
                f"{model.__name__}.{field} is said to be compared as '{target}', but two "
                f"declarations differing only in it give the same '{target}': the field is "
                f"compared by nothing"
            )

    @pytest.mark.parametrize(
        ("maker", "tables"),
        [
            ("object", ("_INTERFACE_FIELDS", "_STORAGE_FIELDS")),
            ("leaf", ("_LEAF_INTERFACE_FIELDS", "_LEAF_STORAGE_FIELDS")),
            ("instance", ("_INSTANCE_INTERFACE_FIELDS", "_INSTANCE_STORAGE_FIELDS")),
            ("object", ("_FORM_INTERFACE_FIELDS", "_INSTANCE_STORAGE_FIELDS")),
            ("instance", ("_FORM_INTERFACE_FIELDS", "_INSTANCE_STORAGE_FIELDS")),
        ],
    )
    def test_the_resolved_shape_entry_reads_the_dimension_spellings(
        self, maker: str, tables: tuple[str, str]
    ) -> None:
        """The same claim on the other side: ``dimensions`` is excused as ``shape`` there too.

        A baseline from before dictionary format 4 recorded no spellings, which is what the
        deferred table is for; the spelled one has to read them, or a delivery that renamed
        the constant behind a dimension compares clean against a baseline that named it.
        """
        entries = [
            entry for name in tables for entry in getattr(compare, name) if entry.name == "shape"
        ]
        assert entries, f"no entry of {tables} is called 'shape'"
        build = RESOLVED_FORMS[maker]
        first, second = build(shape=[2], dimensions=["N"]), build(shape=[2], dimensions=["M"])
        assert any(entry.value(first) != entry.value(second) for entry in entries), (
            f"the 'shape' entry of {tables} gives the same answer for two shapes spelled "
            f"differently, so ResolvedObject.dimensions is compared by nothing"
        )

    def test_the_derived_mapping_is_not_stale(self) -> None:
        """A name in DERIVED_AS has to still be a field, and its target still a table entry."""
        fields = {name for model in OBJECT_KINDS for name in model.model_fields}
        compared = table_names(
            analysis._INTERFACE_FIELDS,
            analysis._STORAGE_FIELDS,
            compare._INTERFACE_FIELDS,
            compare._STORAGE_FIELDS,
        )
        for name, target in DERIVED_AS.items():
            assert name in fields, f"DERIVED_AS names '{name}', which no model declares"
            assert target in compared, f"DERIVED_AS maps '{name}' to '{target}', not a table"

    def test_the_excuses_are_not_stale(self) -> None:
        fields = {name for model in OBJECT_KINDS for name in model.model_fields}
        for name in _NOT_COMPARED:
            assert name in fields, f"_NOT_COMPARED names '{name}', which no model declares"
        for name in _NOT_COMPARED_RESOLVED:
            assert name in ResolvedObject.model_fields, (
                f"_NOT_COMPARED_RESOLVED names '{name}', which ResolvedObject does not declare"
            )
        for name in _NOT_COMPARED_LEAF:
            assert name in ResolvedLeaf.model_fields, (
                f"_NOT_COMPARED_LEAF names '{name}', which ResolvedLeaf does not declare"
            )
        for name in _NOT_COMPARED_INSTANCE:
            assert name in ResolvedInstance.model_fields, (
                f"_NOT_COMPARED_INSTANCE names '{name}', which ResolvedInstance does not declare"
            )
        for name in _NOT_COMPARED_ACROSS_THE_FORMS:
            for model in (ResolvedObject, ResolvedInstance):
                assert name in model.model_fields, (
                    f"_NOT_COMPARED_ACROSS_THE_FORMS names '{name}', which {model.__name__} does "
                    f"not declare"
                )


class TestComparisonTables:
    """Why the two tables differ, which is otherwise indistinguishable from an oversight.

    :mod:`ddd.analysis` asks whether several components agree about one object *now*.
    :mod:`ddd.compare` asks whether one delivery can replace another, which is directional and
    graded. The same property therefore lands in different places, and every difference below
    is a decision rather than an accident.
    """

    def test_limits_are_compared_by_hand_on_both_sides(self) -> None:
        """Neither table carries limits, and for two different reasons.

        Inside a project the resolved limits may come from a declaration other than the
        reference one - whoever states them first when the producer omits them - so
        _compare_limits settles the reference and compares every other stated set against it.
        Between deliveries the direction decides: narrowing warns, widening is silent.
        """
        assert "limits" not in table_names(analysis._INTERFACE_FIELDS, analysis._STORAGE_FIELDS)
        assert "limits" not in table_names(compare._INTERFACE_FIELDS, compare._STORAGE_FIELDS)

    def test_references_are_compared_by_hand_between_deliveries(self) -> None:
        """Between two deliveries a referent is compared as an identity, not as a name.

        Inside a project the two declarations of one object are two spellings of one moment,
        so the analysis compares the names as written. Between deliveries a rename moves the
        name while the referent stays the same object - and resolving a name to an identity
        needs both sides, which a table of lambdas over one entry cannot reach.
        """
        assert "references" in table_names(analysis._INTERFACE_FIELDS, analysis._STORAGE_FIELDS)
        assert "references" not in table_names(compare._INTERFACE_FIELDS, compare._STORAGE_FIELDS)

    def test_volatile_is_an_interface_field_and_is_not_optional(self) -> None:
        """Nothing derives ``volatile``, which is why the key is required on every
        definition - so there is never a silence to interpret, and the entry is not
        optional the way the presentation keys of the a2l block are.
        """
        inside = {field.name: field for field in analysis._INTERFACE_FIELDS}
        assert "volatile" in inside
        assert not inside["volatile"].optional

    def test_volatile_is_an_interface_field_inside_a_project_and_storage_between_deliveries(
        self,
    ) -> None:
        """The same property, graded by who is left describing the object wrongly.

        Inside a project the declarations are compiled together, so one component saying
        ``volatile`` and another not gives two headers that describe one piece of storage
        differently, and the component that was not told may hold a value that changes under
        it. That is an interface disagreement and an error.

        Between two deliveries there is only ever one answer at a time: every consumer is
        regenerated and recompiled against the new headers, so nobody is left wrong. What
        changed is how the object behaves, which is ``changed-storage`` - the same grade as a
        changed initial value, and deliberately not ``changed-interface``.
        """
        assert "volatile" in table_names(analysis._INTERFACE_FIELDS)
        assert "volatile" not in table_names(analysis._STORAGE_FIELDS)
        assert "volatile" in table_names(compare._STORAGE_FIELDS)
        assert "volatile" not in table_names(compare._INTERFACE_FIELDS)

    def test_init_is_not_compared_inside_a_project_and_is_storage_between_deliveries(
        self,
    ) -> None:
        """The mirror of volatile, and the reason the two are not one rule.

        Only a producer may state an initial value, so inside a project there are never two of
        them to compare - a consumer that states one is told so as ``consumer-storage`` where
        it wrote it. Between deliveries the producer's own answer may well have changed, and
        that is a behaviour change consumers should hear about.
        """
        assert "init" not in table_names(analysis._INTERFACE_FIELDS, analysis._STORAGE_FIELDS)
        assert "init" in _NOT_COMPARED
        assert "init" in table_names(compare._STORAGE_FIELDS)

    def test_a2l_is_a_storage_field_inside_a_project_and_its_own_check_between_deliveries(
        self,
    ) -> None:
        """A consumer disagreeing about a stated presentation key loses to the producer with
        a warning; a declaration leaving one unstated defers on that key, which is why the
        block is two optional entries rather than one. A delivery changing the block earns
        the separate changed-a2l finding."""
        inside = {field.name: field for field in analysis._STORAGE_FIELDS}
        assert set(inside) == {"a2l format", "a2l display_identifier"}
        assert all(field.optional for field in inside.values())
        assert "a2l" not in table_names(compare._INTERFACE_FIELDS, compare._STORAGE_FIELDS)

    def test_locality_is_only_a_question_between_deliveries(self) -> None:
        """Inside a project, scope conflicts are caught by local-conflict while ownership is
        being settled; between deliveries, an object turning local takes itself out of reach
        of everyone who read it, which is an interface change."""
        assert "local" in table_names(compare._INTERFACE_FIELDS)
        assert "local" not in table_names(analysis._INTERFACE_FIELDS, analysis._STORAGE_FIELDS)

    def test_only_the_analysis_tables_relax_an_omitted_property(self) -> None:
        """`optional` exists because a declaration may leave a property to whoever states it.
        Between two deliveries there is no producer to defer to, so nothing is optional."""
        assert any(field.optional for field in analysis._STORAGE_FIELDS)
        assert not any(
            getattr(field, "optional", False)
            for field in (*compare._INTERFACE_FIELDS, *compare._STORAGE_FIELDS)
        )

    def test_shape_is_declared_in_one_and_resolved_in_the_other(self) -> None:
        """analysis compares what the author wrote, before the axes of a curve or map are
        resolved; compare works on the dictionary, where the shape is already known."""
        assert "shape" in table_names(analysis._INTERFACE_FIELDS)
        assert "shape" in table_names(compare._INTERFACE_FIELDS)
        declared = next(f for f in analysis._INTERFACE_FIELDS if f.name == "shape")
        curve = Curve(
            kind="curve", name="C", datatype="uint8", conversion={}, axis="Ax", volatile=False
        )
        assert declared.value(curve) is None  # not known yet, it comes from the axis

    @pytest.mark.parametrize(
        ("spelled_table", "deferred_table"),
        [
            ("_INTERFACE_FIELDS", "_DEFERRED_INTERFACE_FIELDS"),
            ("_INSTANCE_INTERFACE_FIELDS", "_DEFERRED_INSTANCE_INTERFACE_FIELDS"),
            ("_FORM_INTERFACE_FIELDS", "_DEFERRED_FORM_INTERFACE_FIELDS"),
        ],
    )
    def test_the_deferred_table_differs_only_in_the_shape_entry(
        self, spelled_table: str, deferred_table: str
    ) -> None:
        """A baseline from before dictionary format 4 recorded no dimension spellings, so
        against one the shape entry compares values alone. The deferred table is the same
        table with that one entry swapped, so the two cannot drift apart anywhere else - and
        the array dimensions of a structured variable defer exactly as an object's do."""
        paired = zip(getattr(compare, spelled_table), getattr(compare, deferred_table), strict=True)
        for spelled, deferred in paired:
            assert spelled.name == deferred.name
            if spelled.name != "shape":
                assert spelled is deferred

    def test_what_a_leaf_stops_answering_for_is_answered_by_its_variable(self) -> None:
        """The leaf tables are the object tables less the fields the variable owns.

        Derived rather than spelled out, so a field added to an object table reaches a leaf
        too; what this pins is the other half of the deal - that every field taken off a leaf
        is compared at the instance, and not simply dropped. A member carries ``kind``,
        ``volatile``, ``section``, ``raster`` and ``local`` only because the analysis copies
        them there from the variable, so comparing them per member turned one edit into one
        finding per member - and, for a structure holding only external types, said
        the ``kind`` nowhere at all.
        """
        whole = table_names(compare._INTERFACE_FIELDS, compare._STORAGE_FIELDS)
        leaf = table_names(compare._LEAF_INTERFACE_FIELDS, compare._LEAF_STORAGE_FIELDS)
        assert whole - leaf == set(compare._OF_THE_VARIABLE)
        instance = table_names(compare._INSTANCE_INTERFACE_FIELDS, compare._INSTANCE_STORAGE_FIELDS)
        assert instance >= compare._OF_THE_VARIABLE

    def test_the_form_of_a_variable_tells_every_pair_of_the_two_forms_apart(self) -> None:
        """The one entry of the across-the-forms table that no other table has, and the one that
        always differs: it says what the variable was and what it is, the datatype of a plain
        object and the structure of a structured one."""
        form = next(field for field in compare._FORM_INTERFACE_FIELDS if field.name == "form")
        assert form.value(resolved_object()) != form.value(resolved_instance())
        assert form.describe(resolved_object()) == "plain uint8"
        assert form.describe(resolved_instance()) == "structure 'S_t'"
        assert "form" not in table_names(
            compare._INTERFACE_FIELDS, compare._INSTANCE_INTERFACE_FIELDS
        )

    def test_the_type_of_a_structured_variable_is_on_no_other_table(self) -> None:
        """What a variable is a variable *of* reaches no leaf, so nothing else can compare it.

        A structure renamed with its members untouched changes the type every consumer's
        header declares and leaves every leaf identical to the byte.
        """
        assert "type" in table_names(compare._INSTANCE_INTERFACE_FIELDS)
        assert "type" not in table_names(compare._INTERFACE_FIELDS, compare._STORAGE_FIELDS)

    def test_the_identity_is_in_neither_table(self) -> None:
        """The id is what the pairing is *done on*, so it is never a thing compared.

        Putting it in either table would make the one commit that stamps ids report a changed
        interface on every object in the project - and in the in-project table it would make
        a consumer's silence about an id a disagreement, when a consumer may not state one at
        all.

        The field-accountability guard above (``_NOT_COMPARED_RESOLVED``) records a reason for
        ``id`` but does not by itself stop it from *also* being added to a table: ``accounted``
        there is true the moment a field is named anywhere, compared or excused, so a field
        can be in both a table and an excuse dict without failing that guard. Confirmed by
        experiment before writing this test: adding a trivial ``id`` entry to
        ``compare._INTERFACE_FIELDS`` left every test in ``TestEveryModelFieldIsAccountedFor``
        green, ``test_the_excuses_are_not_stale`` included - so this assertion is the only
        thing in the suite that would actually catch it.
        """
        assert "id" not in table_names(analysis._INTERFACE_FIELDS, analysis._STORAGE_FIELDS)
        assert "id" not in table_names(compare._INTERFACE_FIELDS, compare._STORAGE_FIELDS)
