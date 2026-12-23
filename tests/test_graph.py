"""Tests for the graph of one revision: its modules, and the flows and disagreements between
them - the transport neutral heart of the project screen's canvas.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from ddd.diagnostics import Diagnostic, Location, Severity
from ddd.graph import Disagreement, Flow, Module, graph_of
from ddd.ir import (
    DICTIONARY_FORMAT,
    ComponentDeclaration,
    DataDictionary,
    ResolvedComponent,
    ResolvedInstance,
    ResolvedObject,
)
from ddd.lsp.navigation import Index, Site


def a_module(
    path: str,
    name: str | None = None,
    *,
    loaded: bool = True,
    errors: int = 0,
    warnings: int = 0,
    infos: int = 0,
) -> Module:
    """A node of the graph, named after its file's stem by default - the way a file that did
    not load is named, since it has no component to be named after."""
    return Module(
        PurePosixPath(path), name or PurePosixPath(path).stem, loaded, errors, warnings, infos
    )


def a_component(name: str, *declarations: ComponentDeclaration) -> ResolvedComponent:
    return ResolvedComponent(name=name, declarations=declarations)


def declared(name: str, scope: str = "output") -> ComponentDeclaration:
    return ComponentDeclaration(name=name, scope=scope)


def an_object(name: str, owner: str | None, *consumers: str, local: bool = False) -> ResolvedObject:
    """A resolved object naming its owner and its consumers; everything else about it is fixed
    to whatever is simplest, since no graph rule reads it."""
    return ResolvedObject(
        name=name,
        kind="measurement",
        datatype="uint8",
        conversion={"kind": "identity"},
        limits={"min": 0, "max": 255},
        owner=owner,
        consumers=consumers,
        local=local,
    )


def an_instance(
    name: str, owner: str | None, *consumers: str, local: bool = False
) -> ResolvedInstance:
    """A structured variable naming its owner and its consumers, as ``an_object`` does, of the
    structure its name followed by ``_t`` names."""
    return ResolvedInstance(
        name=name,
        type=f"{name}_t",
        kind="measurement",
        owner=owner,
        consumers=consumers,
        local=local,
    )


def a_dictionary(
    components: tuple[ResolvedComponent, ...] = (),
    objects: tuple[ResolvedObject, ...] = (),
    instances: tuple[ResolvedInstance, ...] = (),
) -> DataDictionary:
    return DataDictionary(
        format=DICTIONARY_FORMAT,
        name="P",
        components=components,
        objects=objects,
        instances=instances,
    )


def a_finding(
    file: str,
    pointer: str,
    check: str = "definition-mismatch",
    severity: Severity = Severity.ERROR,
    *,
    notes: tuple[tuple[str, Location | None], ...] = (),
    message: str = "they disagree",
) -> tuple[PurePosixPath, Diagnostic]:
    """A finding filed on ``file`` at ``pointer``, paired with its file the way ``graph_of``
    wants findings handed to it."""
    location = Location(path=Path(file), pointer=pointer)
    return PurePosixPath(file), Diagnostic(check, severity, message, location, notes)


def a_note_at(file: str, pointer: str = "") -> tuple[str, Location | None]:
    """A note locating a declaration of ``file``, the shape every disagreement's note has."""
    return ("declared differently here", Location(path=Path(file), pointer=pointer))


def declaring(interfaces: dict[str, tuple[str, ...]]) -> Index:
    """The index of a project whose files declare these names, each file's in the order its
    interface lists them - every declaration, the ones the analysis drops among them, as the
    index records each where it is written."""
    built = Index()
    for file, names in interfaces.items():
        for position, name in enumerate(names):
            site = Site(Path(file), f"component.interface[{position}].definition")
            built.declarations.setdefault(name, []).append(site)
    return built


class TestFlows:
    """Which pairs of modules a flow joins: the module of an object's owner and that of each
    consumer but the owner, the flow carrying the object's name."""

    def test_a_flow_per_pair(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Speed", "A", "B"),))
        graph = graph_of(dictionary, [a, b], [])
        assert graph.flows == (
            Flow(PurePosixPath("a.ddd.json"), PurePosixPath("b.ddd.json"), ("Speed",), ()),
        )
        assert graph.flows[0].severity is None

    def test_several_objects_on_one_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            objects=(an_object("Torque", "A", "B"), an_object("Speed", "A", "B"))
        )
        graph = graph_of(dictionary, [a, b], [])
        assert len(graph.flows) == 1
        assert graph.flows[0].objects == ("Speed", "Torque")

    def test_a_structured_variable_makes_a_flow_beside_the_scalars(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            objects=(an_object("Speed", "A", "B"),), instances=(an_instance("Inlet", "A", "B"),)
        )
        graph = graph_of(dictionary, [a, b], [])
        assert [flow.objects for flow in graph.flows] == [("Inlet", "Speed")]

    def test_a_local_structured_variable_makes_no_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(instances=(an_instance("Inlet", "A", "B", local=True),))
        assert graph_of(dictionary, [a, b], []).flows == ()

    def test_an_unowned_or_unread_structured_variable_makes_no_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            instances=(an_instance("Orphan", None, "B"), an_instance("Unread", "A"))
        )
        assert graph_of(dictionary, [a, b], []).flows == ()

    def test_a_local_object_makes_no_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Internal", "A", local=True),))
        graph = graph_of(dictionary, [a, b], [])
        assert graph.flows == ()

    def test_a_local_object_with_a_consumer_still_makes_no_flow(self) -> None:
        """``local=True`` does not imply empty ``consumers``: a component declaring a local
        object as ``input`` is exactly the ``local-conflict`` the analysis reports, and that
        finding leaves the declaration - and so the consumer - in place."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Internal", "A", "B", local=True),))
        graph = graph_of(dictionary, [a, b], [])
        assert graph.flows == ()

    def test_an_unread_object_makes_no_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Unread", "A"),))
        graph = graph_of(dictionary, [a, b], [])
        assert graph.flows == ()

    def test_an_object_with_no_owner_makes_no_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Orphan", None, "B"),))
        graph = graph_of(dictionary, [a, b], [])
        assert graph.flows == ()
        assert graph.modules == (a, b)

    def test_both_directions_between_one_pair_make_two_flows(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            objects=(an_object("Speed", "A", "B"), an_object("Torque", "B", "A"))
        )
        graph = graph_of(dictionary, [a, b], [])
        assert [(flow.source, flow.target, flow.objects) for flow in graph.flows] == [
            (PurePosixPath("a.ddd.json"), PurePosixPath("b.ddd.json"), ("Speed",)),
            (PurePosixPath("b.ddd.json"), PurePosixPath("a.ddd.json"), ("Torque",)),
        ]

    def test_a_module_that_did_not_load_takes_part_in_no_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        broken = a_module("z.ddd.json", loaded=False)
        dictionary = a_dictionary(objects=(an_object("Speed", "A", "B"),))
        graph = graph_of(dictionary, [a, b, broken], [])
        assert graph.modules == (a, b, broken)
        assert graph.flows == (
            Flow(PurePosixPath("a.ddd.json"), PurePosixPath("b.ddd.json"), ("Speed",), ()),
        )

    def test_a_consumer_equal_to_the_owner_is_skipped(self) -> None:
        """A component cannot be its own consumer: an object owned by A that also lists A
        among its consumers still makes only the flow to a real reader."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Speed", "A", "A", "B"),))
        graph = graph_of(dictionary, [a, b], [])
        assert [(flow.source, flow.target) for flow in graph.flows] == [
            (PurePosixPath("a.ddd.json"), PurePosixPath("b.ddd.json"))
        ]

    def test_an_owner_naming_no_module_makes_no_flow(self) -> None:
        """A component the dictionary names but no module has is ignored."""
        b = a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Speed", "Ghost", "B"),))
        graph = graph_of(dictionary, [b], [])
        assert graph.flows == ()
        assert graph.modules == (b,)

    def test_a_consumer_naming_no_module_makes_no_flow_for_it(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Speed", "A", "Ghost", "B"),))
        graph = graph_of(dictionary, [a, b], [])
        assert [(flow.source, flow.target) for flow in graph.flows] == [
            (PurePosixPath("a.ddd.json"), PurePosixPath("b.ddd.json"))
        ]


class TestDisagreements:
    """Which finding colours which flow, and with which object: a finding of one module whose note
    locates a second colours each flow between the two that carries the object it names, or every
    flow between them when it names none, and the worst sets the flow's severity."""

    def test_a_disagreement_colours_its_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json", "component.interface[0].definition", notes=(a_note_at("a.ddd.json"),)
            )
        ]
        index = declaring({"a.ddd.json": ("Speed",), "b.ddd.json": ("Speed",)})
        graph = graph_of(dictionary, [a, b], findings, index=index)
        assert graph.flows[0].disagreements == (
            Disagreement("Speed", "definition-mismatch", Severity.ERROR, "they disagree"),
        )
        assert graph.flows[0].severity is Severity.ERROR

    def test_a_disagreement_on_a_structured_variable_colours_its_flow(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input"), declared("Inlet", "input")),),
            objects=(an_object("Speed", "A", "B"),),
            instances=(an_instance("Inlet", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json", "component.interface[1].volatile", notes=(a_note_at("a.ddd.json"),)
            )
        ]
        index = declaring({"b.ddd.json": ("Speed", "Inlet")})
        (flow,) = graph_of(dictionary, [a, b], findings, index=index).flows
        assert [d.object for d in flow.disagreements] == ["Inlet"]
        assert flow.severity is Severity.ERROR

    def test_a_disagreement_is_named_by_its_place_not_its_position_among_those_kept(self) -> None:
        """B reads a structure, then ``Other`` of a type nobody declares, which the analysis drops -
        it is in the index, where B writes it, and not among the dictionary's declarations of B -
        then ``Speed``, which disagrees, then ``Temp``. The finding points into the third
        declaration B writes, ``Speed``; the third the analysis kept is ``Temp``."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(
                a_component(
                    "B",
                    declared("Inlet", "input"),
                    declared("Speed", "input"),
                    declared("Temp", "input"),
                ),
            ),
            objects=(an_object("Speed", "A", "B"), an_object("Temp", "A", "B")),
            instances=(an_instance("Inlet", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json", "component.interface[2].definition", notes=(a_note_at("a.ddd.json"),)
            )
        ]
        index = declaring({"b.ddd.json": ("Inlet", "Other", "Speed", "Temp")})
        (flow,) = graph_of(dictionary, [a, b], findings, index=index).flows
        assert [d.object for d in flow.disagreements] == ["Speed"]

    def test_a_disagreement_read_by_its_place_stays_on_the_flow_that_carries_its_object(
        self,
    ) -> None:
        """Past ``Other``, dropped, the second declaration the analysis kept of B is its own local
        ``Mine``, which no flow carries: read by position, the disagreement would leave every flow,
        and the arrow would read as agreeing."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input"), declared("Mine", "local")),),
            objects=(an_object("Speed", "A", "B"), an_object("Mine", "B", local=True)),
        )
        findings = [
            a_finding(
                "b.ddd.json", "component.interface[1].definition", notes=(a_note_at("a.ddd.json"),)
            )
        ]
        index = declaring({"b.ddd.json": ("Other", "Speed", "Mine")})
        (flow,) = graph_of(dictionary, [a, b], findings, index=index).flows
        assert [d.object for d in flow.disagreements] == ["Speed"]
        assert flow.severity is Severity.ERROR

    def test_the_worst_severity_wins(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json",
                "component.interface[0].definition",
                severity=Severity.WARNING,
                notes=(a_note_at("a.ddd.json"),),
                message="storage",
            ),
            a_finding(
                "b.ddd.json",
                "component.interface[0].definition",
                severity=Severity.ERROR,
                notes=(a_note_at("a.ddd.json"),),
                message="definition",
            ),
        ]
        graph = graph_of(dictionary, [a, b], findings)
        assert len(graph.flows[0].disagreements) == 2
        assert graph.flows[0].severity is Severity.ERROR

    @pytest.mark.parametrize(
        ("severities", "worst"),
        [
            # "info" sorts before "warning" as a word and after it as a severity.
            ((Severity.INFO, Severity.WARNING, Severity.INFO), Severity.WARNING),
            # And "info" is the greatest of these three names, which the worst is not.
            ((Severity.INFO, Severity.ERROR, Severity.INFO), Severity.ERROR),
        ],
    )
    def test_the_worst_is_read_by_rank_and_by_neither_place_nor_name(
        self, severities: tuple[Severity, ...], worst: Severity
    ) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json",
                "component.interface[0].definition",
                severity=severity,
                notes=(a_note_at("a.ddd.json"),),
                message=message,
            )
            for severity, message in zip(severities, ("first", "second", "third"), strict=True)
        ]
        (flow,) = graph_of(dictionary, [a, b], findings).flows
        assert len(flow.disagreements) == 3
        assert flow.severity is worst

    def test_a_finding_with_no_note_is_not_a_disagreement(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [a_finding("b.ddd.json", "component.interface[0].definition")]
        graph = graph_of(dictionary, [a, b], findings)
        assert graph.flows[0].disagreements == ()
        assert graph.flows[0].severity is None

    def test_a_note_pointing_outside_the_modules_is_not_a_disagreement(self) -> None:
        """A note may locate a shared types file, which is never a module of its own."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json",
                "component.interface[0].definition",
                notes=(a_note_at("types.ddd.json"),),
            )
        ]
        graph = graph_of(dictionary, [a, b], findings)
        assert graph.flows[0].disagreements == ()

    def test_a_note_with_no_location_is_not_a_disagreement(self) -> None:
        """A note can be plain text with nowhere it points, which locates no module either."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json", "component.interface[0].definition", notes=(("a plain remark", None),)
            )
        ]
        graph = graph_of(dictionary, [a, b], findings)
        assert graph.flows[0].disagreements == ()

    def test_an_unresolved_declaration_index_still_colours_with_no_object(self) -> None:
        """A place B writes no declaration at - the tenth of two - names nothing."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input"), declared("Torque", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json", "component.interface[9].definition", notes=(a_note_at("a.ddd.json"),)
            )
        ]
        index = declaring({"b.ddd.json": ("Speed", "Torque")})
        graph = graph_of(dictionary, [a, b], findings, index=index)
        disagreement = graph.flows[0].disagreements[0]
        assert disagreement.object is None
        assert graph.flows[0].severity is Severity.ERROR

    def test_a_finding_not_on_a_declaration_still_colours_with_no_object(self) -> None:
        """The pointer resolution can fail before an index is even in view - an empty pointer
        names no ``interface`` entry at all - and the disagreement still carries, unnamed."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [a_finding("b.ddd.json", "", notes=(a_note_at("a.ddd.json"),))]
        index = declaring({"b.ddd.json": ("Speed",)})
        graph = graph_of(dictionary, [a, b], findings, index=index)
        disagreement = graph.flows[0].disagreements[0]
        assert disagreement.object is None

    def test_a_finding_placed_nowhere_still_colours_with_no_object(self) -> None:
        """A finding with no location points into no declaration, whatever the index records."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(objects=(an_object("Speed", "A", "B"),))
        placed_nowhere = Diagnostic(
            "definition-mismatch", Severity.ERROR, "they disagree", None, (a_note_at("a.ddd.json"),)
        )
        index = declaring({"b.ddd.json": ("Speed",)})
        graph = graph_of(
            dictionary, [a, b], [(PurePosixPath("b.ddd.json"), placed_nowhere)], index=index
        )
        assert [d.object for d in graph.flows[0].disagreements] == [None]

    def test_a_file_the_index_records_no_declaration_of_still_colours_with_no_object(
        self,
    ) -> None:
        """The object is read off what the index records of the finding's own file, and a file it
        records nothing of - one whose component the dictionary does not list either - leaves the
        object unnamed rather than failing the lookup."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "a.ddd.json", "component.interface[0].definition", notes=(a_note_at("b.ddd.json"),)
            )
        ]
        index = declaring({"b.ddd.json": ("Speed",)})
        graph = graph_of(dictionary, [a, b], findings, index=index)
        disagreement = graph.flows[0].disagreements[0]
        assert disagreement.object is None

    def test_with_no_index_a_disagreement_still_colours_with_no_object(self) -> None:
        """A revision the analysis could not index names nothing, and still draws what disagrees
        on every flow between the two files."""
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(a_component("B", declared("Speed", "input")),),
            objects=(an_object("Speed", "A", "B"),),
        )
        findings = [
            a_finding(
                "b.ddd.json", "component.interface[0].definition", notes=(a_note_at("a.ddd.json"),)
            )
        ]
        (flow,) = graph_of(dictionary, [a, b], findings, index=None).flows
        assert [d.object for d in flow.disagreements] == [None]
        assert flow.severity is Severity.ERROR

    def test_both_directions_between_one_pair(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        dictionary = a_dictionary(
            components=(
                a_component("A", declared("Torque", "input")),
                a_component("B", declared("Speed", "input")),
            ),
            objects=(an_object("Speed", "A", "B"), an_object("Torque", "B", "A")),
        )
        findings = [
            a_finding(
                "a.ddd.json", "component.interface[0].definition", notes=(a_note_at("b.ddd.json"),)
            )
        ]
        index = declaring({"a.ddd.json": ("Torque",), "b.ddd.json": ("Speed",)})
        graph = graph_of(dictionary, [a, b], findings, index=index)
        by_pair = {(flow.source, flow.target): flow for flow in graph.flows}
        a_to_b = by_pair[(PurePosixPath("a.ddd.json"), PurePosixPath("b.ddd.json"))]
        b_to_a = by_pair[(PurePosixPath("b.ddd.json"), PurePosixPath("a.ddd.json"))]
        assert a_to_b.disagreements == ()
        assert b_to_a.disagreements == (
            Disagreement("Torque", "definition-mismatch", Severity.ERROR, "they disagree"),
        )


class TestGraphOf:
    """The whole answer: no dictionary, and the order every tuple comes back in."""

    def test_no_dictionary_at_all_still_lists_the_modules(self) -> None:
        a, b = a_module("a.ddd.json", "A"), a_module("b.ddd.json", "B")
        graph = graph_of(None, [b, a], [])
        assert graph.modules == (a, b)
        assert graph.flows == ()

    def test_modules_and_flows_come_back_in_a_deterministic_order(self) -> None:
        a, b, c = (
            a_module("a.ddd.json", "A"),
            a_module("b.ddd.json", "B"),
            a_module("c.ddd.json", "C"),
        )
        dictionary = a_dictionary(objects=(an_object("X", "A", "C"), an_object("Y", "B", "A")))
        graph = graph_of(dictionary, [c, a, b], [])
        assert graph.modules == (a, b, c)
        assert graph.flows == (
            Flow(PurePosixPath("a.ddd.json"), PurePosixPath("c.ddd.json"), ("X",), ()),
            Flow(PurePosixPath("b.ddd.json"), PurePosixPath("a.ddd.json"), ("Y",), ()),
        )
