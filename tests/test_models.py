"""Tests for the pydantic contracts."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import OrderedDict
from collections.abc import Sequence
from copy import deepcopy
from datetime import date
from fractions import Fraction
from math import inf, ulp
from pathlib import Path
from typing import Annotated, Any, ClassVar, Final, Literal, Self, TypedDict

import jsonschema
import pytest
from pydantic import (
    AfterValidator,
    AliasPath,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    PlainValidator,
    RootModel,
    Tag,
    TypeAdapter,
    ValidationError,
    create_model,
    model_validator,
)
from pydantic.dataclasses import dataclass
from pydantic_core import PydanticCustomError

from conftest import (
    EXAMPLES,
    bits_member,
    checks,
    compiled,
    component,
    declare,
    messages,
    project,
    run_analysis,
    scalar_type,
    types,
    value_member,
)
from ddd.cli import schema_models
from ddd.gui.depth import MAX_DEPTH as GUI_MAX_DEPTH
from ddd.ir import DICTIONARY_FORMAT, DataDictionary
from ddd.models import (
    MAX_DIMENSIONS,
    A2lObjectOptions,
    Axis,
    Component,
    ComponentFile,
    ConstantsFile,
    Curve,
    DataObject,
    Datatype,
    Declaration,
    EnumConversion,
    IdentityConversion,
    LinearConversion,
    Map,
    Measurement,
    Member,
    Parameter,
    Project,
    ProjectFile,
    RasterDeclaration,
    RastersFile,
    ScalarType,
    SectionsFile,
    StringConversion,
    TableConversion,
    TypesFile,
    UnitsFile,
    ValueBlock,
    broadcast,
    definition_problem,
    format_shape,
    is_reserved_identifier,
    physical_range,
    round_physical,
    type_problem,
)
from ddd.models import component as component_module
from ddd.models import conversion as conversion_module
from ddd.models import kinds as kinds_module
from ddd.models import refusals as refusals_module
from ddd.models.common import (
    MAX_VALUE_DEPTH,
    InitProblem,
    first_fall,
    init_problem,
    nested_deeper_than,
)
from ddd.models.conversion import TAIL_ULPS, is_above, is_below, reads_outside
from ddd.models.kinds import Kind, Tried, Way, with_kinds
from ddd.models.objects import InitElement, InitValue
from ddd.models.refusals import TOO_LARGE, Place, _meaningful, refusals, written
from ddd.models.reserved import C11_HEADER_NAMES, C11_LIBRARY_NAMES, reserved_by_c
from ddd.value_identity import same_value

FLT_MAX = 3.4028234663852886e38


def definition(**kwargs: object) -> Measurement:
    storage: dict[str, object] = (
        {} if "typename" in kwargs else {"datatype": "uint8", "conversion": {"kind": "identity"}}
    )
    return Measurement.model_validate(
        {"name": "X", "kind": "measurement", "volatile": False, **storage, **kwargs}
    )


def declared(**definition: Any) -> DataObject:
    """A definition of any kind, validated the way a component file validates it."""
    parsed = ComponentFile.model_validate(component("A", declare("output", "X", **definition)))
    return parsed.component.interface[0].definition


class TestDatatype:
    """The core knows the storage properties; the spelling belongs to the backends."""

    @pytest.mark.parametrize(
        ("datatype", "size"),
        [
            (Datatype.BOOLEAN, 1),
            (Datatype.UINT8, 1),
            (Datatype.SINT16, 2),
            (Datatype.UINT32, 4),
            (Datatype.SINT64, 8),
            (Datatype.FLOAT32, 4),
            (Datatype.FLOAT64, 8),
        ],
    )
    def test_size(self, datatype: Datatype, size: int) -> None:
        assert datatype.size == size

    def test_the_core_does_not_know_any_output_format(self) -> None:
        assert not hasattr(Datatype.UINT16, "c_type")
        assert not hasattr(Datatype.UINT16, "a2l_type")

    def test_ranges(self) -> None:
        assert Datatype.UINT8.raw_min == 0
        assert Datatype.UINT8.raw_max == 255
        assert Datatype.SINT16.raw_min == -32768
        assert Datatype.BOOLEAN.is_integer is False
        assert Datatype.FLOAT32.is_float is True


class TestWhichWayAValueIsWrongForItsStorage:
    """One rule says which way a value is wrong for the storage it is written into, and both the
    init check and the values grid ask it (``test_analysis.py``, ``test_object_values.py``)."""

    @pytest.mark.parametrize(
        ("value", "datatype", "way"),
        [
            (True, Datatype.UINT8, InitProblem.TRUTH_VALUE),
            (False, Datatype.FLOAT64, InitProblem.TRUTH_VALUE),
            (2.5, Datatype.SINT16, InitProblem.FRACTION),
            (1.0, Datatype.UINT8, InitProblem.FRACTION),
            (1.0, Datatype.BOOLEAN, InitProblem.FRACTION),
            (0.5, Datatype.BOOLEAN, InitProblem.FRACTION),
            (300.5, Datatype.UINT8, InitProblem.FRACTION),
            (1e-50, Datatype.UINT8, InitProblem.FRACTION),
            (300, Datatype.UINT8, InitProblem.OUT_OF_RANGE),
            (-1, Datatype.UINT64, InitProblem.OUT_OF_RANGE),
            (2**64, Datatype.UINT64, InitProblem.OUT_OF_RANGE),
            (2, Datatype.BOOLEAN, InitProblem.OUT_OF_RANGE),
            (-1, Datatype.BOOLEAN, InitProblem.OUT_OF_RANGE),
            (3.5e38, Datatype.FLOAT32, InitProblem.OUT_OF_RANGE),
            (10**400, Datatype.FLOAT64, InitProblem.OUT_OF_RANGE),
            (1e-50, Datatype.FLOAT32, InitProblem.ROUNDS_TO_ZERO),
            (-1e-46, Datatype.FLOAT32, InitProblem.ROUNDS_TO_ZERO),
        ],
    )
    def test_a_value_is_wrong_in_the_first_way_that_holds_of_it(
        self, value: float, datatype: Datatype, way: InitProblem
    ) -> None:
        """A fraction is no whole count however far past the range it is, and a truth value is
        no number whatever count it stands for: each is told the one way, not two."""
        assert init_problem(value, datatype) is way

    @pytest.mark.parametrize(
        ("value", "datatype"),
        [
            (True, Datatype.BOOLEAN),
            (False, Datatype.BOOLEAN),
            (1, Datatype.BOOLEAN),
            (0, Datatype.BOOLEAN),
            (255, Datatype.UINT8),
            (-128, Datatype.SINT8),
            (2**64 - 1, Datatype.UINT64),
            (-(2**63), Datatype.SINT64),
            (3, Datatype.FLOAT32),
            (2.5, Datatype.FLOAT32),
            (-0.0, Datatype.FLOAT32),
            (FLT_MAX, Datatype.FLOAT32),
            (1e-50, Datatype.FLOAT64),
        ],
    )
    def test_a_value_its_storage_holds_as_written_has_none(
        self, value: float, datatype: Datatype
    ) -> None:
        assert init_problem(value, datatype) is None


class TestWherePointsFirstFailToRise:
    """One rule says where the points of an axis first fail to rise, each above the one before it:
    ``ddd check`` reports the points of an axis by it, and the values grid of ``ddd gui`` keeps the
    points of an axis rising by it (``test_analysis.py``, ``test_object_values.py``)."""

    @pytest.mark.parametrize(
        ("points", "at"),
        [
            ([0, 60, 50, 200], 2),
            ([0, 60, 60, 200], 2),
            ([0, 60, 140, 0], 3),
            ([3, 1, 0, -1], 1),
            ([0.5, 0.25], 1),
            ([True, True], 1),
        ],
    )
    def test_the_first_point_not_above_the_one_before_it_is_named(
        self, points: list[float], at: int
    ) -> None:
        """Below the one before it or equal to it, and the first of them alone."""
        assert first_fall(points) == at

    @pytest.mark.parametrize(
        "points",
        [[], [7], [0, 60, 140, 200], [-30, -20, -10], [0.25, 0.5, 1], [False, True]],
    )
    def test_points_each_above_the_one_before_it_have_none(self, points: list[float]) -> None:
        assert first_fall(points) is None


class TestIdentifiers:
    @pytest.mark.parametrize("name", ["int", "volatile", "_Bool", "__hidden", "a__b", "_Foo"])
    def test_reserved(self, name: str) -> None:
        assert is_reserved_identifier(name)

    @pytest.mark.parametrize(
        "name", ["size_t", "ptrdiff_t", "wchar_t", "max_align_t", "NULL", "offsetof"]
    )
    def test_the_names_stdint_brings_in_from_stddef_are_reserved(self, name: str) -> None:
        """MinGW's <stdint.h> pulls <stddef.h> in, so a variable named size_t breaks the build."""
        assert is_reserved_identifier(name)

    @pytest.mark.parametrize(
        "name", ["UINT8_WIDTH", "INT_LEAST16_WIDTH", "UINTMAX_WIDTH", "SIZE_WIDTH", "WCHAR_WIDTH"]
    )
    def test_the_c23_width_macros_are_reserved(self, name: str) -> None:
        assert is_reserved_identifier(name)

    @pytest.mark.parametrize("name", ["ValueE", "x1", "a_b", "Speed_raw"])
    def test_allowed(self, name: str) -> None:
        assert not is_reserved_identifier(name)
        assert not is_reserved_identifier(name, file_scope=False)

    @pytest.mark.parametrize("name", ["1abc", "with space", "", "a-b"])
    def test_rejected_by_the_contract(self, name: str) -> None:
        with pytest.raises(ValidationError):
            definition(name=name)


class TestWhoKeepsANameFromAProject:
    """C11 7.1.3 reserves a name by where it is written, and DDD keeps a double underscore further
    in for the names it generates, as a rule of its own rather than of c."""

    @pytest.mark.parametrize("name", ["_speed", "_x", "_"])
    def test_a_leading_underscore_is_reserved_at_file_scope_alone(self, name: str) -> None:
        assert reserved_by_c(name, file_scope=True)
        assert is_reserved_identifier(name)
        assert not is_reserved_identifier(name, file_scope=False)

    @pytest.mark.parametrize(
        "name",
        ["time", "log", "clock", "exp", "signal", "printf", "setjmp", "va_end",
         "math_errhandling", "atomic_load", "wcstoumax"],
    )  # fmt: skip
    def test_a_name_of_the_c_library_is_reserved_at_file_scope_alone(self, name: str) -> None:
        assert reserved_by_c(name, file_scope=True)
        assert not is_reserved_identifier(name, file_scope=False)

    def test_errno_is_reserved_wherever_it_is_written(self) -> None:
        """A macro in glibc and in MinGW alike, which MinGW's own includes of the generated header
        define: a member named ``errno`` stops the generated header itself."""
        assert reserved_by_c("errno", file_scope=True)
        assert reserved_by_c("errno", file_scope=False)

    @pytest.mark.parametrize("name", ["__speed", "_Speed", "__", "_X", "_X1"])
    def test_two_leading_underscores_or_one_and_a_capital_are_reserved_everywhere(
        self, name: str
    ) -> None:
        assert reserved_by_c(name, file_scope=True)
        assert reserved_by_c(name, file_scope=False)

    @pytest.mark.parametrize("name", ["Speed__raw", "a__b", "x__"])
    def test_a_double_underscore_further_in_is_ddds_own(self, name: str) -> None:
        assert not reserved_by_c(name, file_scope=True)
        assert not reserved_by_c(name, file_scope=False)
        assert is_reserved_identifier(name)
        assert is_reserved_identifier(name, file_scope=False)

    @pytest.mark.parametrize("name", ["int", "uint16_t", "size_t", "UINT16_MAX", "NULL"])
    def test_a_keyword_and_what_stdint_h_brings_in_are_reserved_everywhere(self, name: str) -> None:
        assert reserved_by_c(name, file_scope=False)

    @pytest.mark.parametrize(
        "name",
        ["total", "strength", "string", "memory", "isotope", "tomato", "cerf", "memcpy_s", "gets"],
    )
    def test_neither_the_future_directions_nor_annex_k_nor_c99s_gets_is_refused(
        self, name: str
    ) -> None:
        """The library's future directions reserve prefixes that would take ordinary words, Annex K
        reserves its names only for a program using one of them, and ``gets`` left the library in
        C11."""
        assert not is_reserved_identifier(name)

    def test_the_table_cannot_be_changed_under_the_judge(self) -> None:
        """The judge reads a set made once of the table: a table that could still be written to
        would publish names the judge no longer refuses, or the other way round."""
        table: Any = C11_LIBRARY_NAMES
        with pytest.raises(TypeError):
            table["time"] = frozenset()
        assert all(isinstance(names, frozenset) for names in C11_LIBRARY_NAMES.values())

    def test_the_names_of_the_library_are_those_of_c11s_clause_7_header_by_header(self) -> None:
        """Spelled out header by header, as Annex B lists the functions with external linkage, with
        ``errno`` and the names an implementation may make a macro instead: a name misspelt or
        left out of the table is one a project may take, which the comparison of spellings turns
        red where a count alone would not."""
        spelled = {
            "complex": (
                "cacos cacosf cacosl casin casinf casinl catan catanf catanl ccos ccosf ccosl "
                "csin csinf csinl ctan ctanf ctanl cacosh cacoshf cacoshl casinh casinhf "
                "casinhl catanh catanhf catanhl ccosh ccoshf ccoshl csinh csinhf csinhl ctanh "
                "ctanhf ctanhl cexp cexpf cexpl clog clogf clogl cabs cabsf cabsl cpow cpowf "
                "cpowl csqrt csqrtf csqrtl carg cargf cargl cimag cimagf cimagl conj conjf "
                "conjl cproj cprojf cprojl creal crealf creall"
            ),
            "ctype": (
                "isalnum isalpha isblank iscntrl isdigit isgraph islower isprint ispunct "
                "isspace isupper isxdigit tolower toupper"
            ),
            "errno": "errno",
            "fenv": (
                "feclearexcept fegetexceptflag feraiseexcept fesetexceptflag fetestexcept "
                "fegetround fesetround fegetenv feholdexcept fesetenv feupdateenv"
            ),
            "inttypes": "imaxabs imaxdiv strtoimax strtoumax wcstoimax wcstoumax",
            "locale": "setlocale localeconv",
            "math": (
                "acos acosf acosl asin asinf asinl atan atanf atanl atan2 atan2f atan2l cos "
                "cosf cosl sin sinf sinl tan tanf tanl acosh acoshf acoshl asinh asinhf asinhl "
                "atanh atanhf atanhl cosh coshf coshl sinh sinhf sinhl tanh tanhf tanhl exp "
                "expf expl exp2 exp2f exp2l expm1 expm1f expm1l frexp frexpf frexpl ilogb "
                "ilogbf ilogbl ldexp ldexpf ldexpl log logf logl log10 log10f log10l log1p "
                "log1pf log1pl log2 log2f log2l logb logbf logbl modf modff modfl scalbn "
                "scalbnf scalbnl scalbln scalblnf scalblnl cbrt cbrtf cbrtl fabs fabsf fabsl "
                "hypot hypotf hypotl pow powf powl sqrt sqrtf sqrtl erf erff erfl erfc erfcf "
                "erfcl lgamma lgammaf lgammal tgamma tgammaf tgammal ceil ceilf ceill floor "
                "floorf floorl nearbyint nearbyintf nearbyintl rint rintf rintl lrint lrintf "
                "lrintl llrint llrintf llrintl round roundf roundl lround lroundf lroundl "
                "llround llroundf llroundl trunc truncf truncl fmod fmodf fmodl remainder "
                "remainderf remainderl remquo remquof remquol copysign copysignf copysignl nan "
                "nanf nanl nextafter nextafterf nextafterl nexttoward nexttowardf nexttowardl "
                "fdim fdimf fdiml fmax fmaxf fmaxl fmin fminf fminl fma fmaf fmal "
                "math_errhandling"
            ),
            "setjmp": "setjmp longjmp",
            "signal": "signal raise",
            "stdarg": "va_copy va_end",
            "stdatomic": (
                "atomic_init atomic_thread_fence atomic_signal_fence atomic_is_lock_free "
                "atomic_store atomic_store_explicit atomic_load atomic_load_explicit "
                "atomic_exchange atomic_exchange_explicit atomic_compare_exchange_strong "
                "atomic_compare_exchange_strong_explicit atomic_compare_exchange_weak "
                "atomic_compare_exchange_weak_explicit atomic_fetch_add "
                "atomic_fetch_add_explicit atomic_fetch_sub atomic_fetch_sub_explicit "
                "atomic_fetch_or atomic_fetch_or_explicit atomic_fetch_xor "
                "atomic_fetch_xor_explicit atomic_fetch_and atomic_fetch_and_explicit "
                "atomic_flag_test_and_set atomic_flag_test_and_set_explicit atomic_flag_clear "
                "atomic_flag_clear_explicit"
            ),
            "stdio": (
                "remove rename tmpfile tmpnam fclose fflush fopen freopen setbuf setvbuf "
                "fprintf fscanf printf scanf snprintf sprintf sscanf vfprintf vfscanf vprintf "
                "vscanf vsnprintf vsprintf vsscanf fgetc fgets fputc fputs getc getchar putc "
                "putchar puts ungetc fread fwrite fgetpos fseek fsetpos ftell rewind clearerr "
                "feof ferror perror"
            ),
            "stdlib": (
                "atof atoi atol atoll strtod strtof strtold strtol strtoll strtoul strtoull "
                "rand srand aligned_alloc calloc free malloc realloc abort atexit at_quick_exit "
                "exit _Exit getenv quick_exit system bsearch qsort abs labs llabs div ldiv "
                "lldiv mblen mbtowc wctomb mbstowcs wcstombs"
            ),
            "string": (
                "memcpy memmove strcpy strncpy strcat strncat memcmp strcmp strcoll strncmp "
                "strxfrm memchr strchr strcspn strpbrk strrchr strspn strstr strtok memset "
                "strerror strlen"
            ),
            "threads": (
                "call_once cnd_broadcast cnd_destroy cnd_init cnd_signal cnd_timedwait cnd_wait "
                "mtx_destroy mtx_init mtx_lock mtx_timedlock mtx_trylock mtx_unlock thrd_create "
                "thrd_current thrd_detach thrd_equal thrd_exit thrd_join thrd_sleep thrd_yield "
                "tss_create tss_delete tss_get tss_set"
            ),
            "time": (
                "clock difftime mktime time timespec_get asctime ctime gmtime localtime strftime"
            ),
            "uchar": "mbrtoc16 c16rtomb mbrtoc32 c32rtomb",
            "wchar": (
                "fwprintf fwscanf swprintf swscanf vfwprintf vfwscanf vswprintf vswscanf "
                "vwprintf vwscanf wprintf wscanf fgetwc fgetws fputwc fputws fwide getwc "
                "getwchar putwc putwchar ungetwc wcstod wcstof wcstold wcstol wcstoll wcstoul "
                "wcstoull wcscpy wcsncpy wmemcpy wmemmove wcscat wcsncat wcscmp wcscoll wcsncmp "
                "wcsxfrm wmemcmp wcschr wcscspn wcspbrk wcsrchr wcsspn wcsstr wcstok wmemchr "
                "wcslen wmemset wcsftime btowc wctob mbsinit mbrlen mbrtowc wcrtomb mbsrtowcs "
                "wcsrtombs"
            ),
            "wctype": (
                "iswalnum iswalpha iswblank iswcntrl iswdigit iswgraph iswlower iswprint "
                "iswpunct iswspace iswupper iswxdigit iswctype wctype towlower towupper "
                "towctrans wctrans"
            ),
        }
        assert set(C11_LIBRARY_NAMES) == set(spelled)
        for header, names in spelled.items():
            assert C11_LIBRARY_NAMES[header] == frozenset(names.split()), header
        assert set(C11_LIBRARY_NAMES) <= C11_HEADER_NAMES
        assert sum(len(names) for names in C11_LIBRARY_NAMES.values()) == 528


class TestConversions:
    def test_the_conversion_is_required_beside_a_datatype(self) -> None:
        """The identity is derivable, which is exactly why it is asked for: raw equalling
        physical is an engineering claim, and a forgotten scaling displays raw counts."""
        payload = {"name": "X", "datatype": "uint8", "kind": "measurement", "volatile": False}
        with pytest.raises(ValidationError, match="comes with a 'conversion'"):
            Measurement.model_validate(payload)

    def test_an_empty_object_is_the_identity(self) -> None:
        assert isinstance(definition(conversion={}).conversion, IdentityConversion)

    def test_kind_is_inferred_for_linear(self) -> None:
        conversion = definition(conversion={"factor": 0.5}).conversion
        assert isinstance(conversion, LinearConversion)
        assert conversion.factor == 0.5
        assert conversion.offset == 0.0

    def test_kind_is_inferred_for_enum(self) -> None:
        variable = definition(conversion={"name": "E", "enumerators": {"A": 0, "B": 1}})
        conversion = variable.conversion
        assert isinstance(conversion, EnumConversion)
        assert conversion.values == (0, 1)
        assert [e.name for e in conversion.enumerators] == ["A", "B"]

    def test_factor_zero_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="factor must not be zero"):
            definition(conversion={"kind": "linear", "factor": 0})

    def test_duplicate_enumerator_name_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="duplicate enumerator"):
            definition(
                conversion={
                    "kind": "enum",
                    "name": "E",
                    "enumerators": [{"name": "A", "value": 0}, {"name": "A", "value": 1}],
                }
            )

    def test_enum_needs_an_integer_datatype(self) -> None:
        with pytest.raises(ValidationError, match="requires an integer datatype"):
            Measurement.model_validate(
                {
                    "kind": "measurement",
                    "name": "X",
                    "datatype": "float32",
                    "volatile": False,
                    "conversion": {"kind": "enum", "name": "E", "enumerators": {"A": 0}},
                }
            )

    def test_physical_conversion(self) -> None:
        conversion = LinearConversion(factor=0.25, offset=-40.0)
        assert conversion.to_physical(4) == -39.0

    def test_a_string_conversion_is_spelled_with_its_kind(self) -> None:
        """A string has no key of its own to be inferred from, so ``{}`` stays the identity."""
        from ddd.models import StringConversion

        parsed = definition(conversion={"kind": "string"}, dimensions=[8])
        assert isinstance(parsed.conversion, StringConversion)
        assert parsed.conversion.describe() == "string"
        assert isinstance(definition(conversion={}).conversion, IdentityConversion)

    def test_a_string_conversion_takes_no_other_key(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            definition(conversion={"kind": "string", "factor": 2}, dimensions=[8])

    def test_a_string_is_the_identity_on_one_byte(self) -> None:
        """Compared as written, ranged as its datatype, and one byte reads as nothing."""
        from ddd.models import StringConversion, conversion_identity, physical_range, raw_reading

        conversion = StringConversion(kind="string")
        assert conversion.to_physical(86) == 86
        assert conversion_identity(conversion) == {"kind": "string"}
        assert physical_range(conversion, 0, 255) == (0, 255)
        assert raw_reading(conversion, 86) is None

    def test_an_enum_spells_its_enumerators_in_order(self) -> None:
        """One spelling for every finding that shows an enumerator list."""
        parsed = definition(
            conversion={"kind": "enum", "name": "E", "enumerators": {"B": 1, "A": 0, "C": 15}}
        )
        assert isinstance(parsed.conversion, EnumConversion)
        assert parsed.conversion.spell_enumerators() == "B=1, A=0, C=15"
        assert parsed.conversion.spell_enumerators(parsed.conversion.enumerators[1:]) == "A=0, C=15"


class TestATableConversion:
    """A table of raw values and the physical values they stand for, the a2l's ``COMPU_TAB``."""

    CURVE: ClassVar[dict[str, Any]] = {
        "interpolate": True,
        "points": [[0, -40], [1024, 25], [2048, 60], [4095, 150]],
        "default": -40,
    }
    """A sensor's curve, as the design states one."""

    STEPS: ClassVar[dict[str, Any]] = {"interpolate": False, "points": [[1, 10], [2, 30], [5, 20]]}
    """Values that stand alone: nothing is read between two of them, and no default is stated."""

    @staticmethod
    def table(**stated: Any) -> TableConversion:
        return TableConversion.model_validate(stated)

    @staticmethod
    def refused(tree: Path, conversion: object) -> tuple[str, str]:
        """Where the loader refuses ``conversion`` on a ``uint16``, below its definition, and what
        it says: its one finding. An infinity is written as the literal that reads as one."""
        stating = component("A", declare("local", "X", "uint16", conversion=conversion))
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": json.dumps(stating).replace("Infinity", "1e999"),
            },
        )
        assert dictionary is None
        (found,) = bag
        assert found.check == "schema"
        assert found.location.pointer is not None
        return found.location.pointer.removeprefix("component.interface[0].definition."), (
            found.message
        )

    @pytest.mark.parametrize("kind", [{}, {"kind": "table"}], ids=["left-out", "stated"])
    def test_the_kind_is_said_by_the_points(self, kind: dict[str, str]) -> None:
        conversion = definition(datatype="uint16", conversion={**kind, **self.CURVE}).conversion
        assert isinstance(conversion, TableConversion)
        assert conversion.points == ((0, -40), (1024, 25), (2048, 60), (4095, 150))
        assert conversion.interpolate is True
        assert conversion.default == -40

    def test_no_default_is_none(self) -> None:
        assert self.table(**self.STEPS).default is None
        assert self.table(**self.STEPS, default=None).default is None

    @pytest.mark.parametrize(
        ("left_out", "pointer"),
        [("points", "conversion.points"), ("interpolate", "conversion.interpolate")],
    )
    def test_each_half_is_required_and_either_says_the_kind(
        self, tree: Path, left_out: str, pointer: str
    ) -> None:
        """``interpolate`` has no default: whether a tool reads between the points is a fact of the
        curve, and neither answer is one to guess."""
        stated = {key: value for key, value in self.CURVE.items() if key != left_out}
        assert self.refused(tree, stated) == (pointer, "Field required")

    def test_no_other_key_is_taken(self, tree: Path) -> None:
        pointer, message = self.refused(tree, {**self.CURVE, "factor": 2})
        assert (pointer, message) == (
            "conversion.factor",
            "Extra inputs are not permitted (got: 2)",
        )

    def test_reading_between_points_takes_two(self, tree: Path) -> None:
        one = {"interpolate": True, "points": [[0, 1]]}
        assert self.refused(tree, one) == (
            "conversion.points",
            "a conversion table that interpolates needs at least two points (got: [[0, 1]])",
        )
        assert self.table(interpolate=False, points=[[0, 1]]).points == ((0, 1),)

    @pytest.mark.parametrize(
        ("points", "said"),
        [
            pytest.param(
                [[0, 1], [1024, 2], [512, 3], [100, 4]], "[1] is 1024 and [2] is 512", id="falling"
            ),
            pytest.param([[0, 1], [7, 2], [7.0, 3]], "[1] is 7 and [2] is 7", id="repeated"),
            pytest.param([[4095, 1], [0, 2]], "[0] is 4095 and [1] is 0", id="the-first-pair"),
        ],
    )
    def test_the_raw_values_rise(self, tree: Path, points: list[Any], said: str) -> None:
        """The first pair that does not is named: a table copied with its raw values falling is
        told which way they run."""
        assert self.refused(tree, {"interpolate": True, "points": points}) == (
            "conversion.points",
            f"the raw values of a conversion table must rise strictly: {said} "
            f"(got: {json.dumps(points)})",
        )

    @pytest.mark.parametrize(
        ("points", "pointer", "said"),
        [
            pytest.param([], "", "Input should have at least 1 item, not 0 (got: [])", id="none"),
            pytest.param([[0]], "[0][1]", "Field required", id="no-physical-value"),
            pytest.param(
                [[0, 1, 2]],
                "[0]",
                "Input should have at most 2 items, not 3 (got: [0, 1, 2])",
                id="three-numbers",
            ),
            pytest.param([["0", 1]], "[0][0]", 'Input should be a number (got: "0")', id="text"),
            pytest.param([[0, True]], "[0][1]", "Input should be a number (got: true)", id="truth"),
            pytest.param(
                [[0, 2**64]], "[0][1]", f"does not fit 64 bits (got: {2**64})", id="past-64-bits"
            ),
            pytest.param([[0, inf]], "[0][1]", TOO_LARGE, id="infinite"),
        ],
    )
    def test_a_point_is_two_numbers(
        self, tree: Path, points: list[Any], pointer: str, said: str
    ) -> None:
        """Each number as it is written: text and a truth value are none, where a limit reads
        ``"0"`` as 0 and ``true`` as 1."""
        assert self.refused(tree, {"interpolate": False, "points": points}) == (
            f"conversion.points{pointer}",
            said,
        )

    @pytest.mark.parametrize("value", ["-40", False], ids=["text", "truth"])
    def test_the_default_is_a_number(self, tree: Path, value: object) -> None:
        assert self.refused(tree, {**self.STEPS, "default": value}) == (
            "conversion.default",
            f"Input should be a number (got: {json.dumps(value)})",
        )

    @pytest.mark.parametrize("value", ["true", 1], ids=["text", "count"])
    def test_whether_to_interpolate_is_a_truth_value(self, tree: Path, value: object) -> None:
        pointer, message = self.refused(tree, {**self.CURVE, "interpolate": value})
        assert (pointer, message) == (
            "conversion.interpolate",
            f"Input should be a valid boolean (got: {json.dumps(value)})",
        )

    def test_a_table_holds_what_the_a2l_can_count(self) -> None:
        """The count of a ``COMPU_TAB`` is a whole number of two bytes."""
        most = self.table(interpolate=False, points=[(raw, 0) for raw in range(65535)])
        assert len(most.points) == 65535
        with pytest.raises(ValidationError, match="should have at most 65535 items"):
            self.table(interpolate=False, points=[(raw, 0) for raw in range(65536)])

    def test_a_table_of_its_points_alone_needs_an_integer_datatype(self) -> None:
        """A stored float is almost never exactly a point, and a truth value has no room for
        points: the rule of an enum, whose values stand alone as these do."""
        for datatype in ("float32", "boolean"):
            with pytest.raises(ValidationError) as refused:
                definition(datatype=datatype, conversion=self.STEPS)
            (error,) = refused.value.errors()
            assert error["msg"] == (
                "Value error, a conversion table without interpolation requires an integer "
                f"datatype, got '{datatype}'"
            )
        assert definition(datatype="uint8", conversion=self.STEPS).datatype is Datatype.UINT8

    @pytest.mark.parametrize("datatype", ["float32", "boolean", "sint16"])
    def test_an_interpolated_table_sits_on_any_datatype(self, datatype: str) -> None:
        line = {"interpolate": True, "points": [[0, 1], [1, 3]]}
        assert definition(datatype=datatype, conversion=line).datatype is Datatype(datatype)

    def test_a_reading_at_a_point_is_the_number_written_there(self) -> None:
        curve = self.table(interpolate=True, points=[[0, -40], [10, 2.5], [2**64 - 1, 2**64 - 1]])
        assert [curve.to_physical(raw) for raw in (0, 10, 2**64 - 1)] == [-40, 2.5, 2**64 - 1]
        assert isinstance(curve.to_physical(0), int)
        assert isinstance(curve.to_physical(2**64 - 1), int)

    @pytest.mark.parametrize(
        ("raw", "reading"),
        [(512, -7.5), (1536, 42.5), (0.5, -39.96826171875), (4094, 149.95603321934538)],
    )
    def test_a_reading_between_two_points_is_on_the_line_through_them(
        self, raw: float, reading: float
    ) -> None:
        curve = self.table(**self.CURVE)
        assert curve.to_physical(raw) == reading
        assert curve.covers(raw)

    def test_the_line_is_worked_out_on_the_numbers_as_written(self) -> None:
        """In floats the line from -0.1 to 0.7 crosses zero below it, and an init there would be
        told to lie past a limit of 0."""
        assert -0.1 + (1 - 0) * (0.7 - -0.1) / (8 - 0) == -1.3877787807814457e-17
        curve = self.table(interpolate=True, points=[[0, -0.1], [8, 0.7]])
        assert curve.to_physical(1) == 0
        assert not reads_outside(curve, 1, 0, 1)

    @pytest.mark.parametrize("raw", [-1, 4096, 1e30])
    def test_a_raw_value_past_the_points_reads_as_the_default(self, raw: float) -> None:
        curve = self.table(**self.CURVE)
        assert curve.to_physical(raw) == -40
        assert not curve.covers(raw)
        silent = self.table(interpolate=True, points=self.CURVE["points"])
        assert silent.to_physical(raw) is None
        assert not silent.covers(raw)

    def test_a_table_that_does_not_interpolate_reads_its_points_alone(self) -> None:
        steps = self.table(**self.STEPS)
        assert [steps.to_physical(raw) for raw in range(7)] == [None, 10, 30, None, None, 20, None]
        assert [steps.covers(raw) for raw in range(7)] == [False, True, True] + [False] * 2 + [
            True,
            False,
        ]
        told = self.table(**self.STEPS, default=0)
        assert [told.to_physical(raw) for raw in range(7)] == [0, 10, 30, 0, 0, 20, 0]

    def test_a_truth_value_is_the_count_it_stands_for(self) -> None:
        """What the init of a ``boolean`` states: at a point, and between two of them, where no
        text of it is a number."""
        at = self.table(interpolate=True, points=[[0, 5], [1, 10]])
        assert at.to_physical(True) == 10
        between = self.table(interpolate=True, points=[[-1, 0], [3, 8]])
        assert between.to_physical(True) == 4

    def test_the_range_is_the_span_of_the_outputs_as_written(self) -> None:
        """In whole numbers where they are whole, so that a limit is held to them exactly, and
        without the default, which no tool writes."""
        low, high = physical_range(self.table(**self.CURVE), 0, 65535)
        assert (low, high) == (-40, 150)
        assert isinstance(low, int)
        assert isinstance(high, int)
        inside = self.table(interpolate=False, points=[[0, 3], [1, 0.1], [2, 7.5]], default=99)
        assert physical_range(inside, 0, 255) == (0.1, 7.5)

    @pytest.mark.parametrize(
        ("stated", "said"),
        [
            pytest.param(CURVE, "table(4 points, interpolate=true, default=-40)", id="default"),
            pytest.param(STEPS, "table(3 points, interpolate=false)", id="no-default"),
            pytest.param(
                {**STEPS, "default": 0},
                "table(3 points, interpolate=false, default=0)",
                id="a-default-of-zero",
            ),
            pytest.param(
                {"interpolate": False, "points": [[0, 1]], "default": 2.0},
                "table(1 point, interpolate=false, default=2)",
                id="one-point",
            ),
        ],
    )
    def test_it_is_described_in_a_length_that_does_not_grow(
        self, stated: dict[str, Any], said: str
    ) -> None:
        assert self.table(**stated).describe() == said

    CHANGED: ClassVar[dict[str, dict[str, Any]]] = {
        "a-physical-value": {"points": [[0, -40], [1024, 25], [2048, 61], [4095, 150]]},
        "a-raw-value": {"points": [[0, -40], [1024, 25], [2049, 60], [4095, 150]]},
        "a-point-more": {"points": [[0, -40], [1024, 25], [2048, 60], [4095, 150], [4096, 151]]},
        "the-default": {"default": -41},
        "no-default": {"default": None},
        "whether-it-interpolates": {"interpolate": False},
    }

    def test_two_spellings_of_one_table_are_one_conversion(self) -> None:
        """A number is what it is equal to: ``60`` and ``60.0`` are one, in the check, in a
        delivery and in the panel of ``ddd gui``, which groups by a text."""
        points = [[0.0, -40.0], [1024, 25], [2048.0, 60.0], [4095, 150]]
        spelled = {"kind": "table", "interpolate": True, "points": points, "default": -40.0}
        mine, theirs = self.table(**self.CURVE), self.table(**spelled)
        assert conversion_module.conversion_identity(mine) == (
            conversion_module.conversion_identity(theirs)
        )
        assert conversion_module.conversion_interface_value(mine) == (
            conversion_module.conversion_interface_value(theirs)
        )
        assert same_value("conversion", json.dumps(self.CURVE)) == (
            same_value("conversion", json.dumps(spelled))
        )

    @pytest.mark.parametrize("change", CHANGED.values(), ids=CHANGED)
    def test_a_table_that_differs_in_anything_is_another_conversion(
        self, change: dict[str, Any]
    ) -> None:
        changed = {**self.CURVE, **change}
        mine, theirs = self.table(**self.CURVE), self.table(**changed)
        for identity in (
            conversion_module.conversion_identity,
            conversion_module.conversion_interface_value,
        ):
            assert identity(mine) != identity(theirs)
        assert same_value("conversion", json.dumps(self.CURVE)) != (
            same_value("conversion", json.dumps(changed))
        )

    def test_two_whole_numbers_past_2_53_stay_two(self) -> None:
        """The double nearest each is one number, and neither is it."""
        one, other = (
            {"interpolate": False, "points": [[raw, 0]]} for raw in (2**53 + 1, 2**53 + 2)
        )
        assert same_value("conversion", json.dumps(one)) != (
            same_value("conversion", json.dumps(other))
        )

    def test_the_reading_of_a_raw_value_is_its_physical_one(self) -> None:
        """Beside the raw value ``ddd list`` and the hover state, rounded as a limit is; the
        default's for a raw value no point covers, and none where the table states none."""
        curve = self.table(**self.CURVE)
        assert conversion_module.raw_reading(curve, 2048, "degC") == "= 60 degC"
        assert conversion_module.raw_reading(curve, 4094, "degC") == "= 149.956033219 degC"
        assert conversion_module.raw_reading(curve, 9999, "degC") == "= -40 degC"
        steps = self.table(**self.STEPS)
        assert conversion_module.raw_reading(steps, 2) == "= 30"
        assert conversion_module.raw_reading(steps, 3) is None
        off = self.table(interpolate=False, points=[[3, 0]])
        assert conversion_module.raw_reading(off, 3, "rpm") == "= 0 rpm"

    def test_a_raw_value_with_no_reading_is_outside_no_limit(self) -> None:
        """The check tells such a value on its own, by :meth:`TableConversion.covers`."""
        steps = self.table(**self.STEPS)
        assert not reads_outside(steps, 3, 0, 1)
        assert reads_outside(steps, 2, 0, 29)
        assert not reads_outside(steps, 2, 0, 30)
        assert reads_outside(self.table(interpolate=False, points=[[3, 0]]), 3, 1, 30)

    @pytest.mark.parametrize(
        ("outputs", "found"),
        [
            pytest.param([1, 2, 3], None, id="rising"),
            pytest.param([3, 2, 1], None, id="falling"),
            pytest.param([1], None, id="one-point"),
            pytest.param([1, 3, 2, 0], (1, 2), id="up-then-down"),
            pytest.param([3, 1, 2], (1, 2), id="down-then-up"),
            pytest.param([1, 2, 2, 3], (1, 2), id="level"),
            pytest.param([5, 5], (0, 1), id="level-from-the-start"),
        ],
    )
    def test_an_interpolated_physical_value_names_one_raw_one_where_the_outputs_run_one_way(
        self, outputs: list[float], found: tuple[int, int] | None
    ) -> None:
        points = list(enumerate(outputs))
        padded = [*points, (len(points), outputs[-1] + 1)] if len(points) == 1 else points
        table = self.table(interpolate=True, points=padded)
        assert table.ambiguous_points() == found

    @pytest.mark.parametrize(
        ("outputs", "found"),
        [
            pytest.param([1, 3, 2, 0], None, id="in-any-order"),
            pytest.param([1], None, id="one-point"),
            pytest.param([1, 3, 2, 3.0, 2], (1, 3), id="the-first-repeated"),
        ],
    )
    def test_a_physical_value_of_a_point_names_it_where_no_other_states_it(
        self, outputs: list[float], found: tuple[int, int] | None
    ) -> None:
        table = self.table(interpolate=False, points=list(enumerate(outputs)))
        assert table.ambiguous_points() == found

    def test_a_long_init_under_a_long_table_is_read_in_seconds(self) -> None:
        """A raw value is looked up by halving the points, not by walking them: walked, these
        100,000 readings of 65,535 points take minutes."""
        table = self.table(interpolate=True, points=[(raw, raw) for raw in range(0, 131070, 2)])
        started = time.perf_counter()
        assert sum(1 for raw in range(100_000) if table.to_physical(raw) == raw) == 100_000
        assert time.perf_counter() - started < 20


class TestLimits:
    def test_derived_from_datatype_and_conversion(self) -> None:
        limits = Measurement.model_validate(
            {
                "kind": "measurement",
                "name": "X",
                "datatype": "sint16",
                "volatile": False,
                "conversion": {"factor": 0.1},
            }
        ).physical_limits()
        assert limits.min == pytest.approx(-3276.8)
        assert limits.max == pytest.approx(3276.7)

    def test_a_uint64_under_factor_1_holds_both_ends_of_its_raw_range(self) -> None:
        """Twelve digits stated 1.84467440737e+19, 9.6e6 under what 2^64 - 1 counts read."""
        limits = definition(datatype="uint64", conversion={"factor": 1}).physical_limits()
        assert limits.min <= 0
        assert Fraction(limits.max) >= 18446744073709551615

    def test_a_sint64_under_factor_1_holds_both_ends_of_its_raw_range(self) -> None:
        limits = definition(datatype="sint64", conversion={"factor": 1}).physical_limits()
        assert Fraction(limits.min) <= -(2**63)
        assert Fraction(limits.max) >= 2**63 - 1

    def test_a_uint32_under_two_to_the_minus_ten_holds_its_top_count(self) -> None:
        """4194303.99902 is below 4194303.9990234375, the physical value of 2^32 - 1 counts."""
        limits = definition(datatype="uint32", conversion={"factor": 2.0**-10}).physical_limits()
        assert limits.max >= 4194303.9990234375
        assert limits.max == 4194303.9990234375

    def test_a_sint32_in_q16_16_holds_its_top_count(self) -> None:
        limits = definition(datatype="sint32", conversion={"factor": 2.0**-16}).physical_limits()
        assert limits.max >= 32767.99998474121
        assert limits.min <= -32768.0

    def test_a_whole_number_is_never_made_a_float_by_the_rounding_of_a_reading(self) -> None:
        """The largest uint64 count is exact as an int and wrong by one as a float."""
        assert round_physical(18446744073709551615) == 18446744073709551615
        limits = definition(datatype="uint64").physical_limits()
        assert (limits.min, limits.max) == (0, 18446744073709551615)

    def test_a_float32_under_the_identity_stops_at_flt_max(self) -> None:
        limits = definition(datatype="float32", conversion={}).physical_limits()
        assert (limits.min, limits.max) == (-FLT_MAX, FLT_MAX)
        assert limits.max == 3.4028234663852886e38

    def test_a_float64_under_the_identity_stops_at_dbl_max(self) -> None:
        limits = definition(datatype="float64", conversion={}).physical_limits()
        assert (limits.min, limits.max) == (-sys.float_info.max, sys.float_info.max)

    def test_a_float64_under_factor_1_never_rounds_to_infinity(self) -> None:
        limits = definition(datatype="float64", conversion={"factor": 1}).physical_limits()
        assert limits.max == sys.float_info.max
        assert limits.min == -sys.float_info.max

    def test_a_float32_under_factor_1_does_not_pass_flt_max(self) -> None:
        limits = definition(datatype="float32", conversion={"factor": 1}).physical_limits()
        assert limits.max == FLT_MAX

    def test_a_short_decimal_still_reads_as_it_was_written(self) -> None:
        """The tail of the arithmetic is not outward rounding: 255 counts of 0.03 are 7.65."""
        assert definition(conversion={"factor": 0.03}).physical_limits().max == 7.65
        assert (
            definition(datatype="sint16", conversion={"factor": 0.1}).physical_limits().max
            == 3276.7
        )

    def test_a_short_decimal_may_sit_inward_of_the_float_by_the_tail_alone(self) -> None:
        """32767 counts of 0.1 compute 3276.7000000000003 and state 3276.7: inward, and by no
        more than the tail of the arithmetic (TAIL_ULPS units in the last place)."""
        product = 32767 * 0.1
        stated = definition(datatype="sint16", conversion={"factor": 0.1}).physical_limits().max
        assert stated == 3276.7
        assert 0 < product - stated <= TAIL_ULPS * ulp(product)

    def test_an_end_further_than_the_tail_from_its_short_decimal_is_kept(self) -> None:
        """1000000000000003 is 24 units in the last place from 1e15: digits, not a tail."""
        low, high = physical_range(LinearConversion(factor=1.0), 0, 1000000000000003)
        assert (low, high) == (0, 1000000000000003.0)

    @pytest.mark.parametrize(
        ("units", "kept"), [(0, False), (1, False), (4, False), (5, True), (6, True)]
    )
    def test_an_end_is_a_tail_up_to_four_units_in_the_last_place_from_its_short_decimal(
        self, units: int, kept: bool
    ) -> None:
        """Four units are the tail of the arithmetic and the short decimal is stated; a fifth
        is digits, and the float is kept."""
        stated = 3276.7
        end = stated + units * ulp(stated)
        assert physical_range(LinearConversion(factor=1.0, offset=end), 0, 0) == (
            (end, end) if kept else (stated, stated)
        )

    def test_the_outward_end_stays_within_the_tolerance_of_the_old_one(self) -> None:
        """Baselines archived at twelve digits still compare clean."""
        for datatype, factor in (("uint64", 1), ("uint32", 2.0**-10), ("sint32", 2.0**-16)):
            high = (
                definition(datatype=datatype, conversion={"factor": factor}).physical_limits().max
            )
            old = float(f"{high:.12g}")
            assert not is_above(old, high)
            assert not is_below(old, high)

    def test_the_tolerance_is_one_part_in_1e11(self) -> None:
        """One unit in the twelfth significant digit of a number starting with 1, and never less
        than a unit of any other: 9e-6 under 1e6 is the same number, 1.1e-5 under it is not, where a
        tolerance of 1e-9 would take up to 1e-3 for the arithmetic. At the top of a ``uint64`` it
        spans 1.8e8 counts, which is why ``limits-out-of-range`` holds a limit to an integer's raw
        end exactly."""
        assert not is_below(1e6 - 0.9e-5, 1e6)
        assert is_below(1e6 - 1.1e-5, 1e6)
        top = 18446744073709551615
        assert not is_below(top - 10**8, top)
        assert is_below(top - 2 * 10**8, top)

    @pytest.mark.parametrize(
        ("conversion", "value", "spanned"),
        [
            pytest.param(LinearConversion(factor=1e-3, offset=1e7), 0.0, False, id="offset-1e10"),
            pytest.param(LinearConversion(factor=1e-3, offset=1e9), 0.0, True, id="offset-1e12"),
            pytest.param(LinearConversion(factor=1.0), 5e10, False, id="count-5e10"),
            pytest.param(LinearConversion(factor=1.0), 2e11, True, id="count-2e11"),
            pytest.param(
                LinearConversion(factor=1e-3, offset=9.5e7),
                4294967295 * 1e-3 + 9.5e7,
                False,
                id="value-9.9e10",
            ),
            pytest.param(
                LinearConversion(factor=1e-3, offset=9.8e7),
                4294967295 * 1e-3 + 9.8e7,
                True,
                id="value-1.02e11",
            ),
        ],
    )
    def test_the_largest_term_spans_a_whole_step_only_past_1e11_of_them(
        self, conversion: LinearConversion, value: float, spanned: bool
    ) -> None:
        """A step under a value is a narrowing while the count, the value and the offset, each in
        steps of the factor, stay under 1e11 in magnitude, and the tolerance spans it past that: a
        ``uint32``'s top count with a factor of 1e-3 and an offset of 9.8e7 keeps the count (4.3e9
        steps) and the offset (9.8e10) under it, and the value (1.02e11) past it."""
        step = conversion.factor
        scale = conversion_module.largest_term(conversion, value)
        assert is_below(value - step, value, scale=scale) is not spanned

    def test_the_largest_term_is_what_the_sum_was_computed_of(self) -> None:
        """The count times the factor - the value less the offset - or the offset, of a linear
        conversion; the value itself of any other."""
        terms = conversion_module.largest_term
        top = 127 * 0.7 - 88.9
        assert top == -1.4210854715202004e-14
        assert terms(LinearConversion(factor=0.7, offset=-88.9), top) == 88.9
        assert terms(LinearConversion(factor=2.0, offset=1.0), 7.0) == 6.0
        assert terms(IdentityConversion(), -3.5) == 3.5

    def test_negative_factor_swaps_the_limits(self) -> None:
        limits = definition(conversion={"factor": -1.0}).physical_limits()
        assert (limits.min, limits.max) == (-255.0, 0.0)

    def test_explicit_limits_win(self) -> None:
        assert definition(limits={"min": 0, "max": 10}).physical_limits().as_tuple() == (0.0, 10.0)

    def test_inverted_limits_are_rejected(self) -> None:
        with pytest.raises(ValidationError, match="greater than max"):
            definition(limits={"min": 10, "max": 0})


class TestTheReadingOfAnInitAgainstALimit:
    """``reads_outside``: an init's reading weighed against limits with the tolerance of the
    magnitudes that produce it, the count times the factor, the offset and the limit."""

    @pytest.mark.parametrize(
        ("factor", "offset", "count", "low", "high"),
        [(0.7, -2.1, 3, 0, 10), (0.01, -273.15, 27315, -273.15, 0), (0.1, -0.3, 3, -0.3, 0)],
    )
    def test_a_reading_that_cancels_to_a_limit_of_zero_is_on_it(
        self, factor: float, offset: float, count: int, low: float, high: float
    ) -> None:
        """The sums are -4.44e-16, 5.68e-14 and 5.55e-17: the tails of terms near 2.1, 273.15 and
        0.3, which a tolerance relative to the sum alone, as ``is_below`` takes it, misses."""
        conversion = LinearConversion(factor=factor, offset=offset)
        reading = conversion.to_physical(count)
        assert reading != 0
        assert is_below(reading, low) or is_above(reading, high)
        assert not reads_outside(conversion, count, low, high)

    def test_a_reading_past_a_limit_by_more_than_the_tail_is_outside(self) -> None:
        conversion = LinearConversion(factor=0.7, offset=-2.1)
        assert reads_outside(conversion, 2, 0, 10)
        assert reads_outside(conversion, 18, 0, 10)
        assert not reads_outside(conversion, 17, 0, 10)

    def test_a_whole_reading_nothing_computed_is_weighed_exactly(self) -> None:
        """A count past at the top of a ``uint64``, which a relative tolerance spans, and four past
        a ``uint32``'s."""
        identity = IdentityConversion()
        assert reads_outside(identity, 18446744073709551615, 0, 18446744073709551614)
        assert reads_outside(identity, 4294967295, 0, 4294967291)
        assert not reads_outside(identity, 4294967291, 0, 4294967291)
        assert reads_outside(identity, True, 0, 0)

    def test_a_value_the_identity_reads_as_written_is_weighed_on_its_own_magnitude(self) -> None:
        """Nothing cancelled, so nothing larger than the value and the limit is in play."""
        identity = IdentityConversion()
        assert reads_outside(identity, 1e-12, -1, 0)
        assert not reads_outside(identity, 3276.7000000000003, 0, 3276.7)

    def test_a_reading_the_arithmetic_overflows_is_outside(self) -> None:
        """An infinite reading against finite limits: its distance to a limit and the tolerance
        taken of the product are both infinite, and no comparison of the two calls it outside."""
        degf = LinearConversion(factor=1.8, offset=32)
        assert reads_outside(degf, 1e308, -100, 500)
        assert reads_outside(degf, -1e308, -100, 500)
        assert reads_outside(LinearConversion(factor=1e300), 1e10, 0, 1)

    def test_a_reading_is_said_with_the_words_that_lead_to_it(self) -> None:
        """``raw_reading`` says a number or a name after an ``=``, and a reading past the largest
        float, which no number spells, in words, on either side, never python's ``inf``."""
        from ddd.models import raw_reading

        degf = LinearConversion(factor=1.8, offset=32)
        assert raw_reading(degf, 100, "degF") == "= 212 degF"
        assert raw_reading(degf, 1e308, "degF") == "which reads past the largest float"
        assert raw_reading(degf, -1e308, "degF") == "which reads below the lowest float"
        state = EnumConversion.model_validate(
            {"kind": "enum", "name": "S", "enumerators": {"S_OK": 0, "S_FAULT": 15}}
        )
        assert raw_reading(state, 15) == "= S_FAULT"
        assert raw_reading(state, 14) is None
        assert raw_reading(IdentityConversion(), 1e308) is None

    def test_the_limits_own_magnitude_is_one_of_them(self) -> None:
        """1 count of 1 above 1 reads 2: a limit one and a half tolerances under it is past the
        tolerance of the terms, each 1, and inside that of the limit's own magnitude, about 2."""
        conversion = LinearConversion(factor=1.0, offset=1.0)
        tolerance = conversion_module.RELATIVE_TOLERANCE
        assert not reads_outside(conversion, 1, 0, 2.0 - 1.5 * tolerance)
        assert reads_outside(conversion, 1, 0, 2.0 - 2.5 * tolerance)

    @pytest.mark.parametrize("top", [4294967295, 2147483647], ids=["uint32", "sint32"])
    def test_one_count_past_a_limit_of_zero_is_outside_at_the_top_of_32_bits(
        self, top: int
    ) -> None:
        """Under 0.1 and the offset that takes the top count to 0, the terms near 4.3e8 and 2.1e8
        hide ``top`` x 1e-11 counts, under one; at 1e-9 they would hide 4 counts of a ``uint32`` and
        2 of a ``sint32``."""
        conversion = LinearConversion(factor=0.1, offset=-(top * 0.1))
        assert not reads_outside(conversion, top, 0, 0)
        assert reads_outside(conversion, top - 1, 0, 0)

    def test_the_tolerance_is_the_one_relative_tolerance(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Read at the call, so a narrower constant narrows this weighing as well."""
        conversion = LinearConversion(factor=0.7, offset=-2.1)
        monkeypatch.setattr(conversion_module, "RELATIVE_TOLERANCE", 0.0)
        assert reads_outside(conversion, 3, 0, 10)


class TestArraysAndInit:
    def test_dimensions_and_size(self) -> None:
        variable = definition(datatype="uint16", dimensions=[3, 4])
        assert variable.declared_shape == (3, 4)
        assert format_shape(variable.declared_shape) == "[3][4]"

    def test_scalar_init_is_broadcast(self) -> None:
        variable = definition(dimensions=[2, 2], init=7)
        assert broadcast(variable.init, variable.declared_shape) == ((7, 7), (7, 7))

    def test_nested_init_is_kept(self) -> None:
        variable = definition(dimensions=[2], init=[1, 2])
        assert broadcast(variable.init, variable.declared_shape) == (1, 2)

    def test_the_shape_of_an_init_is_not_a_contract_rule(self) -> None:
        """A wrong shape is ``init-invalid`` in the analysis, not a schema error here.

        Only part of the answer is written in the file - a curve takes its shape from an
        axis another declaration owns - so the analysis checks every kind in one place; see
        ``test_analysis.py``.
        """
        assert definition(dimensions=[2], init=[1, 2, 3]).init == (1, 2, 3)
        assert definition(init=[1, 2]).init == (1, 2)

    def test_zero_dimension_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            definition(dimensions=[0])


class TestInitIsWrittenAsItIsMeant:
    """A number in a list init is a number, and nothing that merely looks like one.

    The whole init has a text arm - a string object's init is its text - so pydantic picks
    that arm for a quoted value at the top level and the question never arises there. One
    level down there is no text arm, and every arm of ``InitScalar`` is strict so that the
    union does not fall back to reading words: ``"1"`` is not the number, ``"on"`` is not
    ``true``, and both are refused where the specification, the docstring and the published
    schema all say text does not belong.
    """

    @pytest.mark.parametrize("written", ["1", " 1 ", "1_0", "on", "true", "1.5", "1e2"])
    def test_a_quoted_value_in_a_list_is_refused(self, tree: Path, written: str) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", dimensions=[2], init=[written, written])
                ),
            },
        )
        assert dictionary is None
        assert set(checks(bag)) == {"schema"}
        expected = (
            "definition.init[0]: error[schema]: Input should be a number, a boolean or an array "
            f"(got: {json.dumps(written)})"
        )
        assert expected in messages(bag), messages(bag)

    def test_a_word_in_a_list_is_not_read_as_a_truth_value(self, tree: Path) -> None:
        """``["on", "off"]`` on a ``uint8[2]`` does not render as ``{ 1U, 0U }``."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", dimensions=[2], init=["on", "off"])
                ),
            },
        )
        assert dictionary is None
        assert "definition.init[1]: error[schema]:" in messages(bag), messages(bag)
        assert '"off"' in messages(bag), messages(bag)

    def test_a_quoted_number_is_still_text_at_the_top_level(self) -> None:
        assert definition(init="12").init == "12"

    @pytest.mark.parametrize(
        ("datatype", "written"),
        [
            ("float64", [1, 2]),
            ("float64", [1.5, 2.5]),
            ("float32", [1.5, 2]),
            ("uint8", [1, 2]),
            ("boolean", [True, False]),
        ],
    )
    def test_a_number_written_as_a_number_still_loads(
        self, tree: Path, datatype: str, written: list[Any]
    ) -> None:
        """Strictness is about the spelling, not about the arm: a whole number on a float
        type matches the integer arm and is as good an init as ever."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", datatype, dimensions=[2], init=written)
                ),
            },
        )
        assert dictionary is not None, messages(bag)
        assert checks(bag) == []

    def test_a_json_boolean_on_an_integer_datatype_is_read_as_written_and_refused(
        self, tree: Path
    ) -> None:
        """``true`` is a truth value in every mode, so it reaches the analysis as written rather
        than as the count 1 - and the analysis refuses a truth value on a number."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "uint8", init=True)),
            },
        )
        assert dictionary is not None, messages(bag)
        (written,) = [entry.init for entry in dictionary.objects]
        assert written is True
        assert checks(bag) == ["init-invalid"]
        assert "init value true is written as a truth value" in messages(bag)


class TestContractStrictness:
    def test_unknown_keys_are_rejected(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            definition(typo=1)

    def test_component_requires_a_name(self) -> None:
        with pytest.raises(ValidationError):
            ComponentFile.model_validate({"component": {"interface": []}})

    def test_definitions_are_hashable(self) -> None:
        assert len({definition(), definition()}) == 1

    def test_blank_condition_becomes_none(self) -> None:
        model = ComponentFile.model_validate(
            {
                "component": {
                    "name": "C",
                    "interface": [
                        {
                            "scope": "output",
                            "condition": "   ",
                            "definition": {
                                "kind": "measurement",
                                "name": "X",
                                "datatype": "uint8",
                                "conversion": {},
                                "volatile": False,
                            },
                        }
                    ],
                }
            }
        )
        assert model.component.interface[0].condition is None

    def test_a_condition_may_not_end_in_a_backslash(self) -> None:
        """A trailing backslash splices the next generated line into the ``#if``."""
        with pytest.raises(ValidationError, match="cannot end in a backslash"):
            ComponentFile.model_validate(
                {
                    "component": {
                        "name": "C",
                        "interface": [
                            {
                                "scope": "output",
                                "condition": "defined(FEAT_X) \\",
                                "definition": {
                                    "kind": "measurement",
                                    "name": "X",
                                    "datatype": "uint8",
                                    "conversion": {},
                                    "volatile": False,
                                },
                            }
                        ],
                    }
                }
            )

    @pytest.mark.parametrize("condition", ["defined(FEAT_X) ??/", "defined(FEAT_X) ??/ \t"])
    def test_a_condition_may_not_end_in_the_trigraph_of_a_backslash(self, condition: str) -> None:
        """``??/`` is a backslash to a compiler that reads trigraphs, as C11 does under the CI
        flags, so it splices the next generated line into the ``#if`` as a trailing backslash does -
        whitespace after it included, which is stripped before it is written."""
        with pytest.raises(ValidationError) as refused:
            ComponentFile.model_validate(
                component("C", declare("output", "X", condition=condition))
            )
        assert refused.value.errors()[0]["msg"] == (
            "Value error, a condition cannot end in '??/', a backslash to a compiler that reads "
            "trigraphs, which would splice the line after the '#if' into it"
        )

    def test_the_trigraph_of_a_backslash_short_of_the_end_splices_nothing(self) -> None:
        """Only a line's last character joins the next line to it."""
        parsed = ComponentFile.model_validate(
            component("C", declare("output", "X", condition="defined(A) && '??/' != 0"))
        )
        assert parsed.component.interface[0].condition == "defined(A) && '??/' != 0"

    def test_a_trailing_trigraph_splices_the_next_line_into_the_if(self, tmp_path: Path) -> None:
        """The premise of the refusal, run: under the CI flags ``??/`` at the end of the ``#if``
        line joins the declaration after it to the expression, where the compiler stops."""
        unit = (
            "extern int Other;\n"
            "#if defined(FEAT_X){}\nextern int Value;\n#endif /* defined(FEAT_X){} */\n"
        )
        spliced = compiled(tmp_path, unit.format(" ??/", " ??/"))
        assert spliced.returncode != 0
        assert "missing binary operator before token" in spliced.stderr
        assert "extern" in spliced.stderr
        assert compiled(tmp_path, unit.format("", "")).returncode == 0, "the control compiles"

    def test_json_schema_is_generated(self) -> None:
        for model in (ProjectFile, ComponentFile):
            schema = model.model_json_schema()
            assert schema["type"] == "object"
            assert schema["additionalProperties"] is False


PREPROCESSOR_PRELUDE = "#define F(...) 1\n"
"""What the conditions below take a build to define: ``F``, a function-like macro of any
arguments, and no other macro, so that any other identifier is an operand of value 0."""

REFUSED_CONDITIONS = [
    # Five conditions, each of which would stop gcc in a generated header.
    pytest.param(
        "defined(", "'defined' takes one identifier, bare or in parentheses", id="defined-open"
    ),
    pytest.param("A &&", "'&&' has no operand after it", id="trailing-and"),
    pytest.param("(A", "'(' is never closed", id="unclosed"),
    pytest.param("1 +", "'+' has no operand after it", id="trailing-plus"),
    pytest.param(
        "defined(A) defined(B)", "an operator is missing before 'defined'", id="two-defined"
    ),
    # The parentheses balance.
    pytest.param("(A))", "')' closes no '('", id="one-close-too-many"),
    pytest.param(") A", "')' closes no '('", id="close-first"),
    pytest.param("F(A", "'(' is never closed", id="call-unclosed"),
    pytest.param("()", "'(' has no operand after it", id="empty-parentheses"),
    pytest.param("A || (< 2)", "'(' has no operand after it", id="no-header-in-a-group"),
    # An operand at either end, and on either side of every binary operator.
    pytest.param("&& A", "'&&' has no operand before it", id="leading-and"),
    pytest.param("A && || B", "'&&' has no operand after it", id="two-operators"),
    pytest.param("(A &&)", "'&&' has no operand after it", id="operator-then-close"),
    pytest.param("!", "'!' has no operand after it", id="unary-alone"),
    pytest.param("A ?: B", "'?' has no operand after it", id="no-middle"),
    # defined takes one identifier.
    pytest.param(
        "defined", "'defined' takes one identifier, bare or in parentheses", id="defined-alone"
    ),
    pytest.param(
        "defined()", "'defined' takes one identifier, bare or in parentheses", id="defined-empty"
    ),
    pytest.param(
        "defined(1)", "'defined' takes one identifier, bare or in parentheses", id="defined-number"
    ),
    pytest.param(
        "defined(A B)", "'defined' takes one identifier, bare or in parentheses", id="defined-two"
    ),
    pytest.param(
        "defined(F(A))", "'defined' takes one identifier, bare or in parentheses", id="defined-call"
    ),
    pytest.param(
        "defined[A)", "'defined' takes one identifier, bare or in parentheses", id="defined-bracket"
    ),
    # No two operands side by side.
    pytest.param("A B", "an operator is missing before 'B'", id="two-identifiers"),
    pytest.param("1 (A)", "an operator is missing before '('", id="number-then-group"),
    pytest.param("(A)(B)", "an operator is missing before '('", id="two-groups"),
    pytest.param("F(1) 'a'", "an operator is missing before ''a''", id="call-then-character"),
    pytest.param("A !B", "an operator is missing before '!'", id="operand-then-not"),
    pytest.param("A ~B", "an operator is missing before '~'", id="operand-then-tilde"),
    pytest.param("A not B", "an operator is missing before 'not'", id="iso646-not-between"),
    pytest.param("defined(A) and", "an operator is missing before 'and'", id="iso646-trailing-and"),
    pytest.param("A and_eq B", "an operator is missing before 'and_eq'", id="iso646-and-eq"),
    pytest.param("A or_eq B", "an operator is missing before 'or_eq'", id="iso646-or-eq"),
    pytest.param("A xor_eq B", "an operator is missing before 'xor_eq'", id="iso646-xor-eq"),
    # Every token outside a macro's arguments one an #if expression holds.
    pytest.param("A = 1", "'=' is not valid in an '#if' expression", id="assignment"),
    pytest.param("A++ > 0", "'++' is not valid in an '#if' expression", id="increment"),
    pytest.param("--A", "'--' is not valid in an '#if' expression", id="decrement"),
    pytest.param('"x" == A', "'\"x\"' is not valid in an '#if' expression", id="string-first"),
    pytest.param('A == "x"', "'\"x\"' is not valid in an '#if' expression", id="string-after"),
    pytest.param('A == L"x"', "'L\"x\"' is not valid in an '#if' expression", id="string-prefixed"),
    pytest.param("A.B", "'.' is not valid in an '#if' expression", id="member"),
    pytest.param("1.0", "'.' is not valid in an '#if' expression", id="fraction"),
    pytest.param("A[0]", "'[' is not valid in an '#if' expression", id="subscript"),
    pytest.param("A \\ B", "'\\' is not valid in an '#if' expression", id="stray-backslash"),
    # No universal character name, but in a literal: of an ASCII letter, a control character, half a
    # surrogate pair, and past the last character.
    pytest.param("CFG_\\u0041", "'\\' is not valid in an '#if' expression", id="ascii-by-number"),
    pytest.param("CFG_\\u009f", "'\\' is not valid in an '#if' expression", id="control-by-number"),
    pytest.param("CFG_\\ud800", "'\\' is not valid in an '#if' expression", id="half-a-pair"),
    pytest.param("CFG_\\U00110000", "'\\' is not valid in an '#if' expression", id="past-the-last"),
    # As written, which reads one number up to the operator, and no character beside its quote.
    pytest.param(
        "A == 1'000 && B != U'\N{GREATER-THAN OR EQUAL TO}' C",
        "an operator is missing before 'C'",
        id="after-digit-separators-and-a-character",
    ),
    # Nor one that a macro's arguments or a header's name hold in the parentheses after a word.
    pytest.param(
        "not (F(\N{GREATER-THAN OR EQUAL TO})) B",
        "an operator is missing before 'B'",
        id="after-a-call-in-a-word-s-parentheses",
    ),
    pytest.param(
        "not (__has_include(<\N{GREATER-THAN OR EQUAL TO}.h>)) B",
        "an operator is missing before 'B'",
        id="after-a-header-in-a-word-s-parentheses",
    ),
    # Where one is right, a word of <iso646.h> is the operator, and is named as it is written.
    pytest.param(
        "UNIT == U'\N{DEGREE SIGN}' not (CFG_A)",
        "an operator is missing before 'not'",
        id="iso646-word-with-no-operator",
    ),
    pytest.param(
        "UNIT == U'\N{DEGREE SIGN}' and (CFG_A and)",
        "'and' has no operand after it",
        id="iso646-word-with-no-operand-after",
    ),
    pytest.param(
        "or UNIT == U'\N{DEGREE SIGN}'",
        "'or' has no operand before it",
        id="iso646-word-with-no-operand-before",
    ),
    pytest.param(
        "UNIT == U'\N{DEGREE SIGN}' and (CFG_A and_eq 2)",
        "'and_eq' is not valid in an '#if' expression",
        id="iso646-assignment",
    ),
    pytest.param(
        "and_eq UNIT == U'\N{DEGREE SIGN}'",
        "'and_eq' is not valid in an '#if' expression",
        id="iso646-assignment-first",
    ),
    # Nothing left open, a macro's arguments included.
    pytest.param("'A' == 'B", "a character constant is never closed", id="character-unclosed"),
    pytest.param("F(')", "a character constant is never closed", id="character-unclosed-in-call"),
    pytest.param('F(")', "a string literal is never closed", id="string-unclosed-in-call"),
    pytest.param("__has_include(<sensor.h", "a header name is never closed", id="header-unclosed"),
    pytest.param(
        '__has_include("sensor.h', "a header name is never closed", id="quoted-header-unclosed"
    ),
    pytest.param(
        "F(__has_include(<a'b.h>))",
        "a character constant is never closed",
        id="no-header-in-arguments",
    ),
    # The problem of a number is said as C23 reads its digit separators.
    pytest.param("1'000 >", "'>' has no operand after it", id="after-digit-separators"),
    # Neither reading of a trigraph an expression.
    pytest.param("A ??= B", "'?' has no operand after it", id="trigraph-either-way"),
]
"""Each with the problem its refusal names, and each one gcc refuses whether it reads trigraphs or
not, and whether ``<iso646.h>`` is included or not."""

STRAY_CHARACTERS = [
    # As a condition copied from a document or a chat brings them along.
    pytest.param(
        "CFG_A\N{GREATER-THAN OR EQUAL TO}3",
        "'\N{GREATER-THAN OR EQUAL TO}' (U+2265 GREATER-THAN OR EQUAL TO)",
        id="sign",
    ),
    pytest.param("CFG_A\N{NO-BREAK SPACE}== 1", "U+00A0 NO-BREAK SPACE", id="no-break-space"),
    pytest.param(
        "defined(CFG_A)\N{NO-BREAK SPACE}&& CFG_B",
        "U+00A0 NO-BREAK SPACE",
        id="no-break-space-after-a-parenthesis",
    ),
    pytest.param("CFG_A > 3\N{EN DASH}1", "'\N{EN DASH}' (U+2013 EN DASH)", id="dash"),
    pytest.param(
        "KIND == \N{LEFT SINGLE QUOTATION MARK}A\N{RIGHT SINGLE QUOTATION MARK}",
        "'\N{LEFT SINGLE QUOTATION MARK}' (U+2018 LEFT SINGLE QUOTATION MARK)",
        id="quotes",
    ),
    # Named where another problem would be said of what is around it.
    pytest.param("defined(CFG_A\N{NO-BREAK SPACE})", "U+00A0 NO-BREAK SPACE", id="in-defined"),
    pytest.param("defined\N{NO-BREAK SPACE}CFG_A", "U+00A0 NO-BREAK SPACE", id="after-defined"),
    pytest.param("(CFG_A &&\N{NO-BREAK SPACE}CFG_B", "U+00A0 NO-BREAK SPACE", id="unclosed"),
    pytest.param("F\N{NO-BREAK SPACE}(1)", "U+00A0 NO-BREAK SPACE", id="before-the-arguments"),
    pytest.param("F(1)\N{NO-BREAK SPACE}> 0", "U+00A0 NO-BREAK SPACE", id="after-the-arguments"),
    pytest.param(
        "__has_include(\N{NO-BREAK SPACE}<stdio.h>)", "U+00A0 NO-BREAK SPACE", id="before-a-header"
    ),
    pytest.param(
        "__has_include(<stdio.h>\N{NO-BREAK SPACE})", "U+00A0 NO-BREAK SPACE", id="after-a-header"
    ),
    # In the parentheses after a word of <iso646.h>, the operator to whoever writes one there,
    # whatever a build without the header may define a macro of that name to do with them.
    pytest.param(
        "defined(A) and (CFG_B\N{NO-BREAK SPACE}> 2)", "U+00A0 NO-BREAK SPACE", id="after-and"
    ),
    pytest.param(
        "not (CFG_A\N{GREATER-THAN OR EQUAL TO}3)",
        "'\N{GREATER-THAN OR EQUAL TO}' (U+2265 GREATER-THAN OR EQUAL TO)",
        id="after-not",
    ),
    pytest.param(
        "CFG_B == compl\t(F(1) \N{EN DASH} 1)", "'\N{EN DASH}' (U+2013 EN DASH)", id="after-compl"
    ),
    pytest.param(
        "not (\N{COMBINING ACUTE ACCENT}CFG_A)",
        "'\N{COMBINING ACUTE ACCENT}' (U+0301 COMBINING ACUTE ACCENT)",
        id="mark-after-not",
    ),
    pytest.param(
        "not (CFG_A\\u22653)",
        "'\N{GREATER-THAN OR EQUAL TO}' (U+2265 GREATER-THAN OR EQUAL TO)",
        id="after-not-by-its-number",
    ),
    pytest.param(
        "not (1'000 > CFG_A\N{GREATER-THAN OR EQUAL TO}3 && CFG_B < 2'000)",
        "'\N{GREATER-THAN OR EQUAL TO}' (U+2265 GREATER-THAN OR EQUAL TO)",
        id="after-not-between-digit-separators",
    ),
    # Between two digit separators, the first of them in a macro's arguments: to a build that knows
    # none they are the quotes of one character constant there, which holds the sign.
    pytest.param(
        "AT_LEAST(1'000) && CFG_A\N{GREATER-THAN OR EQUAL TO}3 && (CFG_B < 2'000)",
        "'\N{GREATER-THAN OR EQUAL TO}' (U+2265 GREATER-THAN OR EQUAL TO)",
        id="between-digit-separators",
    ),
    # The one that is wrong, beside one in a header's name, where any may stand.
    pytest.param(
        "not (__has_include(<\N{GREATER-THAN OR EQUAL TO}.h>) \N{EN DASH} 1)",
        "'\N{EN DASH}' (U+2013 EN DASH)",
        id="after-a-header-s-name",
    ),
    # Written by its universal character name, and one that Unicode has no name for.
    pytest.param(
        "CFG_A\\u2265 3",
        "'\N{GREATER-THAN OR EQUAL TO}' (U+2265 GREATER-THAN OR EQUAL TO)",
        id="universal-character-name",
    ),
    pytest.param(
        "CFG_A\\U000000a0> 3", "U+00A0 NO-BREAK SPACE", id="long-universal-character-name"
    ),
    pytest.param("CFG_\ue000", "U+E000", id="private-use"),
    pytest.param("CFG_\U0010fffd", "U+10FFFD", id="private-use-past-the-basic-plane"),
    pytest.param("CFG_\\U0010fffd", "U+10FFFD", id="private-use-by-its-number"),
    # C has these in an identifier, and not as its first character.
    pytest.param(
        "\N{COMBINING ACUTE ACCENT}A",
        "'\N{COMBINING ACUTE ACCENT}' (U+0301 COMBINING ACUTE ACCENT)",
        id="mark-before-a-letter",
    ),
    pytest.param(
        "1 +\\u0301",
        "'\N{COMBINING ACUTE ACCENT}' (U+0301 COMBINING ACUTE ACCENT)",
        id="mark-alone",
    ),
]
"""Conditions holding a character past ASCII that C has in no identifier, each with how its
refusal names the character. gcc refuses every one."""

TAKEN_CONDITIONS = [
    pytest.param("defined(FEATURE_X)", id="defined"),
    pytest.param("defined FEATURE_X", id="defined-bare"),
    pytest.param("defined ( FEATURE_X )", id="defined-spaced"),
    pytest.param("defined(FEATURE_X) && !defined(NO_FEATURE_X)", id="the-page"),
    pytest.param("!(defined(A) || defined(B))", id="not-either"),
    pytest.param("VERSION >= 0x0200UL", id="version"),
    pytest.param("-1 < 0 && ~0U != +0", id="unary"),
    pytest.param("A ? B : C", id="conditional"),
    pytest.param("(A, B)", id="comma"),
    pytest.param(
        "A * 2 / 2 % 3 + 1 - 1 << 1 >> 1 < 9 > 0 <= 1 >= 0 == 1 != 0 & 1 ^ 0 | A", id="binary"
    ),
    pytest.param("A\t&&\vB\f|| C", id="spaces"),
    pytest.param("F(1)", id="call"),
    pytest.param("F (A, B)", id="call-spaced"),
    pytest.param('F(&&) || F(= "x\\"" \'(\' @)', id="call-of-anything"),
    pytest.param("F((1), __has_include(< 1))", id="arguments-hold-no-header"),
    pytest.param("defined(__has_include) < 2 > 0", id="no-header-after-a-name"),
    pytest.param("((A)) || __has_include(<a'b.h>)", id="header-after-groups"),
    pytest.param("'A' == 65", id="character"),
    pytest.param("L'A' + u'A' + U'A' > '\\''", id="prefixed-characters"),
    pytest.param("__has_include(<stdio.h>)", id="has-include"),
    pytest.param('__has_include("stdio.h")', id="has-include-quoted"),
    pytest.param("F(1) || (__has_include(<a'b.h>) && __has_include(<a)b.h>))", id="headers"),
    pytest.param('__has_include("a\\")', id="quoted-header-backslash"),
    pytest.param("__has_include_next(<a'b.h>)", id="has-include-next"),
    pytest.param("defined(defined)", id="defined-defined"),
    pytest.param("and_eq", id="iso646-word-unread"),
    pytest.param("$A || caf\\u00e9 || caf\\U000000e9 || café", id="identifiers"),
    pytest.param(
        "\N{LATIN CAPITAL LETTER E WITH ACUTE}T\N{LATIN CAPITAL LETTER E WITH ACUTE}"
        " || E\N{COMBINING ACUTE ACCENT} || \\u00c9E\\u0301 || A\\u0024 || \\U0001d400",
        id="identifiers-past-ascii",
    ),
    pytest.param(
        "F(\N{GREATER-THAN OR EQUAL TO}, A\N{NO-BREAK SPACE}, (3\N{EN DASH}1), \N{EN DASH}2)",
        id="any-character-in-arguments",
    ),
    pytest.param(
        "'\N{GREATER-THAN OR EQUAL TO}' != 0 && F(\"\N{EN DASH}\", '\\u2265')",
        id="any-character-in-literals",
    ),
    pytest.param("!__has_include(<\N{EN DASH}\\u2265.h>)", id="any-character-in-a-header"),
    pytest.param("A ??! B", id="trigraph-bar"),
    pytest.param("A ??' B && ??-A", id="trigraph-caret-tilde"),
    pytest.param("'??/'' == 39", id="trigraph-backslash-escape"),
    pytest.param("F(??()", id="trigraph-bracket"),
    pytest.param("F(??))", id="trigraph-closing-bracket"),
    pytest.param("'??/' != 0", id="trigraph-unread"),
    pytest.param("A ??! and_eq", id="trigraph-read-iso646-word-unread"),
    pytest.param("F(1'a')", id="number-ended-by-a-quote"),
]
"""Each one gcc takes under ``-std=c11``, which reads trigraphs, or ``-std=gnu11``, which does
not."""

TAKEN_WITH_ISO646 = [
    pytest.param("defined(A) and defined(B)", id="iso646-and"),
    pytest.param("A or B and not C", id="iso646-or-and-not"),
    pytest.param("compl A bitand B bitor C xor D not_eq E", id="iso646-the-rest"),
    pytest.param("defined(and) and defined or", id="iso646-names-defined-takes"),
    pytest.param("defined defined and B", id="iso646-after-the-defined-defined-takes"),
    pytest.param("A and (__has_include(<a'b.h>))", id="iso646-opens-no-arguments"),
    pytest.param(
        "not (F(\N{GREATER-THAN OR EQUAL TO}) == '\N{EN DASH}')", id="iso646-and-stray-characters"
    ),
    pytest.param("A ??! B and not C", id="iso646-and-trigraphs"),
    pytest.param("'??/' != 0 and A", id="iso646-without-trigraphs"),
]
"""Each one gcc takes under ``-std=c11`` or ``-std=gnu11`` with ``<iso646.h>`` included, and
refuses without it: taken through the reading of its words as the operators they stand for."""

ISO646_WORDS = [
    "and",
    "and_eq",
    "bitand",
    "bitor",
    "compl",
    "not",
    "not_eq",
    "or",
    "or_eq",
    "xor",
    "xor_eq",
]
"""The eleven macros C95's ``<iso646.h>`` defines."""

TAKEN_IN_C23 = [
    pytest.param("u8'A' == 65", id="u8"),
    pytest.param("1'000 > 2", id="digit-separators"),
    pytest.param("__has_embed(<a'b.h>)", id="has-embed"),
]
"""Taken by a C23 preprocessor - and ``__has_embed`` by gcc 15 under every dialect - which the
compilers the suite runs on need not be."""

REFUSED_THOUGH_TAKEN = [
    pytest.param("??=A", "'?' has no operand before it", id="assertion-by-trigraph"),
    pytest.param("%:A", "'%' has no operand before it", id="assertion-by-digraph"),
    pytest.param("A || %:A(B)", "'||' has no operand after it", id="assertion-with-an-answer"),
]
"""gcc's assertions, ``#A`` spelled with the trigraph or the digraph of ``#``: an extension gcc
deprecates and still takes without ``-Wpedantic``, which the reading refuses as the plain ``#`` is
refused."""

LEFT_TO_THE_COMPILER = [
    pytest.param("A ? B", id="no-colon"),
    pytest.param("A : B", id="no-question-mark"),
    pytest.param("1e5 > 0", id="exponent"),
    pytest.param("1\N{LATIN SMALL LETTER E WITH ACUTE} > 0", id="letter-in-a-number"),
    pytest.param("08", id="octal-eight"),
    pytest.param("'' == 0", id="empty-character"),
    pytest.param("G(1)", id="call-of-no-macro"),
]
"""What the reading does not weigh: taken, and refused by gcc all the same."""


RENAMED_IN_A_CONDITION = [
    # Each time the constant is spelled, and no longer identifier holding its name.
    pytest.param("N > 2", "COUNT > 2", id="alone"),
    pytest.param(
        "defined(N) && defined N && N == 3",
        "defined(COUNT) && defined COUNT && COUNT == 3",
        id="all",
    ),
    pytest.param(
        "N_MAX + MAX_N + N2 + N$ + $N < N", "N_MAX + MAX_N + N2 + N$ + $N < COUNT", id="longer"
    ),
    pytest.param(
        "N\\u00e9 == 5 && Né == 5 && éN < N",
        "N\\u00e9 == 5 && Né == 5 && éN < COUNT",
        id="longer-by-a-letter",
    ),
    pytest.param("F(1N, 0xN) && N", "F(1N, 0xN) && COUNT", id="number"),
    # No letter of a character constant, whatever its prefix, or of a string literal.
    pytest.param("'N' == 78", "'N' == 78", id="character"),
    pytest.param(
        "L'N' == 78 && u'N' == 78 && U'N' == 78 && N",
        "L'N' == 78 && u'N' == 78 && U'N' == 78 && COUNT",
        id="prefixed-characters",
    ),
    pytest.param(
        "'\\'' + N + '\\'' == 81", "'\\'' + COUNT + '\\'' == 81", id="between-escaped-quotes"
    ),
    pytest.param('__has_include(ID("N.h")) && N', '__has_include(ID("N.h")) && COUNT', id="string"),
    pytest.param("ID('N' == 78 && N)", "ID('N' == 78 && COUNT)", id="in-arguments"),
    # No part of a header's name, which a preprocessor reads as it is written ...
    pytest.param("__has_include(<N.h>)", "__has_include(<N.h>)", id="header"),
    pytest.param('__has_include("N.h") && N', '__has_include("N.h") && COUNT', id="quoted-header"),
    pytest.param(
        "__has_include(<a/N/b.h>) && N", "__has_include(<a/N/b.h>) && COUNT", id="directory"
    ),
    # ... but in a macro's arguments, where it reads none: `ID(__has_include(<N.h>))` asks for 3.h.
    pytest.param("!ID(__has_include(<N.h>))", "!ID(__has_include(<COUNT.h>))", id="no-header"),
    pytest.param('ID(__has_include("N.h"))', 'ID(__has_include("N.h"))', id="string-for-a-header"),
    # Where a word of <iso646.h> is the operator, and where it is a name like any other.
    pytest.param("defined(N) and N > 2", "defined(COUNT) and COUNT > 2", id="iso646"),
    pytest.param(
        "not (!__has_include(<N.h>))", "not (!__has_include(<N.h>))", id="iso646-not-a-call"
    ),
    pytest.param(
        "and(N) || or(__has_include(< N))",
        "and(COUNT) || or(__has_include(< COUNT))",
        id="iso646-calls",
    ),
    pytest.param(
        "not (??-__has_include(<N.h>) + 2)",
        "not (??-__has_include(<N.h>) + 2)",
        id="iso646-with-trigraphs",
    ),
    pytest.param(
        "not (!__has_include(<N.h>) || '??/' && !N)",
        "not (!__has_include(<N.h>) || '??/' && !COUNT)",
        id="iso646-without-trigraphs",
    ),
    # Where one build with the header takes it and the first without does too, which reads other
    # tokens: the text between two digit separators, or between two quotes a trigraph escapes.
    pytest.param(
        "not (F(1'0) || __has_include(<) || F(2'0) && !N)",
        "not (F(1'0) || __has_include(<) || F(2'0) && !COUNT)",
        id="iso646-without-digit-separators",
    ),
    pytest.param(
        "not ('??/'0' == 0x2730 && !N && '??/'0' == 0x2730)",
        "not ('??/'0' == 0x2730 && !COUNT && '??/'0' == 0x2730)",
        id="iso646-with-escapes-by-trigraphs",
    ),
    # As a build reading trigraphs has it, where no other takes the condition.
    pytest.param(
        "(N ??! 4) == 7 && ??-N == -4", "(COUNT ??! 4) == 7 && ??-COUNT == -4", id="trigraphs"
    ),
    pytest.param(
        "'??/'N' == 0x274E && N", "'??/'N' == 0x274E && COUNT", id="trigraph-escapes-the-quote"
    ),
    pytest.param("'??/' && N", "'??/' && COUNT", id="trigraph-unread"),
    # The spaces around it, which the loader strips, are no letters of the name beside them.
    pytest.param("\u00a0N > 2\u3000", "\u00a0COUNT > 2\u3000", id="spaces-around"),
]
"""Each with what a rename of the constant ``N`` to ``COUNT`` makes of it, and each true in some
build, as :func:`preprocessor_says` asks one."""

RENAMED_WHERE_GCC_CANNOT_TELL = [
    # Letters that no answer of a preprocessor depends on.
    pytest.param('F("N", L"N", "\\"N") && N', 'F("N", L"N", "\\"N") && COUNT', id="strings"),
    pytest.param("F(1'N') && N", "F(1'N') && COUNT", id="number-ended-by-a-quote"),
    # C23's digit separators, which the compilers the suite runs on need not read. Read as C11 has
    # it, the text between two of them would be a character constant.
    pytest.param("1'000 * N == 3'000", "1'000 * COUNT == 3'000", id="digit-separators"),
    pytest.param(
        "ID(1'000 * N) + ID(2'000) == 5000",
        "ID(1'000 * COUNT) + ID(2'000) == 5000",
        id="between-digit-separators",
    ),
    pytest.param(
        "ID(1'000 * N) == 3000 && 'N' == 78 and ID(2'000 * N) == 6000",
        "ID(1'000 * COUNT) == 3000 && 'N' == 78 and ID(2'000 * COUNT) == 6000",
        id="iso646-between-digit-separators",
    ),
    # Beside a character C has in no identifier, which a macro's arguments may hold: gcc reads one
    # that is written as it is as a token of its own, and clang a space, by its universal character
    # name too, as a space.
    pytest.param(
        "ID(\N{NO-BREAK SPACE}N\N{EM SPACE}) > 2 && F(N\N{GREATER-THAN OR EQUAL TO}2)",
        "ID(\N{NO-BREAK SPACE}COUNT\N{EM SPACE}) > 2 && F(COUNT\N{GREATER-THAN OR EQUAL TO}2)",
        id="beside-a-character",
    ),
    pytest.param(
        "ID(\\u00A0N\\U00002003) > 2 && F(\\u00e9N\\u00e9) && N",
        "ID(\\u00A0COUNT\\U00002003) > 2 && F(\\u00e9N\\u00e9) && COUNT",
        id="beside-a-universal-character-name",
    ),
]
"""As :data:`RENAMED_IN_A_CONDITION`, held to no compiler here. gcc 15 and clang 19 were asked: of
the first two both say the same whatever becomes of the letters in the literals, and of the others
one of them tells the right text from every other, but for what stands in the arguments of ``F``,
which throws them away."""


def condition_refusal(condition: str) -> str | None:
    """The message refusing a declaration under ``condition``, or ``None`` if it is taken."""
    try:
        ComponentFile.model_validate(component("C", declare("output", "X", condition=condition)))
    except ValidationError as refused:
        return str(refused.errors()[0]["msg"])
    return None


def preprocessor_takes(
    directory: Path, condition: str, dialect: str, *, iso646: bool = False, defines: str = ""
) -> bool:
    """Whether gcc's preprocessor, under ``-std=<dialect>``, takes ``condition`` where the
    example templates write one: behind ``#if``, a declaration on the line after it, and in the
    trailer - with ``<iso646.h>`` included before it when ``iso646`` is set, and ``defines``
    after the prelude."""
    gcc = shutil.which("gcc")
    assert gcc, "no gcc on the path: what a preprocessor takes is proved by running one"
    unit = directory / f"{dialect}.c"
    included = "#include <iso646.h>\n" if iso646 else ""
    unit.write_text(
        f"{PREPROCESSOR_PRELUDE}{defines}{included}#if {condition}\nextern int Value;\n"
        f"#endif /* {condition} */\n",
        encoding="utf-8",
        newline="\n",
    )
    # What it says is not decoded: it repeats the bytes of the condition, and the encoding of the
    # console need not be theirs.
    done = subprocess.run(
        [gcc, "-E", f"-std={dialect}", str(unit), "-o", os.devnull],
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


def preprocessor_says(
    directory: Path, conditions: Sequence[tuple[str, str]], dialect: str, *, iso646: bool
) -> list[str]:
    """What gcc's preprocessor, under ``-std=<dialect>``, makes of ``#if <condition>`` for each of
    ``conditions``, where the name beside it is a macro of the value 3, as the shipped templates
    define a constant: ``yes``, ``no``, or ``refused``, which is neither the condition nor its
    contrary. A header it asks for is looked for in ``directory``."""
    gcc = shutil.which("gcc")
    assert gcc, "no gcc on the path: what a preprocessor reads is proved by running one"
    unit = directory / "unit.c"
    words = "#include <iso646.h>\n" if iso646 else "#define and(x) x\n#define or(...) 0\n"
    unit.write_text(
        f"{PREPROCESSOR_PRELUDE}{words}#define ID(x) x\n#define N\\u00e9 5\n"
        "#define HAS(x) __has_include(x)\n#define HAS_IN(x) __has_include(<x>)\n"
        + "".join(
            f"#define {constant} 3\n#if {condition}\nyes\n#elif !({condition})\nno\n#else\n"
            f"refused\n#endif\n#undef {constant}\n"
            for condition, constant in conditions
        ),
        encoding="utf-8",
        newline="\n",
    )
    done = subprocess.run(
        [gcc, "-E", "-P", f"-std={dialect}", "-I", str(directory), str(unit)],
        capture_output=True,
        check=False,
    )
    # Only what gcc complains of, which nothing here reads, is in the machine's own encoding.
    return done.stdout.decode("ascii").split()


def written_conditions() -> dict[str, str]:
    """Every condition the examples and the pages write, each with the first place it is
    written: a ``condition`` key in a json file or block, an ``#if`` in a block of c, and the
    condition a finding or an a2l comment a page shows quotes."""
    root = EXAMPLES.parent
    pages = [
        *(
            page
            for page in sorted((root / "docs").rglob("*.rst"))
            if "superpowers" not in page.parts
        ),
        root / "SPEC.md",
        root / "README.md",
    ]
    patterns = [
        re.compile(r"^\s*#if (.+)$", re.MULTILINE),
        re.compile(r"uses condition '([^']+)' while '[^']+' uses '([^']+)'"),
        re.compile(r"only present in the build when '([^']+)'"),
        re.compile(r"only present in the build when: (.+?) \*/"),
    ]
    written: dict[str, str] = {}
    for path in [*sorted(EXAMPLES.rglob("*.json")), *pages]:
        text = path.read_text(encoding="utf-8")
        where = path.relative_to(root).as_posix()
        for found in re.findall(r'"condition"\s*:\s*("(?:\\.|[^"\\])*")', text):
            written.setdefault(json.loads(found), where)
        for pattern in patterns:
            for found in pattern.findall(text):
                for condition in (found,) if isinstance(found, str) else found:
                    written.setdefault(condition, where)
    return written


class TestAConditionAPreprocessorRefuses:
    """A condition is written behind ``#if``, so one no preprocessor takes is refused, naming the
    problem: taken, it would pass every check and stop the compiler in a generated header, at a line
    nobody wrote."""

    @pytest.mark.parametrize(("condition", "problem"), REFUSED_CONDITIONS)
    def test_it_is_refused_naming_the_problem(self, condition: str, problem: str) -> None:
        assert condition_refusal(condition) == (
            f"Value error, a preprocessor refuses this condition: {problem}"
        )

    @pytest.mark.parametrize(("condition", "character"), STRAY_CHARACTERS)
    def test_a_character_c_has_in_no_identifier_is_refused_by_name(
        self, condition: str, character: str
    ) -> None:
        """By its number and Unicode's name for it: a no-break space looks like any other, and a
        dash like the minus sign. Taken, it would stop gcc in a generated header, and clang takes
        ``CFG_A`` and the sign and the ``3`` after it for the name of one macro, which no build
        defines, so that the object is left out without a word."""
        assert condition_refusal(condition) == (
            f"Value error, a preprocessor refuses this condition: {character} is not valid in an "
            "'#if' expression"
        )

    @pytest.mark.parametrize("zero_width_space", ["\N{ZERO WIDTH SPACE}", "\\u200b"])
    @pytest.mark.parametrize(
        ("condition", "problem"),
        [
            ("defined(CFG_A) {}CFG_B", "an operator is missing before '\\u200bCFG_B'"),
            ("CFG_A == 'A' L'{}'", "an operator is missing before 'L'\\u200b''"),
            ('CFG_A == "{}"', "'\"\\u200b\"' is not valid in an '#if' expression"),
            ('"{}" + 1', "'\"\\u200b\"' is not valid in an '#if' expression"),
        ],
    )
    def test_a_token_is_named_with_what_nobody_sees_written_out(
        self, condition: str, problem: str, zero_width_space: str
    ) -> None:
        """C has the zero width space in an identifier, so it is no token of its own there, and
        neither is it in a literal."""
        assert condition_refusal(condition.format(zero_width_space)) == (
            f"Value error, a preprocessor refuses this condition: {problem}"
        )

    @pytest.mark.parametrize("condition", [*TAKEN_CONDITIONS, *TAKEN_WITH_ISO646, *TAKEN_IN_C23])
    def test_what_an_if_takes_is_taken(self, condition: str) -> None:
        assert condition_refusal(condition) is None

    @pytest.mark.parametrize(("condition", "problem"), REFUSED_THOUGH_TAKEN)
    def test_gcc_s_assertions_are_refused_as_the_hash_sign_is(
        self, tmp_path: Path, condition: str, problem: str
    ) -> None:
        assert condition_refusal(condition) == (
            f"Value error, a preprocessor refuses this condition: {problem}"
        )
        assert any(preprocessor_takes(tmp_path, condition, d) for d in ("c11", "gnu11"))

    @pytest.mark.parametrize(
        ("condition", "problem"),
        [
            ("F({}) && and", "'&&' has no operand after it"),
            ("F(1'a', {})", "a character constant is never closed"),
        ],
        ids=["iso646-word", "quote-after-a-number"],
    )
    def test_one_that_holds_such_a_character_is_read_one_way(
        self, tmp_path: Path, condition: str, problem: str
    ) -> None:
        """Whoever writes ``not (CFG_A≥3)`` or ``1'000`` means the operator and the number, so
        with such a character these are read as nothing else, where gcc in C11, which knows no
        digit separators, and without ``<iso646.h>`` takes both conditions. Without one each is
        read as any build may read it."""
        assert condition_refusal(condition.format("1")) is None
        holding = condition.format("\N{GREATER-THAN OR EQUAL TO}")
        assert condition_refusal(holding) == (
            f"Value error, a preprocessor refuses this condition: {problem}"
        )
        assert preprocessor_takes(tmp_path, holding, "c11")

    @pytest.mark.parametrize("condition", LEFT_TO_THE_COMPILER)
    def test_what_it_does_not_weigh_is_taken_and_left_to_the_compiler(
        self, tmp_path: Path, condition: str
    ) -> None:
        assert condition_refusal(condition) is None
        assert not any(preprocessor_takes(tmp_path, condition, d) for d in ("c11", "gnu11"))

    @pytest.mark.parametrize(
        "condition",
        [
            *(case.values[0] for case in (*REFUSED_CONDITIONS, *STRAY_CHARACTERS)),
            "defined(FEAT_X) ??/",
        ],
    )
    def test_a_preprocessor_refuses_each_refused_one(self, tmp_path: Path, condition: str) -> None:
        for dialect in ("c11", "gnu11"):
            for iso646 in (False, True):
                assert not preprocessor_takes(tmp_path, condition, dialect, iso646=iso646), (
                    dialect,
                    iso646,
                )

    @pytest.mark.parametrize("condition", TAKEN_CONDITIONS)
    def test_a_preprocessor_takes_each_taken_one(self, tmp_path: Path, condition: str) -> None:
        assert any(preprocessor_takes(tmp_path, condition, d) for d in ("c11", "gnu11"))

    @pytest.mark.parametrize("condition", TAKEN_WITH_ISO646)
    def test_a_preprocessor_takes_each_iso646_one_with_the_header_alone(
        self, tmp_path: Path, condition: str
    ) -> None:
        assert any(
            preprocessor_takes(tmp_path, condition, d, iso646=True) for d in ("c11", "gnu11")
        )
        assert not any(preprocessor_takes(tmp_path, condition, d) for d in ("c11", "gnu11"))

    @pytest.mark.parametrize("condition", ["A{}", "{}A"], ids=["after-a-letter", "first"])
    def test_the_characters_past_ascii_of_an_identifier_are_c11_s(
        self, tmp_path: Path, condition: str
    ) -> None:
        """Every character of the basic plane, and those at both ends of each plane past it, asked
        of gcc held to C11 to the letter, whose Annex D lists them."""
        gcc = shutil.which("gcc")
        assert gcc, "no gcc on the path: what a preprocessor takes is proved by running one"
        past = [
            *range(0x80, 0xD800),
            *range(0xE000, 0x10000),
            *(
                plane + place
                for plane in range(0x10000, 0x110000, 0x10000)
                for place in (0, 1, 0xFFFC, 0xFFFD, 0xFFFE, 0xFFFF)
            ),
        ]
        asked = [condition.format(chr(point)) for point in past]
        unit = tmp_path / "unit.c"
        unit.write_text(
            "".join(f"#if {each}\n#endif\n" for each in asked), encoding="utf-8", newline="\n"
        )
        done = subprocess.run(
            [gcc, "-E", "-std=c11", "-pedantic-errors", "-fno-diagnostics-show-caret", str(unit)],
            capture_output=True,
            check=False,
        )
        lines = re.findall(rb"unit\.c:(\d+):\d+: error:", done.stderr)
        refused = {past[(int(line) - 1) // 2] for line in lines}
        said = {
            point
            for point, each in zip(past, asked, strict=True)
            if component_module._condition_problem(each) is not None
        }
        assert 0 < len(refused) < len(past)
        assert sorted(said ^ refused) == []

    @pytest.mark.parametrize(
        "condition",
        [
            "and(__has_include(< 1))",
            "and(= \N{LATIN CAPITAL LETTER E WITH ACUTE} E\N{COMBINING ACUTE ACCENT})",
        ],
        ids=["no-header", "letters-past-ascii"],
    )
    def test_a_word_of_iso646_is_a_macro_s_name_to_a_build_without_the_header(
        self, tmp_path: Path, condition: str
    ) -> None:
        """Read as written, ``and`` is an identifier like any other, which a build that does
        not include ``<iso646.h>`` may define as a function-like macro: its parenthesis then
        opens the macro's arguments, where no header name is read and any token stands."""
        assert condition_refusal(condition) is None
        defined = "#define and(...) 1\n"
        assert any(
            preprocessor_takes(tmp_path, condition, d, defines=defined) for d in ("c11", "gnu11")
        )

    def test_the_iso646_words_are_the_operators_the_header_defines(self, tmp_path: Path) -> None:
        """The eleven, expanded by gcc with ``<iso646.h>`` included, against the reading's."""
        gcc = shutil.which("gcc")
        assert gcc, "no gcc on the path: what a header defines is proved by running gcc on it"
        unit = tmp_path / "iso646.c"
        unit.write_text(
            "#include <iso646.h>\n" + " ".join(ISO646_WORDS) + "\n", encoding="utf-8", newline="\n"
        )
        done = subprocess.run(
            [gcc, "-E", "-P", "-std=c11", str(unit)], capture_output=True, text=True, check=False
        )
        assert set(component_module._ISO646) == set(ISO646_WORDS)
        read = " ".join(component_module._ISO646[word] for word in ISO646_WORDS)
        assert read == "&& &= & | ~ ! != || |= ^ ^="
        assert done.stdout.split() == read.split()

    def test_the_trigraphs_are_the_ones_a_preprocessor_replaces(self, tmp_path: Path) -> None:
        """Each of the nine, read by gcc under ``-std=c11`` in a string literal, where nothing
        but the replacement happens to it - ``??/`` twice, so that it escapes itself."""
        gcc = shutil.which("gcc")
        assert gcc, "no gcc on the path: what a preprocessor replaces is proved by running one"
        written = "??=??(??/??/??)??'??<??!??>??-"
        unit = tmp_path / "trigraphs.c"
        unit.write_text(f'const char *text = "{written}";\n', encoding="utf-8", newline="\n")
        done = subprocess.run(
            [gcc, "-E", "-P", "-std=c11", str(unit)], capture_output=True, text=True, check=False
        )
        replaced = component_module._TRIGRAPH.sub(
            lambda match: component_module._TRIGRAPHS[match[1]], written
        )
        assert replaced == "#[\\\\]^{|}~"
        assert f'const char *text = "{replaced}";' in done.stdout

    def test_a_condition_taken_as_written_is_read_once_and_one_refused_eight_times(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The readings past the first are for the conditions it refuses: every other one is
        read once, which is nearly every condition a project writes."""
        read: list[str] = []
        reading = component_module._expression_problem

        def counted(text: str, *, iso646: bool, separators: bool) -> str | None:
            read.append(text)
            return reading(text, iso646=iso646, separators=separators)

        monkeypatch.setattr(component_module, "_expression_problem", counted)
        assert condition_refusal("defined(A) && B") is None
        assert read == ["defined(A) && B"]
        read.clear()
        assert condition_refusal("A &&") is not None
        assert read == ["A &&"] * 8

    def test_the_condition_read_is_the_one_written_out(self) -> None:
        """Stripped first, of whitespace a preprocessor would refuse among its tokens."""
        parsed = ComponentFile.model_validate(
            component("C", declare("output", "X", condition="defined(A)\u3000"))
        )
        assert parsed.component.interface[0].condition == "defined(A)"

    def test_every_condition_the_examples_and_the_pages_write_is_taken(self) -> None:
        """The set :func:`written_conditions` finds is held whole, so that a condition added to an
        example or a page is read here before the set takes it in; the prose examples of the
        component page are its own examples test's."""
        written = written_conditions()
        assert set(written) == {"defined(FEATURE_X)", "defined(FEATURE_Y)"}, written
        refused = {
            condition: where
            for condition, where in written.items()
            if condition_refusal(condition) is not None
        }
        assert refused == {}


ONE_BUT_FOR_ITS_SPACES = [
    pytest.param("N > 2", "N>2", id="around-an-operator"),
    pytest.param("N > 2 && defined(N)", "N\t>\v2  &&\fdefined ( N )", id="of-any-kind"),
    pytest.param("N - -1 > 2", "N- -1>2", id="but-one-that-parts-two-operators"),
    pytest.param("TRUE + 0xE0 - N && 2 < N", "TRUE+0xE0-N&&2<N", id="beside-a-sign"),
    pytest.param("ID(N > 2)", "ID ( N>2 )", id="in-arguments"),
    pytest.param("'N' == 78 || N", "'N'==78||N", id="beside-a-character"),
    pytest.param("__has_include(<N.h>)", "__has_include ( <N.h> )", id="beside-a-header"),
    pytest.param(
        "N and (__has_include(<N.h>))",
        "N and(__has_include( <N.h> ))",
        id="beside-one-after-iso646",
    ),
    pytest.param(
        "defined(__has_include) && N", "defined(__has_include)&&N", id="beside-what-asks-for-one"
    ),
    pytest.param("N > 2 and not(N > 3)", "N>2 and not (N>3)", id="iso646"),
    pytest.param("N ??!??! 0", "N??!??!0", id="trigraphs"),
    pytest.param("'??/'' == 39", "'??/''==39", id="beside-a-trigraph-s-character"),
    pytest.param("'??/' == 4144943", "'??/'==4144943", id="beside-one-that-c11-does-not-close"),
    pytest.param("N\\u00e9 == 5", "N\\u00e9==5", id="beside-a-universal-character-name"),
]
"""Two spellings of one condition each: a preprocessor reads the same in both."""

TWO_CONDITIONS = [
    pytest.param("N > 2", "N > 3", id="number"),
    pytest.param("defined N", "definedN", id="a-space-that-ends-a-word"),
    pytest.param("0xE + N > 2", "0xE+N > 2", id="a-space-that-ends-a-number"),
    pytest.param("'  ' == 8224", "' ' == 8224", id="in-a-character"),
    pytest.param("__has_include(<a b.h>)", "__has_include(<a  b.h>)", id="in-a-header"),
    pytest.param("N and (__has_include(<a b.h>))", "N and (__has_include(<a  b.h>))", id="iso646"),
    pytest.param(
        "ID(__has_include(<a b.h>))", "ID(__has_include(<a b .h>))", id="in-a-header-of-a-macro"
    ),
    pytest.param("HAS(<a b.h>)", "HAS(<a b .h>)", id="in-a-header-that-a-macro-asks-for"),
    pytest.param("HAS_IN(a b.h)", "HAS_IN(a b .h)", id="in-one-it-writes-the-brackets-of"),
    pytest.param("ID(N > 2)", "ID(N\N{NO-BREAK SPACE}> 2)", id="copied-into-arguments"),
    pytest.param("'??/' ' == 10016", "'??/'  ' == 10016", id="in-a-trigraph-s-character"),
]
"""Two conditions each, of which a preprocessor says otherwise in some build."""


class TestTheNamesAConditionHolds:
    """What a rename of a constant rewrites in a condition, and what counts as its use of one: the
    names a preprocessor looks up as macros', read by the reading that takes the condition."""

    @pytest.mark.parametrize(
        ("condition", "renamed"), [*RENAMED_IN_A_CONDITION, *RENAMED_WHERE_GCC_CANNOT_TELL]
    )
    def test_the_constant_is_found_where_a_preprocessor_reads_it(
        self, condition: str, renamed: str
    ) -> None:
        pieces, last = [], 0
        for start, end in component_module.macro_names(condition).get("N", ()):
            pieces.extend((condition[last:start], "COUNT"))
            last = end
        assert "".join((*pieces, condition[last:])) == renamed

    @pytest.mark.parametrize(("condition", "renamed"), RENAMED_IN_A_CONDITION)
    def test_a_preprocessor_reads_the_same_after_the_rename_and_after_no_other(
        self, tmp_path: Path, condition: str, renamed: str
    ) -> None:
        """The table held to gcc: whatever it says of the condition with ``N`` defined, it says of
        the renamed one with ``COUNT`` defined, where ``N.h`` is a header and ``3.h`` is none. It
        says otherwise, in some build, of a condition left spelling the old name, and of one with
        every letter ``N`` that is a word rewritten, as a rename once did."""
        (tmp_path / "N.h").touch()
        (tmp_path / "a" / "N").mkdir(parents=True)
        (tmp_path / "a" / "N" / "b.h").touch()
        condition, renamed = condition.strip(), renamed.strip()
        every = re.sub(r"(?<![\w$])N(?![\w$])", "COUNT", condition)
        wrong = sorted({condition, every} - {renamed})
        asked = [(condition, "N"), *((text, "COUNT") for text in (renamed, *wrong))]
        said = [
            preprocessor_says(tmp_path, asked, dialect, iso646=iso646)
            for dialect in ("c11", "gnu11")
            for iso646 in (False, True)
        ]
        before, after, *others = zip(*said, strict=True)
        assert "yes" in before
        assert after == before
        assert before not in others, dict(zip(wrong, others, strict=True))

    @pytest.mark.parametrize(
        ("condition", "names"),
        [
            ("defined(A) && (B > 2 || F(C, 'D'))", ["A", "B", "F", "C"]),
            ("defined defined", []),
            ("A and not B", ["A", "B"]),
            ("defined(and) || not + or", ["and", "not", "or"]),
            ("defined(not)", ["not"]),
            ("F(\N{EN DASH}, or) && defined(not)", ["F", "or", "not"]),
            ("F(\N{EN DASH}) and not B", ["F", "B"]),
            ("F(L'a', u8'b', U\"c\", u8\"d\") || L", ["F", "L"]),
            ("1 > 0", []),
        ],
        ids=[
            "each-once",
            "defined",
            "iso646-operators",
            "iso646-names",
            "iso646-either",
            "iso646-names-beside-a-dash",
            "iso646-operators-beside-a-dash",
            "prefixes",
            "none",
        ],
    )
    def test_the_names_are_those_a_macro_may_have(self, condition: str, names: list[str]) -> None:
        """In the order each is first spelled. ``defined`` is none, wherever it stands; a word of
        ``<iso646.h>`` is one unless only a build including it takes the condition; and the prefix
        of a character constant or of a string literal is a part of it."""
        assert list(component_module.macro_names(condition)) == names

    @pytest.mark.parametrize(
        "condition",
        ["", " \t", "N >", "N > 'x", "(N", "N\n> 2", "N\N{NO-BREAK SPACE}> 2", "N\\u00a0> 2"],
    )
    def test_a_condition_no_preprocessor_takes_holds_none(self, condition: str) -> None:
        """As in a file somebody is in the middle of editing. Nothing tells its words apart."""
        assert component_module.macro_names(condition) == {}

    def test_an_identifier_is_one_however_its_characters_are_written(self) -> None:
        """As it is, by either of its universal character names or, to a build reading trigraphs, by
        one whose backslash is spelled ``??/``: one name, placed each time where it is written."""
        names = component_module.macro_names("Né + N\\u00e9 + N\\U000000E9 + N??/u00e9 ??! N")
        assert names == {"Né": [(0, 2), (5, 12), (15, 26), (29, 38)], "N": [(43, 44)]}

    def test_a_condition_is_read_once_however_often_it_is_asked_for(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Each index of a project asks for every condition in it, and an index is built at every
        analysis; read again each time, the conditions of 35,000 declarations took ten times as
        long as the rest of the index."""
        conditions = [f"defined(READ_ONCE_{number}) && N" for number in range(1000)]
        read = [component_module.macro_names(condition) for condition in conditions]
        assert [list(names) for names in read[:2]] == [["READ_ONCE_0", "N"], ["READ_ONCE_1", "N"]]
        monkeypatch.delattr(component_module, "_tokens")
        assert [component_module.macro_names(condition) for condition in conditions] == read
        kept = component_module.macro_names.cache_info().maxsize
        assert kept is not None
        assert kept >= 35_000, "asked for in turn, each would push out one that is asked for later"


class TestOneConditionButForItsSpaces:
    """Two conditions are one where a preprocessor reads the same parts in both, whichever way a
    build reads them: ``CFG_A>1`` and ``CFG_A > 1`` guard the same builds, and a delivery was
    stopped for the two blanks."""

    @staticmethod
    def one(first: str | None, second: str | None) -> bool:
        """What is said of the two, which is said of them the other way round as well."""
        said = component_module.same_condition(first, second)
        assert component_module.same_condition(second, first) is said
        return said

    @pytest.mark.parametrize(("first", "second"), ONE_BUT_FOR_ITS_SPACES)
    def test_the_spaces_between_two_parts_do_not_count(self, first: str, second: str) -> None:
        assert self.one(first, second)

    @pytest.mark.parametrize(("first", "second"), TWO_CONDITIONS)
    def test_what_a_preprocessor_reads_otherwise_does(self, first: str, second: str) -> None:
        assert not self.one(first, second)

    def test_a_preprocessor_says_the_same_of_one_and_not_of_two(self, tmp_path: Path) -> None:
        """Both tables held to gcc, in every build that the suite's gcc can make."""
        for name in ("N.h", "a b.h"):
            (tmp_path / name).touch()
        pairs = [[*case.values] for case in (*ONE_BUT_FOR_ITS_SPACES, *TWO_CONDITIONS)]
        asked = [(str(condition), "N") for pair in pairs for condition in pair]
        said = [
            preprocessor_says(tmp_path, asked, dialect, iso646=iso646)
            for dialect in ("c11", "gnu11")
            for iso646 in (False, True)
        ]
        answers = list(zip(*said, strict=True))
        ones, twos = (
            answers[: 2 * len(ONE_BUT_FOR_ITS_SPACES)],
            answers[2 * len(ONE_BUT_FOR_ITS_SPACES) :],
        )
        assert ones[::2] == ones[1::2]
        assert all("yes" in answer for answer in ones)
        assert all(first != second for first, second in zip(twos[::2], twos[1::2], strict=True))

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param("A && B", "B && A", id="turned-round"),
            pytest.param("A", "(A)", id="in-parentheses"),
            pytest.param("A", "A\N{ZERO WIDTH SPACE}", id="a-name-with-what-nobody-sees"),
            pytest.param("F(1'a 2'b)", "F(1'a  2'b)", id="a-character-to-c11"),
            pytest.param("F(1 'a' b)", "F(1'a' b)", id="two-numbers-to-c23"),
            pytest.param("0x1e - N", "0x1e-N", id="a-number-to-c"),
            pytest.param("F(<a/b>)", "F(<a / b>)", id="a-header-of-a-macro"),
            pytest.param("F(N, <a/b>)", "F(N, <a / b>)", id="its-second-argument"),
            pytest.param("N\N{LATIN SMALL LETTER E WITH ACUTE}", "N\\u00e9", id="by-its-number"),
        ],
    )
    def test_nothing_but_a_space_is_weighed(self, first: str, second: str) -> None:
        """That two conditions of other parts hold in the same builds would take a preprocessor to
        say; and a space counts where only some build reads past it. A character of a name and the
        number it has are one to a preprocessor, but not in the name of a header."""
        assert not self.one(first, second)

    def test_two_of_one_text_are_one_without_a_reading(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """As nearly all are that are compared: those of 35,000 declarations took a second."""
        monkeypatch.delattr(component_module, "compared_as")
        assert self.one("A > 1", "A > 1")

    def test_no_condition_is_one_with_none_alone(self) -> None:
        assert self.one(None, None)
        assert not self.one(None, "A")
        assert not self.one(None, "")

    @pytest.mark.parametrize(
        "space", ["\N{NO-BREAK SPACE}", "\N{IDEOGRAPHIC SPACE}"], ids=["no-break", "ideographic"]
    )
    def test_a_space_of_a_document_is_one(self, space: str) -> None:
        """A dictionary that an earlier version wrote may hold one, as clang takes it for a space
        and a description could state it: mended since, the condition is the one it was. In the
        arguments of a macro a description may state it still, and gcc stops there unless the
        macro throws them away."""
        assert self.one(f"N{space}> 2", "N > 2")
        assert self.one(f"N{space}>{space}2 and not{space}(N{space}> 3)", "N > 2 and not (N > 3)")
        assert not self.one(f"ID(N{space}> 2)", "ID(N > 2)")
        assert not self.one(f"N{space}> 2", "N > 3")
        assert not self.one(f"ID('{space}')", "ID(' ')")

    @pytest.mark.parametrize("broken", ["A > 'x", "A\N{GREATER-THAN OR EQUAL TO}1", "'"])
    def test_one_that_no_build_reads_to_its_end_is_one_with_itself_alone(self, broken: str) -> None:
        """Only a dictionary that an earlier version wrote, or another tool, holds one. Nothing
        says what stands past the part that no preprocessor reads."""
        assert self.one(broken, broken)
        assert not self.one(broken, f"{broken} ")
        assert not self.one(f"{broken} && B", f"{broken} && C")


class TestObjectIdentity:
    def test_an_id_of_the_right_shape_is_accepted(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", id="k7m2q9xr4t8w")),
            },
        )
        assert dictionary is not None, messages(bag)

    @pytest.mark.parametrize(
        "value",
        ["k7m2q9xr4t8", "k7m2q9xr4t8ww", "K7M2Q9XR4T8W", "k7m2q9xr4t8i", "k7m2-q9xr4t8", ""],
    )
    def test_an_id_of_the_wrong_shape_is_refused(self, tree: Path, value: str) -> None:
        """Too short, too long, upper case, an excluded letter, punctuation, empty."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", id=value)),
            },
        )
        assert "schema" in checks(bag), messages(bag)

    def test_a_consumer_may_not_state_an_identity(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", id="k7m2q9xr4t8w")),
                "b.ddd.json": component("B", declare("input", "X", id="p3rt5vwx9z2q")),
            },
        )
        assert checks(bag) == ["consumer-identity"], messages(bag)
        assert "'B', which reads it" in messages(bag)

    def test_a_producing_declaration_without_an_identity_is_reported(self, tree: Path) -> None:
        """`missing-id` is silenced by default across the suite (see conftest.run_analysis),
        so this opts back in - otherwise the test would pass whether or not the check fires."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
            severities=["missing-id=info"],
        )
        assert "missing-id" in checks(bag), messages(bag)
        (finding,) = bag
        assert (finding.location.path.name, finding.location.pointer) == (
            "a.ddd.json",
            "component.interface[0].definition.name",
        )

    def test_a_reading_declaration_without_an_identity_is_not_reported(self, tree: Path) -> None:
        """The key is the producer's to state, so its absence is only the producer's silence."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", id="k7m2q9xr4t8w")),
                "b.ddd.json": component("B", declare("input", "X")),
            },
            severities=["missing-id=info"],
        )
        assert "missing-id" not in checks(bag), messages(bag)

    def test_two_objects_may_not_share_an_identity(self, tree: Path) -> None:
        """The likeliest real mistake: a declaration copied to make a new object."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", id="k7m2q9xr4t8w")),
                "b.ddd.json": component("B", declare("local", "Y", id="k7m2q9xr4t8w")),
            },
        )
        assert "duplicate-id" in checks(bag), messages(bag)
        assert "'Y'" in messages(bag) and "'X'" in messages(bag)

    def test_three_objects_sharing_an_identity_all_point_at_the_first(self, tree: Path) -> None:
        """N=3 does not blow up pairwise: one finding per extra claimant, not one per pair."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", id="k7m2q9xr4t8w")),
                "b.ddd.json": component("B", declare("local", "Y", id="k7m2q9xr4t8w")),
                "c.ddd.json": component("C", declare("local", "Z", id="k7m2q9xr4t8w")),
            },
        )
        findings = [diagnostic for diagnostic in bag if diagnostic.check == "duplicate-id"]
        assert len(findings) == 2, messages(bag)
        finding_for_y, finding_for_z = findings
        assert "'Y'" in finding_for_y.message and "'X'" in finding_for_y.message, messages(bag)
        assert "'Z'" in finding_for_z.message and "'X'" in finding_for_z.message, messages(bag)
        # The note is what an editor follows to the other declaration - pointing at the
        # first object's own declaration, not back at the second one reporting it.
        note_text, note_location = finding_for_y.notes[0]
        assert note_text == "first carries the id here"
        assert note_location is not None
        assert note_location.path.name == "a.ddd.json"

    def test_an_id_shared_with_a_declaration_that_was_dropped_is_still_shared(
        self, tree: Path
    ) -> None:
        """The census is what ownership is decided over, and identity is decided with it.

        Read over the surviving declarations only, a copied declaration whose type nobody declares
        would hide the copied id as well: the reader would fix the type, run again and meet the
        second mistake they had made in the same edit.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Gamma", typename="Nope_t", id="k7m2q9xr4t8w")
                ),
                "b.ddd.json": component("B", declare("local", "Delta", id="k7m2q9xr4t8w")),
            },
        )
        assert sorted(checks(bag)) == ["duplicate-id", "unknown-type"], messages(bag)
        # In name order, as it always is, so that the pair is named the same way whichever
        # of the two the project happens to include first.
        assert "'Gamma' carries the id 'k7m2q9xr4t8w', which 'Delta' already carries" in messages(
            bag
        )


class TestQuotedNumbers:
    """The published schema says integer; a quoted number is refused where it is written."""

    def test_an_enumerator_value_must_be_a_number(self) -> None:
        from ddd.models import EnumConversion

        with pytest.raises(ValidationError):
            EnumConversion.model_validate(
                {"kind": "enum", "name": "S", "enumerators": [{"name": "OFF", "value": "0"}]}
            )

    def test_a_raster_event_must_be_a_number(self) -> None:
        from ddd.models import RastersFile

        with pytest.raises(ValidationError):
            RastersFile.model_validate({"rasters": [{"raster": "R", "event": "5"}]})

    def test_a_section_alignment_must_be_a_number(self) -> None:
        from ddd.models import SectionsFile

        with pytest.raises(ValidationError):
            SectionsFile.model_validate(
                {"sections": [{"section": ".x", "access": "read-write", "alignment": "4"}]}
            )


class TestSixtyFourBitBound:
    """No datatype DDD offers holds more than 64 bits, so neither does any integer field.

    Without this bound, an integer beyond it would reach an arithmetic comparison somewhere
    downstream instead of being refused where it is written: ``_below``/``_above`` on a stated
    ``limits``, or ``float(...)`` in ``physical_range`` on an enum's values, would raise
    ``OverflowError``; a ``constants`` value, a bare ``dimensions`` entry or a section ``alignment``
    that big would be silently accepted instead, with no finding at all.
    """

    HUGE = 10**400  # 401 digits: far beyond even a float, let alone a 64 bit datatype

    def test_a_huge_limit_on_a_definition_is_a_schema_finding(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", limits={"min": 0, "max": self.HUGE})
                ),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "definition.limits.max" in messages(bag), messages(bag)

    def test_a_limit_one_past_64_bits_is_a_schema_finding(self, tree: Path) -> None:
        """``2**64``, not ``HUGE``: the narrowest value the silent-widening band starts at.

        Between ``2**64 - 1`` (the bound) and roughly ``1.8e308`` (the largest a float64 can
        hold), a value failed only the int arm's own ``le`` and was still small enough to
        survive the union's ``Real`` arm - so it was quietly accepted as a ``float`` instead
        of refused. ``HUGE`` is far past that band and does not exercise it.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", limits={"min": 0, "max": 2**64})
                ),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "definition.limits.max" in messages(bag), messages(bag)
        assert "does not fit 64 bits" in messages(bag), messages(bag)

    @pytest.mark.parametrize("key", ["factor", "offset"])
    @pytest.mark.parametrize("value", [2**64 + 1, -(2**63) - 1], ids=["one-past", "one-below"])
    def test_a_conversion_s_whole_number_past_64_bits_is_a_schema_finding(
        self, tree: Path, key: str, value: int
    ) -> None:
        """A factor and an offset are floats, and a whole number past 64 bits fails no bound of
        theirs: read as the float nearest it, ``1.8446744073709552e+19`` for an offset of ``2**64 +
        1``, it would be a number its author did not write, which the dump and the a2l would then
        carry."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", conversion={"kind": "linear", key: value})
                ),
            },
        )
        assert dictionary is None
        assert [(found.check, found.location.pointer, found.message) for found in bag] == [
            (
                "schema",
                f"component.interface[0].definition.conversion.{key}",
                f"does not fit 64 bits (got: {value})",
            )
        ]

    @pytest.mark.parametrize("key", ["factor", "offset"])
    def test_a_conversion_s_whole_number_within_64_bits_is_read(self, tree: Path, key: str) -> None:
        """The two ends of 64 bits, as the float each is nearest."""
        for value in (2**64 - 1, -(2**63)):
            conversion = {"kind": "linear", key: value}
            dictionary, bag = run_analysis(
                tree,
                {
                    "project.ddd.json": project("P", "a.ddd.json"),
                    "a.ddd.json": component(
                        "A", declare("local", "X", "uint8", conversion=conversion)
                    ),
                },
            )
            assert "schema" not in checks(bag), messages(bag)
            assert dictionary is not None
            (resolved,) = dictionary.objects
            assert getattr(resolved.conversion, key) == float(value)

    def test_a_limit_one_below_64_bits_is_a_schema_finding(self, tree: Path) -> None:
        """The bottom edge, mirrored: one less than ``-(2**63)`` is refused the same way."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", limits={"min": -(2**63) - 1, "max": 0})
                ),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "definition.limits.min" in messages(bag), messages(bag)
        assert "does not fit 64 bits" in messages(bag), messages(bag)

    def test_a_huge_limit_on_a_structure_member_is_a_schema_finding(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "types.ddd.json"),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "S_t",
                            "members": [
                                {
                                    "name": "m",
                                    "member": "value",
                                    "datatype": "uint8",
                                    "conversion": {"kind": "identity"},
                                    "limits": {"min": 0, "max": self.HUGE},
                                }
                            ],
                        }
                    ]
                },
                "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "types[0].members[0].limits.max" in messages(bag), messages(bag)

    def test_a_huge_enumerator_value_on_a_definition_is_a_schema_finding(self, tree: Path) -> None:
        enum = {
            "kind": "enum",
            "name": "E",
            "enumerators": [{"name": "OFF", "value": 0}, {"name": "BIG", "value": self.HUGE}],
        }
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", conversion=enum)),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "definition.conversion.enumerators[1].value" in messages(bag), messages(bag)

    def test_a_huge_enumerator_value_on_a_member_is_a_schema_finding(self, tree: Path) -> None:
        enum = {
            "kind": "enum",
            "name": "E",
            "enumerators": [{"name": "OFF", "value": 0}, {"name": "BIG", "value": self.HUGE}],
        }
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "types.ddd.json"),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "S_t",
                            "members": [
                                {
                                    "name": "m",
                                    "member": "value",
                                    "datatype": "uint8",
                                    "conversion": enum,
                                }
                            ],
                        }
                    ]
                },
                "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "types[0].members[0].conversion.enumerators[1].value" in messages(bag), messages(bag)

    def test_a_huge_enumerator_value_on_a_scalar_type_is_a_schema_finding(self, tree: Path) -> None:
        enum = {
            "kind": "enum",
            "name": "E",
            "enumerators": [{"name": "OFF", "value": 0}, {"name": "BIG", "value": self.HUGE}],
        }
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "types.ddd.json"),
                "types.ddd.json": {
                    "types": [
                        {"type": "scalar", "name": "E_t", "datatype": "uint8", "conversion": enum}
                    ]
                },
                "a.ddd.json": component("A", declare("local", "X", typename="E_t")),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "types[0].conversion.enumerators[1].value" in messages(bag), messages(bag)

    def test_a_huge_constant_is_a_schema_finding(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "constants.ddd.json"),
                "constants.ddd.json": {"constants": [{"name": "N", "value": self.HUGE}]},
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "constants[0].value" in messages(bag), messages(bag)

    def test_a_huge_dimension_is_a_schema_finding(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", dimensions=[self.HUGE])),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "definition.dimensions[0]" in messages(bag), messages(bag)

    def test_a_huge_init_value_is_a_schema_finding(self, tree: Path) -> None:
        """``init`` is bounded too, listed with the fields that are bounded by name.

        Unlike the fields above, ``init`` shares its union with ``Real`` and ``bool``: the error
        reported without the bound would be "Input should be a valid boolean", which is technically
        a ``schema`` finding but a confusing one for a value the author plainly wrote as a whole
        number. The bound answers before any arm of the union is tried (see ``InitValue``).
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", init=self.HUGE)),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "definition.init" in messages(bag), messages(bag)
        assert "valid boolean" not in messages(bag), messages(bag)
        assert "does not fit 64 bits" in messages(bag), messages(bag)

    @pytest.mark.parametrize("datatype", ["boolean", "uint8", "float64"])
    def test_an_init_past_64_bits_is_told_so_whatever_the_datatype(
        self, tree: Path, datatype: str
    ) -> None:
        """The order of the union's arms decides nothing here, the bound answering before any of
        them is tried."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", datatype, init=2**64)),
            },
        )
        assert dictionary is None
        assert [finding.message for finding in bag] == [
            "does not fit 64 bits (got: 18446744073709551616)"
        ]

    def test_an_init_one_past_64_bits_is_a_schema_finding(self, tree: Path) -> None:
        """The same silent-widening band as the limit above, for ``init``.

        ``init`` is a raw value, not a physical one, so the consequence of missing this band
        is worse than for ``limits``: were this check not run ahead of the union, ``2**64``
        here would be quietly reinterpreted as a ``float`` and reach ``_check_init``'s "is
        written as a fractional number" branch - misleading, since the author wrote a plain
        integer.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", init=2**64)),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "definition.init" in messages(bag), messages(bag)
        assert "does not fit 64 bits" in messages(bag), messages(bag)

    def test_a_huge_section_alignment_is_a_schema_finding(self, tree: Path) -> None:
        """A power of two, so the "not a power of two" check cannot catch it.

        ``2**500`` is a legal power of two and gets a finding all the same: sailing through, it
        would cause no crash, but no complaint either, which is worse - a project could ship a
        linker section aligned to something no real target could satisfy.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "sections.ddd.json"),
                "sections.ddd.json": {
                    "sections": [{"section": ".x", "access": "read-write", "alignment": 2**500}]
                },
                "a.ddd.json": component("A", declare("local", "X", section=".x")),
            },
        )
        assert dictionary is None
        assert checks(bag) == ["schema"]
        assert "sections[0].alignment" in messages(bag), messages(bag)

    # -- the bound is exactly 64 bits: the datatype still decides within it ----------------

    def test_uint64_max_is_still_accepted_as_an_init_where_uint64_allows(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "uint64", init=2**64 - 1)),
            },
        )
        assert dictionary is not None
        assert checks(bag) == []

    def test_uint64_max_is_still_init_invalid_on_a_smaller_datatype(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "uint8", init=2**64 - 1)),
            },
        )
        assert checks(bag) == ["init-invalid"]

    def test_sint64_min_is_still_accepted_as_an_init_where_sint64_allows(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "sint64", init=-(2**63))),
            },
        )
        assert dictionary is not None
        assert checks(bag) == []

    def test_limits_at_the_full_uint64_range_are_still_accepted(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", "uint64", limits={"min": 0, "max": 2**64 - 1})
                ),
            },
        )
        assert dictionary is not None
        assert checks(bag) == []

    def test_limits_at_the_full_sint64_range_are_still_accepted(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "X", "sint64", limits={"min": -(2**63), "max": 2**63 - 1}),
                ),
            },
        )
        assert dictionary is not None
        assert checks(bag) == []

    def test_a_float_init_written_with_an_exponent_is_still_accepted(self, tree: Path) -> None:
        """Not every large ``init`` is a whole number in disguise.

        ``1.8e19`` is a ``float`` from the moment the json parser reads it - it has no integer form
        to begin with - so the check, which only ever looks at Python ``int``, has nothing to say
        about it: it is a ``Real`` on its own terms.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "float64", init=1.8e19)),
            },
        )
        assert dictionary is not None
        assert checks(bag) == []

    def test_a_bool_init_on_a_boolean_definition_is_still_accepted(self, tree: Path) -> None:
        """``bool`` is a python subclass of ``int``, so the check has to exclude it by hand.

        Without that exclusion, ``isinstance(value, int)`` alone would be true for ``True``
        and ``False`` too, and every boolean ``init`` would be refused as out of range.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "boolean", init=True)),
            },
        )
        assert dictionary is not None
        assert checks(bag) == []

    # -- direct against the contract, no project tree needed ------------------------------

    def test_a_dimension_beyond_64_bits_is_rejected_directly(self) -> None:
        with pytest.raises(ValidationError, match="less than or equal"):
            definition(dimensions=[self.HUGE])

    def test_a_constant_beyond_64_bits_is_rejected_directly(self) -> None:
        from ddd.models import ConstantsFile

        with pytest.raises(ValidationError, match="less than or equal"):
            ConstantsFile.model_validate({"constants": [{"name": "N", "value": self.HUGE}]})


class TestA2lOptions:
    @pytest.mark.parametrize("spelling", ["%8.3", "%.3", "%12.0"])
    def test_a_display_format_is_a_width_and_a_decimal_count(self, spelling: str) -> None:
        parsed = declared(a2l={"format": spelling})
        assert parsed.a2l is not None
        assert parsed.a2l.format == spelling

    def test_a_display_format_is_written_in_ascii_digits(self) -> None:
        """Arabic-Indic digits: no calibration tool parses the FORMAT string they spell."""
        with pytest.raises(ValidationError, match="String should match pattern"):
            declared(a2l={"format": "%٣.٢"})


class TestStringRules:
    """A string is a one dimensional byte array read as text, and states nothing text lacks."""

    def test_a_string_is_a_measurement_or_a_value_block_of_one_dimension(self) -> None:
        for kind in ("measurement", "value_block"):
            parsed = declared(kind=kind, conversion={"kind": "string"}, dimensions=[16])
            assert parsed.conversion is not None
            assert parsed.conversion.describe() == "string"

    def test_sint8_is_a_byte_too(self) -> None:
        object = declared(datatype="sint8", conversion={"kind": "string"}, dimensions=[16])
        assert object.datatype is Datatype.SINT8
        assert object.conversion.kind == "string"

    @pytest.mark.parametrize("datatype", ["uint16", "boolean", "float32"])
    def test_a_string_needs_a_byte_datatype(self, datatype: str) -> None:
        with pytest.raises(ValidationError, match="needs a byte datatype"):
            declared(datatype=datatype, conversion={"kind": "string"}, dimensions=[16])

    @pytest.mark.parametrize(
        ("kind", "extra"),
        [
            ("parameter", {}),
            ("axis", {"size": 4}),
            ("curve", {"axis": "A"}),
            ("map", {"x_axis": "A", "y_axis": "B"}),
        ],
    )
    def test_a_string_is_no_table_and_no_scalar(self, kind: str, extra: dict[str, Any]) -> None:
        with pytest.raises(ValidationError, match="one dimensional array of bytes"):
            declared(kind=kind, conversion={"kind": "string"}, **extra)

    @pytest.mark.parametrize("dimensions", [[], [4, 4]])
    def test_a_string_states_exactly_one_dimension(self, dimensions: list[int]) -> None:
        with pytest.raises(ValidationError, match="exactly one dimension"):
            declared(conversion={"kind": "string"}, dimensions=dimensions)

    @pytest.mark.parametrize(
        ("key", "value", "expected"),
        [
            ("unit", "s", "has no unit"),
            ("limits", {"min": 0, "max": 9}, "has no limits"),
            ("a2l", {"format": "%8.3"}, "has no display format"),
        ],
    )
    def test_a_string_states_nothing_text_lacks(self, key: str, value: Any, expected: str) -> None:
        with pytest.raises(ValidationError, match=expected):
            declared(conversion={"kind": "string"}, dimensions=[16], **{key: value})


class TestStringInit:
    """The third spelling of ``init``: the text of a string object."""

    def test_a_string_init_is_kept_as_text(self) -> None:
        parsed = definition(conversion={"kind": "string"}, dimensions=[8], init="V1.2")
        assert parsed.init == "V1.2"
        assert parsed.scalar_values() == ()

    def test_a_quoted_number_is_text_rather_than_the_number(self) -> None:
        """The arm is picked by the exact type of the value, so a quoted init does not read
        as a number; the analysis refuses it on anything but a string object."""
        assert definition(init="12").init == "12"

    def test_a_string_is_neither_broadcast_nor_flattened(self) -> None:
        from ddd.models.objects import check_shape, flatten

        assert broadcast("abc", (8,)) == "abc"
        assert flatten("abc") == []
        assert check_shape("abc", (8,)) is None


class TestDictionaryFormat:
    def test_a_string_object_round_trips_through_the_dump(self, tree: Path) -> None:
        """The fourth kind and the string init are new shapes of the document: format 8."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "Label",
                        "uint8",
                        kind="value_block",
                        conversion={"kind": "string"},
                        dimensions=[8],
                        init="V1.2",
                    ),
                ),
            },
        )
        assert dictionary is not None, messages(bag)
        payload = dictionary.model_dump(mode="json")
        assert payload["format"] == DICTIONARY_FORMAT == 11
        entry = next(o for o in payload["objects"] if o["name"] == "Label")
        assert entry["conversion"] == {"kind": "string"}
        assert entry["init"] == "V1.2"
        read_back = DataDictionary.model_validate(payload).by_name["Label"]
        assert read_back.conversion.describe() == "string"
        assert read_back.init == "V1.2"


DECLARED_KINDS: Final[tuple[tuple[type[DataObject], dict[str, Any]], ...]] = (
    (Measurement, {"kind": "measurement"}),
    (Parameter, {"kind": "parameter"}),
    (ValueBlock, {"kind": "value_block", "dimensions": [2]}),
    (Axis, {"kind": "axis", "size": 2}),
    (Curve, {"kind": "curve", "axis": "Ax"}),
    (Map, {"kind": "map", "x_axis": "Ax", "y_axis": "Ay"}),
)
"""Each kind of definition, with the keys of its own it cannot be written without."""

PLACES: Final[tuple[tuple[type[BaseModel], dict[str, Any]], ...]] = (
    *(
        (model, declare("output", "X", **shape, **storage)["definition"])
        for model, shape in DECLARED_KINDS
        for storage in ({}, {"typename": "Speed_t"})
    ),
    (Member, value_member()),
    (Member, value_member(typename="Speed_t")),
    (Member, bits_member()),
    (ScalarType, scalar_type()),
    (TableConversion, {"interpolate": True, "points": [[0, 0], [1, 10]]}),
    (A2lObjectOptions, {}),
    (Declaration, declare("output", "X")),
    (Component, component("A")["component"]),
    (Project, project("P")["project"]),
    (RasterDeclaration, {"raster": "10ms", "event": 1}),
    (ProjectFile, project("P")),
    (ComponentFile, component("A")),
    (TypesFile, types(scalar_type())),
    (UnitsFile, {"units": ["rpm"]}),
    (SectionsFile, {"sections": [{"section": ".fast", "access": "read-only", "alignment": 4}]}),
    (RastersFile, {"rasters": [{"raster": "10ms", "event": 1}]}),
    (ConstantsFile, {"constants": [{"name": "SIZE", "value": 2}]}),
)
"""Every model of a description that lets a key carry ``null``, with one of it as a file writes it:
a definition and a member once with a ``datatype`` and once with a ``typename``, and a member of
some ``bits`` besides."""


def keys_that_may_be_null() -> dict[str, list[str]]:
    """The keys that may hold ``null``, by the name of the model they are keys of, as the formats
    DDD publishes for a description say. The dumped dictionary is no description."""
    found: dict[str, dict[str, None]] = {}
    for kind, root in schema_models().items():
        if kind != "dictionary":
            schema = root.model_json_schema()
            blocks = schema.get("$defs", {})
            for name, block in {root.__name__: schema, **blocks}.items():
                for key, holds in block.get("properties", {}).items():
                    if jsonschema.Draft202012Validator({**holds, "$defs": blocks}).is_valid(None):
                        found.setdefault(name, {})[key] = None
    return {name: list(keys) for name, keys in found.items()}


MAY_BE_NULL: Final = keys_that_may_be_null()


class TestAKeyWrittenNull:
    """A key the contract lets carry ``null`` and that is written ``null`` counts as not written,
    whichever key it is (specification, section 3)."""

    @staticmethod
    def read(model: type[BaseModel], entry: dict[str, Any]) -> object:
        """What ``model`` reads of ``entry``, or what it refuses it for."""
        try:
            return model.model_validate(entry).model_dump()
        except ValidationError as refused:
            return [(error["loc"], error["msg"]) for error in refused.errors()]

    @pytest.mark.parametrize(
        ("model", "entry", "key"),
        [
            pytest.param(
                model,
                entry,
                key,
                id=f"{key}-of-{model.__name__}{'-of-a-type' if 'typename' in entry else ''}",
            )
            for model, entry in PLACES
            for key in MAY_BE_NULL.get(model.__name__, ())
        ],
    )
    def test_it_is_read_as_the_key_left_out(
        self, model: type[BaseModel], entry: dict[str, Any], key: str
    ) -> None:
        """Read alike, or refused alike: a ``conversion`` left out beside a ``datatype`` is refused
        for that, and beside a ``typename`` there is none to state."""
        left_out = {name: value for name, value in entry.items() if name != key}
        assert self.read(model, {**left_out, key: None}) == self.read(model, left_out)

    def test_every_place_is_read_as_it_stands(self) -> None:
        """One refused for itself is refused alike with a key and without it, whatever the key."""
        refused = [entry for model, entry in PLACES if isinstance(self.read(model, entry), list)]
        assert refused == []

    def test_every_model_with_such_a_key_is_asked(self) -> None:
        """A model given its first such key later is not left out of the places above."""
        assert {model.__name__ for model, _ in PLACES} == set(MAY_BE_NULL)

    @pytest.mark.parametrize(
        ("beside", "named"),
        [
            ({"unit": "", "conversion": None, "limits": None}, "'unit'"),
            ({"conversion": {"kind": "identity"}, "limits": None}, "'conversion'"),
            ({"conversion": None, "limits": {"min": 0, "max": 1}}, "'limits'"),
        ],
        ids=["an-empty-unit", "a-conversion", "limits"],
    )
    def test_a_key_that_holds_a_value_beside_a_type_is_the_one_refused(
        self, beside: dict[str, Any], named: str
    ) -> None:
        """An empty unit is a value too: it says there is none, where the type may state one."""
        says = (
            f"'Speed_t' is a declared type and already fixes what this value means, so {named} "
            "may not be stated here as well"
        )
        for model, entry in PLACES:
            if "typename" in entry:
                assert self.read(model, {**entry, **beside}) == [((), f"Value error, {says}")]


class TestWhatTheLoaderWouldRefuseOfADefinition:
    """``definition_problem`` asks the model of a definition's kind about one written like this:
    what ``ddd check`` would file as ``schema`` of it, in a sentence, or nothing where it loads.

    The one place the editor's quick fixes and the page's panel ask what a definition would be
    once a key is written, and the one a declared object is asked in before it is planned.
    """

    WRITTEN: ClassVar[dict[str, Any]] = {
        "name": "X",
        "kind": "measurement",
        "datatype": "uint16",
        "conversion": {"kind": "identity"},
        "volatile": False,
    }

    def test_a_definition_the_loader_takes_has_no_problem(self) -> None:
        assert definition_problem(self.WRITTEN) is None

    @pytest.mark.parametrize(
        ("changed", "says"),
        [
            (
                {
                    "datatype": "float32",
                    "conversion": {
                        "kind": "enum",
                        "name": "Mode_t",
                        "enumerators": [{"name": "OFF", "value": 0}],
                    },
                },
                "enum conversion 'Mode_t' requires an integer datatype, got 'float32'",
            ),
            (
                {"conversion": {"kind": "string"}, "dimensions": [8]},
                "a string conversion needs a byte datatype, uint8 or sint8, got 'uint16'",
            ),
            (
                {
                    "datatype": "uint8",
                    "conversion": {"kind": "string"},
                    "dimensions": [8],
                    "unit": "rpm",
                },
                "a string has no unit, got 'rpm'",
            ),
            (
                {"datatype": "uint8", "conversion": {"kind": "string"}},
                "a string states exactly one dimension, its length in bytes, got none; an array "
                "of strings is written as an array of structures with a string member",
            ),
            ({"limits": {"min": 10, "max": 1}}, "min (10) is greater than max (1)"),
            ({"conversion": {"kind": "linear", "factor": 0}}, "factor must not be zero"),
        ],
    )
    def test_a_rule_between_keys_is_said_in_its_own_sentence(
        self, changed: dict[str, Any], says: str
    ) -> None:
        """A rule the models hold of keys together raises one english sentence, which pydantic
        wraps as 'Value error, ...': unwrapped, the sentence a person can act on."""
        assert definition_problem({**self.WRITTEN, **changed}) == says

    def test_a_key_of_the_wrong_shape_is_said_as_pydantic_says_it(self) -> None:
        problem = definition_problem({**self.WRITTEN, "datatype": "uint7"})
        assert problem is not None
        assert problem.startswith("Input should be 'boolean', 'uint8', 'sint8'")

    def test_a_key_the_definition_needs_is_said_to_be_required(self) -> None:
        assert definition_problem({**self.WRITTEN, "kind": "value_block"}) == "Field required"

    def test_a_key_the_kind_does_not_have_is_not_permitted(self) -> None:
        assert (
            definition_problem({**self.WRITTEN, "axis": "Ax"}) == "Extra inputs are not permitted"
        )

    def test_a_kind_nobody_declares_is_refused_as_the_loader_refuses_it(self) -> None:
        """In the loader's words, without the value: python's spelling of an enumeration's
        members, the tag, the discriminator and the expected tags, was pydantic's."""
        assert definition_problem({**self.WRITTEN, "kind": "measuremen"}) == (
            "Input should be 'measurement', 'parameter', 'value_block', 'curve', 'map' or 'axis'"
        )

    def test_a_kind_left_out_is_said_to_be_required(self) -> None:
        written = {key: value for key, value in self.WRITTEN.items() if key != "kind"}
        assert definition_problem(written) == "Field required"

    @pytest.mark.parametrize(
        ("changed", "says"),
        [
            ({"dimensions": 4}, "Input should be an array"),
            ({"limits": [0, 1]}, "Input should be an object"),
            ({"limits": {"min": "x", "max": 1}}, "Input should be a number"),
            ({"limits": {"min": 0, "max": inf}}, TOO_LARGE),
            ({"datatype": "uint8", "conversion": None}, "a 'datatype' comes with a 'conversion'"),
        ],
        ids=["an-array", "an-object", "every-branch", "too-large", "a-rule"],
    )
    def test_a_refusal_is_said_in_the_loader_s_words(
        self, changed: dict[str, Any], says: str
    ) -> None:
        """One table for both: what an edit is refused for is what ``ddd check`` would file."""
        problem = definition_problem({**self.WRITTEN, **changed})
        assert problem is not None
        assert problem.startswith(says)

    def test_what_is_said_is_the_first_thing_wrong_in_the_order_the_loader_files_it(self) -> None:
        problem = definition_problem({**self.WRITTEN, "datatype": "uint7", "unit": 5})
        assert problem is not None
        assert problem.startswith("Input should be 'boolean'")

    def test_what_is_said_is_what_the_first_key_refused_is_refused_for(self) -> None:
        """Each key's refusals apart: a name of the wrong kind, and a datatype nobody declares."""
        assert definition_problem({**self.WRITTEN, "name": 5, "datatype": "uint7"}) == (
            "Input should be a valid string"
        )

    def test_a_definition_is_not_changed_by_being_asked_about(self) -> None:
        written = {**self.WRITTEN, "dimensions": [3]}
        before = {**written}
        definition_problem(written)
        assert written == before


class TestWhatTheAnalysisRefusesOfADefinitionAlone:
    """The rules of the analysis that file ``schema`` and ask nothing of the project.

    The loader's own checks are not all the file's: the analysis refuses two more things from a
    definition alone - a datatype and conversion whose derived limits are not finite where it
    states none, and a shape past the caps by its numbers alone - and files them as ``schema`` as
    well, which
    no severity turns down and which ``ddd gui`` counts as a file that did not load.
    ``definition_problem`` says them after the models, in the analysis's own sentence, so that
    nothing that writes a definition offers one the analysis would then refuse.
    """

    WRITTEN: ClassVar[dict[str, Any]] = {
        "name": "X",
        "kind": "measurement",
        "datatype": "uint16",
        "conversion": {"kind": "identity"},
        "volatile": False,
    }

    NOT_FINITE: ClassVar[list[tuple[dict[str, Any], str]]] = [
        ({"datatype": "float64", "conversion": {"kind": "linear", "factor": 2}}, "float64"),
        (
            {
                "datatype": "float64",
                "conversion": {"kind": "linear", "factor": 1, "offset": 1e308},
            },
            "float64",
        ),
        (
            {
                "datatype": "float64",
                "conversion": {"kind": "linear", "factor": 1, "offset": -1e308},
            },
            "float64",
        ),
        ({"datatype": "float32", "conversion": {"kind": "linear", "factor": 1e300}}, "float32"),
    ]

    @pytest.mark.parametrize(("changed", "datatype"), NOT_FINITE)
    def test_limits_that_are_not_finite_are_refused(
        self, changed: dict[str, Any], datatype: str
    ) -> None:
        assert definition_problem({**self.WRITTEN, **changed}) == (
            f"the limits derived from '{datatype}' and this conversion are not finite; state "
            "finite limits beside it"
        )

    @pytest.mark.parametrize(("changed", "datatype"), NOT_FINITE)
    def test_stated_limits_take_a_conversion_whose_derived_limits_are_not_finite(
        self, changed: dict[str, Any], datatype: str
    ) -> None:
        """Stated limits are what the object resolves to, so nothing infinite reaches an
        output: the definition that states them is taken, as the analysis takes it."""
        stated = {**self.WRITTEN, **changed, "limits": {"min": -100, "max": 500}}
        assert definition_problem(stated) is None, datatype

    @pytest.mark.parametrize(
        "changed",
        [
            {"datatype": "float64"},
            {"datatype": "float64", "conversion": {"kind": "linear", "factor": 0.5}},
            {"datatype": "float32", "conversion": {"kind": "linear", "factor": 1e200}},
            {"conversion": {"kind": "linear", "factor": 2}},
        ],
    )
    def test_limits_that_stay_finite_are_taken(self, changed: dict[str, Any]) -> None:
        assert definition_problem({**self.WRITTEN, **changed}) is None

    def test_a_declaration_naming_a_type_has_the_limits_of_the_type(self) -> None:
        """Its datatype and conversion are the type's, which only the project can tell: the
        definition states none, and the analysis refuses the type where it is written."""
        named = {"name": "X", "kind": "measurement", "typename": "Sample_t", "volatile": False}
        assert definition_problem(named) is None

    def test_the_models_are_asked_first(self) -> None:
        """A definition both break rules of is said in the models' sentence: the loader refuses
        the file before the analysis reads it."""
        written = {
            **self.WRITTEN,
            "datatype": "float64",
            "conversion": {"kind": "linear", "factor": 2},
            "a2l": {"format": "8.3"},
        }
        assert definition_problem(written) == "String should match pattern '^%[0-9]*\\.[0-9]+$'"
        assert definition_problem({**written, "a2l": {"format": "%8.3"}}) == (
            "the limits derived from 'float64' and this conversion are not finite; state finite "
            "limits beside it"
        )

    def test_the_limits_are_said_before_the_shape(self) -> None:
        """The order the analysis files them in: a declaration whose limits are refused is
        dropped, and its shape is never weighed."""
        written = {
            **self.WRITTEN,
            "datatype": "float64",
            "conversion": {"kind": "linear", "factor": 2},
            "dimensions": [1] * 65,
        }
        assert definition_problem(written) == (
            "the limits derived from 'float64' and this conversion are not finite; state finite "
            "limits beside it"
        )
        assert definition_problem({**written, "datatype": "uint16"}) == (
            "'X' has 65 dimensions; DDD carries at most 64"
        )

    def test_more_dimensions_than_the_analysis_carries_are_refused(self) -> None:
        assert definition_problem({**self.WRITTEN, "dimensions": [1] * 65}) == (
            "'X' has 65 dimensions; DDD carries at most 64"
        )
        assert definition_problem({**self.WRITTEN, "dimensions": [1] * 64}) is None

    def test_more_elements_than_the_analysis_carries_are_refused(self) -> None:
        assert definition_problem({**self.WRITTEN, "dimensions": [10_000, 1_001]}) == (
            "'X' has 10010000 elements; DDD carries at most 10000000"
        )
        assert definition_problem({**self.WRITTEN, "dimensions": [10_000, 1_000]}) is None

    def test_an_axis_of_more_points_than_the_analysis_carries_is_refused(self) -> None:
        axis = {**self.WRITTEN, "name": "Ax", "kind": "axis", "size": 10_000_001}
        assert definition_problem(axis) == (
            "'Ax' has 10000001 elements; DDD carries at most 10000000"
        )
        assert definition_problem({**axis, "size": 10_000_000}) is None

    def test_a_shape_naming_a_constant_has_a_number_of_elements_only_the_project_knows(
        self,
    ) -> None:
        """The constant's value is the project's to say, and so is the product it makes where the
        numbers alone are within the cap: the number of dimensions is the definition's, and is
        asked all the same."""
        assert definition_problem({**self.WRITTEN, "dimensions": ["CELLS", 4_000]}) is None
        assert definition_problem({**self.WRITTEN, "dimensions": ["CELLS", 10_000, 1_000]}) is None
        assert definition_problem({**self.WRITTEN, "dimensions": ["CELLS", *[1] * 64]}) == (
            "'X' has 65 dimensions; DDD carries at most 64"
        )

    def test_a_shape_whose_numbers_alone_pass_the_cap_is_refused_whatever_its_constants(
        self,
    ) -> None:
        """A constant that dimensions anything is a whole number of at least 1, so the numbers of
        a shape are the least it comes to: past the cap they are refused whatever the constants
        are, as the analysis refuses them, in its sentence."""
        assert definition_problem({**self.WRITTEN, "dimensions": ["CELLS", 100_000, 100_000]}) == (
            "'X' has at least 10000000000 elements, each constant of its shape counted as one; "
            "DDD carries at most 10000000"
        )
        assert definition_problem({**self.WRITTEN, "dimensions": [10_001, "A", 1_000, "B"]}) == (
            "'X' has at least 10001000 elements, each constant of its shape counted as one; "
            "DDD carries at most 10000000"
        )

    def test_a_curve_is_shaped_by_its_axis_and_a_map_by_its_two(self) -> None:
        curve = {**self.WRITTEN, "name": "C", "kind": "curve", "axis": "Ax"}
        assert definition_problem(curve) is None
        axes = {"name": "M", "kind": "map", "x_axis": "Ax", "y_axis": "Ay"}
        assert definition_problem({**self.WRITTEN, **axes}) is None


class TestWhatTheAnalysisRefusesBesideTheTypeADeclarationNames:
    """A declaration naming a string type has a rule of its own, which asks the type.

    The type fixes that the bytes are text, and what the declaration states beside it - exactly
    one dimension, no display format, a kind that has dimensions - is the analysis's to refuse,
    as ``schema``, once it knows the type: no definition holds it, so ``definition_problem`` says
    it only where it is told what the project's types fix, and in the analysis's own sentence.
    """

    NAMED: ClassVar[dict[str, Any]] = {
        "name": "X",
        "kind": "measurement",
        "typename": "Text_t",
        "dimensions": [8],
        "volatile": False,
    }
    SAYS_NONE = (
        "'X' is declared as 'Text_t', which is a string: a string states exactly one dimension, "
        "its length in bytes, got none; an array of strings is written as an array of structures "
        "with a string member"
    )

    CONVERSIONS: ClassVar[dict[str, Any]] = {
        "Text_t": StringConversion(kind="string"),
        "Level_t": IdentityConversion(kind="identity"),
    }
    """What a project declaring ``Text_t`` as a string and ``Level_t`` as a number says of them."""

    @classmethod
    def project_types(cls, name: str) -> Any:
        return cls.CONVERSIONS.get(name)

    def asked(self, **changed: Any) -> str | None:
        return definition_problem({**self.NAMED, **changed}, self.project_types)

    def test_one_dimension_is_what_a_string_states(self) -> None:
        assert self.asked() is None

    def test_no_dimension_is_refused(self) -> None:
        assert self.asked(dimensions=[]) == self.SAYS_NONE

    def test_two_dimensions_are_refused(self) -> None:
        assert self.asked(dimensions=[2, 4]) == (
            "'X' is declared as 'Text_t', which is a string: a string states exactly one "
            "dimension, its length in bytes, got 2; an array of strings is written as an array "
            "of structures with a string member"
        )

    def test_a_display_format_is_refused(self) -> None:
        assert self.asked(a2l={"format": "%8.3"}) == (
            "'X' is declared as 'Text_t', which is a string: a string has no display format, "
            "got a2l.format '%8.3'"
        )

    def test_a_kind_that_has_no_dimensions_is_refused(self) -> None:
        named = {"name": "X", "kind": "parameter", "typename": "Text_t", "volatile": False}
        assert definition_problem(named, self.project_types) == (
            "'X' is declared as 'Text_t', which is a string: a string is a one dimensional "
            "array of bytes, which a 'parameter' is not; declare it as a 'measurement' or a "
            "'value_block'"
        )

    def test_nothing_is_asked_of_what_the_project_does_not_say(self) -> None:
        """No types given, or a name the project does not declare as a scalar type: the question
        is one the project answers, and a definition alone has none."""
        assert definition_problem({**self.NAMED, "dimensions": []}) is None
        assert definition_problem({**self.NAMED, "dimensions": []}, lambda name: None) is None

    def test_a_type_that_is_no_string_has_no_such_rule(self) -> None:
        """A number named by ``Level_t`` is an array of any dimensions, or none."""
        assert self.asked(typename="Level_t", dimensions=[]) is None
        assert self.asked(typename="Level_t", dimensions=[2, 4]) is None

    def test_a_declaration_that_states_its_own_conversion_is_the_models_to_say(self) -> None:
        """Not asked twice: a string stated on the definition is refused by the model of its kind,
        in the models' sentence, and a type is not consulted."""
        stated = {**self.NAMED, "dimensions": [], "typename": None}
        stated |= {"datatype": "uint8", "conversion": {"kind": "string"}}
        problem = definition_problem(stated, self.project_types)
        assert problem is not None
        assert problem.startswith("a string states exactly one dimension")

    def test_the_string_is_said_before_the_shape_as_the_analysis_files_them(self) -> None:
        """A declaration the type refuses is dropped, and its shape is never weighed."""
        assert self.asked(dimensions=[1] * 65) == (
            "'X' is declared as 'Text_t', which is a string: a string states exactly one "
            "dimension, its length in bytes, got 65; an array of strings is written as an array "
            "of structures with a string member"
        )
        assert self.asked(typename="Level_t", dimensions=[1] * 65) == (
            "'X' has 65 dimensions; DDD carries at most 64"
        )


class TestWhatAScalarTypeFixes:
    """The conversion a type fixes for what names it: read through the model of its entry, as the
    loader reads it, and nothing for what is no scalar type the loader takes."""

    SCALAR: ClassVar[dict[str, Any]] = {"type": "scalar", "name": "Text_t", "datatype": "uint8"}

    def test_a_scalar_type_fixes_its_conversion(self) -> None:
        from ddd.models import scalar_conversion

        text = {**self.SCALAR, "conversion": {"kind": "string"}}
        assert scalar_conversion(text) == StringConversion(kind="string")
        assert scalar_conversion({**self.SCALAR, "conversion": {"kind": "identity"}}) == (
            IdentityConversion(kind="identity")
        )

    def test_a_structure_and_an_external_type_fix_none(self) -> None:
        from ddd.models import scalar_conversion

        member = {
            "name": "a",
            "member": "value",
            "datatype": "uint8",
            "conversion": {"kind": "identity"},
        }
        assert scalar_conversion({"type": "struct", "name": "Frame_t", "members": [member]}) is None
        assert scalar_conversion({"type": "external", "name": "Os_t", "header": "os.h"}) is None

    @pytest.mark.parametrize(
        "entry",
        [
            None,
            "Text_t",
            {"type": "scalar", "name": "Text_t"},
            {
                "type": "scalar",
                "name": "Text_t",
                "datatype": "uint16",
                "conversion": {"kind": "string"},
            },
        ],
        ids=["nothing", "a name", "no storage", "a string of two bytes a character"],
    )
    def test_an_entry_the_loader_would_not_take_fixes_none(self, entry: object) -> None:
        """Whether a type loads is its own file's finding: what names it is told nothing."""
        from ddd.models import scalar_conversion

        assert scalar_conversion(entry) is None


class TestWhatTheLoaderWouldRefuseOfATypeEntry:
    """``type_problem`` asks the model of an entry's ``type`` about one written like this, and
    then what the analysis files of a scalar type alone: what ``ddd check`` would file as
    ``schema`` of it, in a sentence, or nothing where it loads.

    What a plan of the Types tab asks of the entry as it would leave it, as a variable's settlement
    asks :func:`definition_problem` of a definition: ``definition_problem`` is discriminated by a
    ``kind`` no type entry states, and asked of one it refuses every plan.
    """

    SCALAR: ClassVar[dict[str, Any]] = {
        "type": "scalar",
        "name": "Speed_t",
        "datatype": "uint16",
        "conversion": {"kind": "identity"},
    }

    def test_an_entry_the_loader_takes_has_no_problem(self) -> None:
        member = {
            "name": "a",
            "member": "value",
            "datatype": "uint8",
            "conversion": {"kind": "identity"},
        }
        assert type_problem(self.SCALAR) is None
        assert type_problem({"type": "struct", "name": "Frame_t", "members": [member]}) is None
        assert type_problem({"type": "external", "name": "Os_t", "header": "os.h"}) is None

    @pytest.mark.parametrize(
        ("changed", "says"),
        [
            ({"limits": {"min": 10, "max": 1}}, "min (10) is greater than max (1)"),
            ({"conversion": {"kind": "linear", "factor": 0}}, "factor must not be zero"),
            (
                {
                    "datatype": "float32",
                    "conversion": {
                        "kind": "enum",
                        "name": "Mode_t",
                        "enumerators": [{"name": "OFF", "value": 0}],
                    },
                },
                "enum conversion 'Mode_t' requires an integer datatype, got 'float32'",
            ),
        ],
        ids=["an-empty-range", "a-conversion-of-factor-0", "an-enumeration-in-a-float"],
    )
    def test_a_rule_between_keys_is_said_in_its_own_sentence(
        self, changed: dict[str, Any], says: str
    ) -> None:
        assert type_problem({**self.SCALAR, **changed}) == says

    def test_a_datatype_that_is_none_is_said_as_pydantic_says_it(self) -> None:
        assert type_problem({**self.SCALAR, "datatype": "uint7"}) == (
            "Input should be 'boolean', 'uint8', 'sint8', 'uint16', 'sint16', 'uint32', 'sint32', "
            "'uint64', 'sint64', 'float32' or 'float64'"
        )

    def test_an_entry_stating_no_type_is_said_to_need_one(self) -> None:
        written = {key: value for key, value in self.SCALAR.items() if key != "type"}
        assert type_problem(written) == "Field required"

    def test_a_type_nobody_declares_is_refused_as_the_loader_refuses_it(self) -> None:
        assert type_problem({**self.SCALAR, "type": "scaler"}) == (
            "Input should be 'struct', 'scalar' or 'external'"
        )

    def test_a_header_the_inclusion_cannot_spell_is_refused_in_its_own_sentence(self) -> None:
        external = {"type": "external", "name": "Os_t", "header": "os types.h"}
        assert type_problem(external) == "a header spelling cannot contain whitespace"

    def test_a_scalar_whose_derived_limits_are_not_finite_is_refused(self) -> None:
        """What the analysis files as ``schema`` of the type alone, after the models took it,
        where the type states no limits, as it holds every declaration's datatype and
        conversion."""
        doubled = {**self.SCALAR, "datatype": "float64", "conversion": {"factor": 2}}
        says = (
            "the limits derived from 'float64' and this conversion are not finite; state finite "
            "limits beside it"
        )
        assert type_problem(doubled) == says
        assert type_problem({**doubled, "conversion": {"factor": 0.5}}) is None

    def test_a_scalar_that_states_its_limits_is_taken(self) -> None:
        """Stated limits are what the type fixes for every declaration naming it, so its
        derived ones reach nothing: the type is taken, as the analysis takes it."""
        doubled = {**self.SCALAR, "datatype": "float64", "conversion": {"factor": 2}}
        assert type_problem({**doubled, "limits": {"min": 0, "max": 1}}) is None

    def test_the_models_are_asked_first(self) -> None:
        doubled = {**self.SCALAR, "datatype": "float64", "conversion": {"factor": 2}}
        assert type_problem({**doubled, "limits": {"min": 1, "max": 0}}) == (
            "min (1) is greater than max (0)"
        )

    def test_an_entry_is_not_changed_by_being_asked_about(self) -> None:
        written = {**self.SCALAR, "limits": {"min": 0, "max": 5}}
        before = {**written}
        type_problem(written)
        assert written == before


class TestTheBoundsTheSchemasPublish:
    """What a model bounds, an editor bound to the schema is told: the ends of every number, the
    shortest and longest text and the fewest entries, as the model holds them."""

    HIGHEST = 18446744073709551615
    LOWEST = -9223372036854775808

    @staticmethod
    def published(model: Any, definition: str, key: str, branch: int | None = None) -> Any:
        node = model.model_json_schema()["$defs"][definition]["properties"][key]
        return node["anyOf"][branch] if branch is not None else node

    @pytest.mark.parametrize(
        ("definition", "key", "branch"),
        [
            ("ConstantDeclaration", "value", 0),
            ("Enumerator", "value", None),
            ("Limits", "min", 0),
            ("Limits", "max", 0),
        ],
    )
    def test_a_number_is_published_from_the_lowest_to_the_highest_64_bits_hold(
        self, definition: str, key: str, branch: int | None
    ) -> None:
        node = self.published(ComponentFile, definition, key, branch)
        assert node["type"] == "integer"
        assert (node["minimum"], node["maximum"]) == (self.LOWEST, self.HIGHEST)

    @pytest.mark.parametrize(
        ("definition", "key"), [("Member", "dimensions"), ("ValueBlock", "dimensions")]
    )
    def test_a_dimension_is_published_from_one_to_the_highest_64_bits_hold(
        self, definition: str, key: str
    ) -> None:
        node = self.published(ComponentFile, definition, key)["items"]["anyOf"][0]
        assert (node["minimum"], node["maximum"]) == (1, self.HIGHEST)

    def test_an_init_integer_is_published_from_the_lowest_to_the_highest_64_bits_hold(
        self,
    ) -> None:
        node = ComponentFile.model_json_schema()["$defs"]["InitScalar"]["anyOf"][0]
        assert (node["minimum"], node["maximum"]) == (self.LOWEST, self.HIGHEST)

    @pytest.mark.parametrize(
        ("definition", "key", "branch"),
        [
            ("Measurement", "name", None),
            ("Measurement", "typename", 0),
            ("Component", "raster", 0),
            ("ScalarType", "name", None),
            ("Enumerator", "name", None),
            ("ExternalType", "header", None),
        ],
    )
    def test_a_text_is_published_as_at_least_one_character(
        self, definition: str, key: str, branch: int | None
    ) -> None:
        assert self.published(ComponentFile, definition, key, branch)["minLength"] == 1

    @pytest.mark.parametrize(
        ("definition", "key", "branch", "longest"),
        [
            ("Measurement", "name", None, 128),
            ("Measurement", "typename", 0, 128),
            ("ScalarType", "name", None, 128),
            ("Component", "raster", 0, 8),
        ],
    )
    def test_a_name_is_published_with_its_longest(
        self, definition: str, key: str, branch: int | None, longest: int
    ) -> None:
        assert self.published(ComponentFile, definition, key, branch)["maxLength"] == longest

    @pytest.mark.parametrize(
        ("definition", "key"),
        [
            ("EnumConversion", "enumerators"),
            ("StructType", "members"),
            ("ValueBlock", "dimensions"),
        ],
    )
    def test_a_list_that_may_not_be_empty_is_published_as_one_entry_at_least(
        self, definition: str, key: str
    ) -> None:
        node = self.published(ComponentFile, definition, key)
        node = node["anyOf"][0] if "anyOf" in node else node
        assert node["minItems"] == 1

    def test_a_component_lists_its_types_and_constants_as_one_entry_at_least(self) -> None:
        for key in ("types", "constants"):
            assert self.published(ComponentFile, "Component", key, 0)["minItems"] == 1

    def test_a_section_is_published_by_a_name_of_a_character_and_an_alignment_of_64_bits(
        self,
    ) -> None:
        properties = SectionsFile.model_json_schema()["$defs"]["SectionDeclaration"]["properties"]
        assert properties["section"]["minLength"] == 1
        assert (properties["alignment"]["minimum"], properties["alignment"]["maximum"]) == (
            1,
            self.HIGHEST,
        )

    def test_a_plugin_is_published_as_a_text_of_a_character_at_least(self) -> None:
        plugins = ProjectFile.model_json_schema()["$defs"]["Project"]["properties"]["plugins"]
        assert plugins["items"]["minLength"] == 1


class TestTheValueARefusalQuotes:
    """A finding quotes what the value was as the file spells it, json's ``null``, ``true`` and
    double quotes where python's spelling was ``None``, ``True`` and single quotes."""

    @pytest.mark.parametrize(
        ("value", "spelled"),
        [
            (None, "null"),
            (True, "true"),
            (False, "false"),
            ("a b", '"a b"'),
            ({"name": "V", "volatile": False}, '{"name": "V", "volatile": false}'),
            ([1, None, 1.5], "[1, null, 1.5]"),
            ((1, 2), "[1, 2]"),
            ({1: 2}, '{"1": 2}'),
            ("25°C", '"25°C"'),
        ],
    )
    def test_a_value_is_spelled_as_json_spells_it(self, value: Any, spelled: str) -> None:
        assert written(value) == spelled

    @pytest.mark.parametrize("value", [inf, -inf, {"a": [1, -inf]}, ["x", inf]])
    def test_a_number_no_double_holds_is_not_spelled(self, value: Any) -> None:
        """The file wrote ``1e400``, or any literal past a double, and python's reader kept only
        that it is infinite: json has no spelling of it, and python's own, ``Infinity``, is what
        DDD's reader refuses as no json."""
        assert written(value) is None

    def test_a_number_no_double_holds_past_what_is_shown_is_not_asked_about(self) -> None:
        assert (
            written([*range(100), inf])
            == "[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16..."
        )

    def test_a_character_that_does_not_print_is_escaped(self) -> None:
        """As python's spelling escaped it, so that a line feed does not end a finding's line and
        an escape code does not reach a terminal: a line feed, an escape, a right-to-left
        override and DEL."""
        assert written(["a\nb", "\x1b[7m", "\u202e", "\x7f"]) == (
            '["a\\nb", "\\u001b[7m", "\\u202e", "\\u007f"]'
        )

    @pytest.mark.parametrize("shown", [59, 60])
    def test_a_value_of_sixty_characters_or_fewer_is_spelled_whole(self, shown: int) -> None:
        """Its json text, quotes and brackets counted: the sixtieth character is still shown."""
        text = "x" * (shown - 2)
        assert written(text) == f'"{text}"'
        assert written([text[:-2]]) == f'["{text[:-2]}"]'

    @pytest.mark.parametrize("shown", [61, 62])
    def test_a_value_of_sixty_one_characters_is_cut_to_fifty_seven_and_dots(
        self, shown: int
    ) -> None:
        text = "x" * (shown - 2)
        assert written(text) == '"' + "x" * 56 + "..."
        assert written([text[:-2]]) == '["' + "x" * 55 + "..."

    def test_a_value_longer_than_is_shown_is_cut(self) -> None:
        assert written("x" * 100) == '"' + "x" * 56 + "..."
        assert (
            written(list(range(10**6)))
            == "[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16..."
        )

    def test_a_value_deeper_than_python_s_stack_is_spelled(self) -> None:
        """An ``init`` fifty thousand levels deep ended ``ddd check`` in python's
        ``RecursionError``, spelling all of it to quote sixty characters."""
        value: Any = 1
        for _ in range(100_000):
            value = [value]
        assert written(value) == "[" * 57 + "..."

    def test_what_no_json_holds_is_spelled_as_python_spells_it_quoted(self) -> None:
        """A model's own validator may hand on what no document holds."""

        class Odd:
            def __repr__(self) -> str:
                return "odd"

        assert written({"k": Odd()}) == '{"k": "odd"}'


class TestWhichOfTwoRefusalsStands:
    """A refusal of a whole object, which a rule of its model raises, and one at a key of it: the
    key's stands, and the object's is left out as explained by a finding under it - a ``missing``
    key's among them, since a ``missing`` key is placed at its key rather than at the object."""

    def test_the_refusal_at_the_key_stands(self) -> None:
        document = {"x": {"y": 1}}
        error = ValidationError.from_exception_data(
            "X",
            [
                {
                    "type": "value_error",
                    "loc": ("x",),
                    "input": document["x"],
                    "ctx": {"error": ValueError("the whole of it")},
                },
                {"type": "missing", "loc": ("x", "axis"), "input": document["x"]},
            ],
        )
        assert refusals(error, document) == [(("x", "axis"), "Field required")]


class Adc(BaseModel):
    type: Literal["adc"]
    size: int


class Pwm(BaseModel):
    type: Literal["pwm"]


type Pin = Annotated[Adc | Pwm, Field(discriminator="type")]


class Line(BaseModel):
    """A line of a port, which a plugin reads from a text such as ``"PA7"``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    port: Literal["A", "B"]
    bit: int = Field(le=15)


class Gpio(Line):
    type: Literal["gpio"]


class Taken(Line):
    @model_validator(mode="after")
    def refuse(self) -> Self:
        raise ValueError("this line is taken")


@dataclass(config=ConfigDict(extra="forbid"))
class Wire:
    port: str
    bit: int


class Timed(BaseModel):
    time: int = Field(alias="sample-time")
    number: int = Field(alias="int", le=15)


def parts(text: Any) -> Any:
    """``text`` as a line, less what it does not have. What is no text is handed on as it is."""
    if not isinstance(text, str):
        return text
    return {key: read for key, read in (("port", text[1:2]), ("bit", text[2:])) if read}


def numbers(text: str) -> list[str]:
    return text.split("-")


OfAPort: Final = Annotated[Line, BeforeValidator(parts)]
Code: Final = Annotated[str, Field(pattern="^[a-z]+$")]

NO_PORT: Final = "Input should be 'A' or 'B' (got: \"Z\")"
NO_BIT: Final = 'Input should be less than or equal to 15 (got: "99")'
NO_NUMBER: Final = "Input should be a valid integer, unable to parse string as an integer"
NO_CODE: Final = "String should match pattern '^[a-z]+$'"


class TestSeveralValuesMadeOfOne:
    """A plugin may read one value of the file as several. What is refused of them is at that value,
    which is all that the file has, and each of them is told: they fell together as one finding, as
    the types that a value may be of do."""

    @staticmethod
    def told(field: Any, written: Any) -> list[tuple[Place, str]]:
        model, document = create_model("Held", pin=(field, ...)), {"pin": written}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        return refusals(refused.value, document, model=model)

    @pytest.mark.parametrize(
        ("field", "written", "at", "said"),
        [
            (OfAPort, "PZ99", (), [NO_PORT, NO_BIT]),
            (list[OfAPort], ["PA7", "PZ99"], (1,), [NO_PORT, NO_BIT]),
            (dict[str, OfAPort], {"gpio": "PZ99"}, ("gpio",), [NO_PORT, NO_BIT]),
            (dict[OfAPort, int], {"PZ99": 1}, ("PZ99",), [NO_PORT, NO_BIT]),
            (dict[OfAPort | int, int], {"PZ99": 1}, ("PZ99",), [NO_PORT, NO_BIT]),
            (dict[OfAPort, int], {"PA": 1}, ("PA",), ['the key "bit": Field required']),
            (
                Annotated[
                    Gpio | Pwm,
                    Field(discriminator="type"),
                    BeforeValidator(lambda pin: {"type": "gpio", **parts(pin["gpio"])}),
                ],
                {"gpio": "PZ99"},
                ("gpio",),
                [NO_PORT, NO_BIT],
            ),
            (
                Annotated[
                    dict[Code, int | Code], BeforeValidator(lambda text: {text[:2]: text[3:]})
                ],
                "PA=Z",
                (),
                [f'{NO_CODE} (got: "PA")', f'{NO_CODE} (got: "Z")'],
            ),
            (
                Annotated[tuple[int, Annotated[int, Field(le=15)]], BeforeValidator(numbers)],
                "x-99",
                (),
                [f'{NO_NUMBER} (got: "x")', NO_BIT],
            ),
            (
                Annotated[
                    tuple[Annotated[int, Field(le=5)], Annotated[int, Field(le=7)]],
                    BeforeValidator(lambda number: (number, number)),
                ],
                9,
                (),
                [f"Input should be less than or equal to {most} (got: 9)" for most in (5, 7)],
            ),
            (
                Annotated[Timed, BeforeValidator(lambda _: {"sample-time": "x", "int": 99})],
                "x/99",
                (),
                [f'{NO_NUMBER} (got: "x")', "Input should be less than or equal to 15 (got: 99)"],
            ),
            (
                Annotated[
                    tuple[int | Code, Timed],
                    BeforeValidator(lambda _: ("on", {"sample-time": "x", "int": 99})),
                ],
                "on x/99",
                (),
                [f'{NO_NUMBER} (got: "x")', "Input should be less than or equal to 15 (got: 99)"],
            ),
            (
                Annotated[list[Line], BeforeValidator(lambda pins: [*pins.values()])],
                {"left": {"port": "A", "bit": 7}, "right": {"port": "Z", "bit": "99"}},
                ("right",),
                [NO_PORT, NO_BIT],
            ),
        ],
        ids=[
            "of-a-text",
            "of-a-text-in-an-array",
            "of-a-text-by-name",
            "of-a-name",
            "of-a-name-that-may-be-a-number",
            "of-a-name-that-lacks-one",
            "of-a-text-under-the-name-of-its-kind",
            "a-name-and-what-it-names-of-a-text",
            "an-array-of-a-text",
            "equal-ones-of-a-number",
            "under-keys-that-look-like-types",
            "under-such-keys-after-a-value-of-several-types",
            "of-an-object-by-name",
        ],
    )
    def test_each_that_is_refused_is_told(
        self, field: Any, written: Any, at: Place, said: list[str]
    ) -> None:
        assert self.told(field, written) == [(("pin", *at), sentence) for sentence in said]

    @pytest.mark.parametrize(
        ("field", "written", "said"),
        [
            (OfAPort, "PA", ['the key "bit": Field required']),
            (OfAPort, "PZ", [NO_PORT, 'the key "bit": Field required']),
            (OfAPort, "", ['the key "port": Field required', 'the key "bit": Field required']),
            (
                Annotated[Pin, BeforeValidator(lambda _: {"size": 1})],
                "1",
                ['the key "type": Field required'],
            ),
            (Annotated[tuple[int, int], BeforeValidator(numbers)], "1", ["Field required"]),
            (
                Annotated[
                    create_model(
                        "Held",
                        timing=(Annotated[Any, PlainValidator(Timed.model_validate)], ...),
                    ),
                    BeforeValidator(lambda _: {"timing": {"int": 1}}),
                ],
                "1",
                ['the key "sample-time": Field required'],
            ),
        ],
        ids=[
            "alone",
            "beside-a-mistake",
            "all-of-them",
            "that-tells-the-kind",
            "one-by-its-place",
            "that-looks-like-a-type",
        ],
    )
    def test_one_that_is_lacking_is_named(self, field: Any, written: str, said: list[str]) -> None:
        """The place cannot name it: the file has a text there, and no key under it."""
        assert self.told(field, written) == [(("pin",), sentence) for sentence in said]

    @pytest.mark.parametrize(
        ("closed", "said"),
        [(Line, "Extra inputs are not permitted"), (Wire, "Unexpected keyword argument")],
        ids=["a-model", "a-dataclass"],
    )
    def test_one_that_is_too_many_is_told(self, closed: Any, said: str) -> None:
        """Each of two, though they look like types and no keys."""
        pin = {"port": "A", "bit": "x", "pull-up": 1, "open-drain": 2}
        assert self.told(Annotated[closed, BeforeValidator(lambda _: pin)], "PAx^*") == [
            (("pin",), f'{NO_NUMBER} (got: "x")'),
            (("pin",), f"{said} (got: 1)"),
            (("pin",), f"{said} (got: 2)"),
        ]

    def test_what_several_types_refuse_of_one_is_one_sentence(self) -> None:
        made = BeforeValidator(lambda text: dict(zip("ab", text, strict=True)))
        said = [f'{NO_CODE} (got: "{letter}")' for letter in "XY"]
        assert self.told(Annotated[dict[str, int | Code], made], "XY") == [
            (("pin",), sentence) for sentence in said
        ]

    @pytest.mark.parametrize("by_name", ["first", "last"])
    def test_what_several_types_refuse_beside_one_with_names_is_one_sentence(
        self, by_name: str
    ) -> None:
        """Of a number or numbers by name, where ``float`` may be a name as well as a type."""
        number = Annotated[int | float, Field(description="a union in the union")]
        several = dict[str, number]
        field = several | number if by_name == "first" else number | several
        assert self.told(field, "big") == [(("pin",), 'Input should be an object (got: "big")')]

    def test_what_several_types_refuse_of_an_element_is_one_sentence(self) -> None:
        """Beside an element of another type, which has keys of any name."""
        field = tuple[dict[str, int], Annotated[int, Field(le=15)] | Code]
        assert self.told(field, [{"a": "x"}, 99]) == [
            (("pin", 0, "a"), f'{NO_NUMBER} (got: "x")'),
            (("pin", 1), "Input should be less than or equal to 15 (got: 99)"),
        ]

    @pytest.mark.parametrize("other", [int, float, bool, Pwm, list[int], dict[str, int]])
    def test_a_type_that_takes_no_text_adds_nothing(self, other: Any) -> None:
        """The text is a line of a port then, and what is wrong with that is what is wrong."""
        for field in (OfAPort | other, other | OfAPort):
            assert self.told(field, "PZ99") == [(("pin",), NO_PORT), (("pin",), NO_BIT)]

    @pytest.mark.parametrize(
        ("other", "said"),
        [(Code, NO_CODE), (date, "Input should be a valid date or datetime, ")],
        ids=["a-name", "a-date"],
    )
    def test_a_type_that_takes_another_text_says_so(self, other: Any, said: str) -> None:
        for field in (OfAPort | other, other | OfAPort):
            told = [sentence for _, sentence in self.told(field, "PZ99")]
            (itself,) = [sentence for sentence in told if sentence not in (NO_PORT, NO_BIT)]
            assert len(told) == 3, told
            assert itself.startswith(said), itself
            assert itself.endswith('(got: "PZ99")'), itself

    def test_a_rule_over_what_a_type_has_made_is_told(self) -> None:
        """Beside what another type lacks. The rule was handed an object, which the file does not
        have: what is lacking is not in there."""
        taken = [(("pin",), 'this line is taken (got: {"port": "A", "bit": "9"})')]
        line = Annotated[Taken, BeforeValidator(parts)]
        other = Annotated[Adc, BeforeValidator(lambda _: {"type": "adc"})]
        assert self.told(line, "PA9") == taken
        assert self.told(line | other, "PA9") == [
            *taken,
            (("pin",), 'the key "size": Field required'),
        ]

    @pytest.mark.parametrize(
        ("held", "written", "at", "said"),
        [
            (int | Code, "X1", (), f'{NO_CODE} (got: "X1")'),
            (dict[str, int | Code], {"a": "X1"}, ("a",), f'{NO_CODE} (got: "X1")'),
        ],
        ids=["itself", "by-name"],
    )
    def test_what_several_types_refuse_where_a_validator_asks_them_is_one_sentence(
        self, held: Any, written: Any, at: Place, said: str
    ) -> None:
        """One of the plugin's own, which pydantic's schema of the model says nothing of."""
        field = Annotated[Any, PlainValidator(TypeAdapter(held).validate_python)]
        assert self.told(field, written) == [(("pin", *at), said)]

    @pytest.mark.parametrize(
        ("told_apart_by", "said"),
        [
            ("type", "Input should be 'adc' or 'pwm' (got: \"1\")"),
            (Discriminator(lambda _: None), "Field required"),
        ],
        ids=["a-key", "a-function"],
    )
    def test_an_object_of_no_kind_is_not_told_to_be_lacking(
        self, told_apart_by: Any, said: str
    ) -> None:
        """It is there. A function that tells the kinds apart has no key to name, either."""
        kinds = Annotated[Adc, Tag("adc")] | Annotated[Pwm, Tag("pwm")]
        inner = Annotated[kinds, Field(discriminator=told_apart_by)]
        pin = create_model("Held", inner=(inner, ...))
        field = Annotated[pin, BeforeValidator(lambda text: {"inner": {"type": text}})]
        assert self.told(field, "1") == [(("pin",), said)]

    def test_an_array_is_not_told_to_lack_what_was_refused_in_it(self) -> None:
        """pydantic counts the elements that it has taken."""
        pins = Annotated[tuple[int, ...], Field(min_length=1), BeforeValidator(lambda t: (t,))]
        assert self.told(pins, "x") == [(("pin",), f'{NO_NUMBER} (got: "x")')]

    @pytest.mark.parametrize(
        ("held", "said"),
        [
            (99, "Input should be less than or equal to 15 (got: 99)"),
            ("x", f'{NO_NUMBER} (got: "x")'),
            ([1], "Input should be a valid integer (got: [1])"),
        ],
        ids=["a-number", "a-text", "an-array"],
    )
    @pytest.mark.parametrize("name", [Code, Code | Literal["BAT"]], ids=["one-type", "several"])
    def test_a_key_and_what_it_holds_are_each_refused(
        self, name: Any, held: Any, said: str
    ) -> None:
        """At the key, which is the place of both."""
        field = dict[name, Annotated[int, Field(le=15)]]
        assert self.told(field, {"PA": held}) == [
            (("pin", "PA"), f'{NO_CODE} (got: "PA")'),
            (("pin", "PA"), said),
        ]

    def test_what_several_types_refuse_of_a_key_is_one_sentence(self) -> None:
        """Though it names an object by name, where a key may be spelled like a type."""
        field = dict[int | Code, dict[str, dict[str, int]]]
        assert self.told(field, {"X1": {}}) == [(("pin", "X1"), f'{NO_CODE} (got: "X1")')]

    def test_a_key_may_be_spelled_like_pydantic_s_word_for_one(self) -> None:
        assert self.told(dict[Code, int], {"[key]": "x"}) == [
            (("pin", "[key]"), f'{NO_CODE} (got: "[key]")'),
            (("pin", "[key]"), f'{NO_NUMBER} (got: "x")'),
        ]


class Wires(TypedDict):
    pin: Pin


class Socket(BaseModel):
    held: int | Wires


class Unbound:
    """What stands for something there is only at times, as a framework has it for a request."""

    @property
    def __class__(self) -> type:
        raise RuntimeError("there is no request")


class Rows:
    """An array of a library's, which answers neither yes nor no when it is compared."""

    def __eq__(self, other: object) -> bool:
        raise ValueError("equal in some places")

    def __repr__(self) -> str:
        return "rows"


class Lead(BaseModel):
    type: Literal["lead"]
    lead: Any
    size: int


class Short(BaseModel):
    """A pin that has a short form, under the name of its kind, which the plugin takes apart."""

    type: Literal["short"]
    held: Literal["right"]
    label: str = ""
    pull: Any = 0


class Kept(Short):
    """One whose model keeps the short form beside what the plugin has made of it."""

    short: Any


FORMS: Final = [(Short, "stated"), (Short, ""), (Kept, "stated"), (Kept, "")]
"""How a plugin reads a pin that has a short form, and how the document writes it."""

OF_FORMS: Final = ["taken-away", "taken-away-by-its-key", "kept", "kept-by-its-key"]

ONE_OF_EACH_SORT: Final = {
    "label": "fan 2",
    "pull": None,
    "note": 1,
    "on": True,
    "taps": [4],
    "span": {"low": 0},
}
"""What a pin has beside its short form, of which its model knows the first two."""


class Low(BaseModel):
    type: Literal["low"]
    size: int = Field(le=15, strict=True)
    other: Any = None


class Strict(BaseModel, extra="forbid"):
    type: Literal["strict"]
    width: int = 0
    size: int = Field(le=15, strict=True)


class Nest(BaseModel):
    """A nest holds another one under the name of its kind."""

    type: Literal["nest"]
    nest: InANest = None
    size: int = 0


type InANest = Annotated[Nest | Pwm, Field(discriminator="type")] | None


class Board(BaseModel):
    type: Literal["board"]
    pin: Pin


class Case(BaseModel):
    """A case holds another one, by which it is known to be a case, or some numbers."""

    size: int = Field(le=15)
    case: InACase
    known: bool


type InACase = Annotated[
    Annotated[Case, BeforeValidator(lambda case: {**case, "known": True}), Tag("case")]
    | Annotated[dict[str, int], Tag("numbers")],
    Discriminator(lambda held: "case" if "case" in held else "numbers"),
]


class Lid(BaseModel):
    type: Literal["lid"]
    size: int = Field(le=15)


class Tray(BaseModel):
    """A tray holds others, and lids, under the name of its kind."""

    type: Literal["tray"]
    size: int = Field(le=15)
    tray: list[InATray]


def in_bits(pin: Any) -> Any:
    """Each is written under its kind, and may have its size in bytes."""
    ((kind, held),) = pin.items()
    keys = dict(held)
    return {"type": kind, "size": 8 * keys.pop("bytes", 1), **keys}


type InATray = Annotated[Tray | Lid, Field(discriminator="type"), BeforeValidator(in_bits)]

type Sizes = Annotated[list[int], BeforeValidator(lambda sizes: [*sizes.values()])]


class Rack(BaseModel, extra="allow"):
    __pydantic_extra__: dict[str, Annotated[Lead | Pwm, Field(discriminator="type")]]
    pin: Pin


class Ends(BaseModel):
    one: Pin | Wires
    other: Annotated[Lead | Pwm, Field(discriminator="type")] | Wires


def copied(value: Any) -> Any:
    """A validator of a plugin's, which hands on another object than the document's."""
    return dict(value)


class SlowAdc(Adc):
    mode: Literal["slow"]


class FastAdc(Adc):
    mode: Literal["fast"]


type AnyAdc = Annotated[SlowAdc | FastAdc, Field(discriminator="mode")]

type Again = Annotated[
    Annotated[Again, Tag("again")] | Annotated[Lead, Tag("lead")],
    Discriminator(lambda pin: pin["type"]),
]


class TestTheKindsOnTheWayToARefusal:
    """:func:`with_kinds` finds them where the model's schema has them, whichever release of
    pydantic wrote the way (``TestThePlaceHasNoKindOfAPluginS`` of ``test_loading.py`` is of the one
    that is installed)."""

    @staticmethod
    def known(ways: list[Way]) -> list[tuple[int | str, bool]]:
        """The kind that each of ``ways`` ends with, and whether it knows a key of its own name."""
        return [
            (way[-1].name, way[-1].knows(way[-1].name)) for way in ways if isinstance(way[-1], Kind)
        ]

    @pytest.mark.parametrize("called", ["Wires", "typed-dict"])
    def test_a_type_may_be_called_by_its_name_or_by_its_sort(self, called: str) -> None:
        """Releases 2.9 and 2.10 write the second of a typed dict, and later ones the first."""
        (way,) = with_kinds([("held", called, "pin", "adc", "size")], Socket)
        assert way == ("held", called, "pin", Kind("adc"), "size")
        assert [type(step) for step in way] == [str, Tried, str, Kind, str]

    @pytest.mark.parametrize(
        "held",
        [
            create_model("Held", pin=(Pin, ...)),
            Rack,
            create_model("Held", pin=(Annotated[Pin, BeforeValidator(copied)], ...)),
        ],
        ids=["alone", "beside-free-keys-of-other-kinds", "read-in-another-form"],
    )
    def test_a_kind_is_told_from_a_key_however_it_is_held(self, held: type[BaseModel]) -> None:
        assert with_kinds([("pin", "adc", "size")], held) == [("pin", Kind("adc"), "size")]

    def test_a_key_of_a_field_is_none_of_the_free_ones(self) -> None:
        """Where these hold pins of other kinds."""
        ways = with_kinds([("pin", "lead"), ("other", "lead")], Rack)
        assert ways == [("pin", "lead"), ("other", Kind("lead"))]

    def test_a_key_in_a_key_of_its_name_is_no_kind(self) -> None:
        held = create_model("Held", pin=(create_model("Inner", pin=(Pin, ...)), ...))
        ways = [("pin", "pin"), ("pin", "pin", "adc", "size")]
        assert with_kinds(ways, held) == [("pin", "pin"), ("pin", "pin", Kind("adc"), "size")]

    def test_a_field_that_is_read_along_a_path_is_met_at_its_end(self) -> None:
        """A key of the path is no way to the field by itself."""
        read = Field(validation_alias=AliasPath("pins", "main"))
        held = create_model("Held", first=(Pin, read))
        ways = [("pins", "main", "adc"), ("main", "main", "adc")]
        assert with_kinds(ways, held) == [("pins", "main", Kind("adc")), ways[1]]

    @pytest.mark.parametrize(
        "lead",
        [
            Lead,
            create_model("Called", type=(Literal["lead"], ...), made=(int, Field(alias="lead"))),
            create_model(
                "Along",
                type=(Literal["lead"], ...),
                made=(int, Field(validation_alias=AliasPath("lead", 0))),
            ),
            Annotated[Lead, AfterValidator(copied)],
            Annotated[Lead, BeforeValidator(copied)],
            dict[str, Any],
            dict[str, int],
            Annotated[
                Annotated[Pwm, Tag("bare")] | Annotated[Lead, Tag("bound")],
                Discriminator(lambda lead: "bound" if "lead" in lead else "bare"),
            ],
            Annotated[
                Annotated[Lead, Tag("bound")] | Annotated[Pwm, Tag("bare")],
                Discriminator(lambda lead: "bound" if "lead" in lead else "bare"),
            ],
            Pwm | Lead,
            Lead | Pwm,
        ],
        ids=[
            "of-a-model",
            "by-its-alias",
            "along-a-path",
            "read-and-then-checked",
            "read-in-another-form",
            "of-any-keys",
            "of-any-keys-with-a-number",
            "of-the-last-of-its-kinds",
            "of-the-first-of-its-kinds",
            "of-the-last-of-several-types",
            "of-the-first-of-several-types",
        ],
    )
    def test_a_kind_may_know_a_key_of_its_own_name(self, lead: Any) -> None:
        kinds = Annotated[lead, Tag("lead")] | Annotated[Pwm, Tag("pwm")]
        pin = Annotated[kinds, Discriminator(lambda pin: pin["type"])]
        ways = with_kinds([("pin", "lead"), ("pin", "pwm")], create_model("Held", pin=(pin, ...)))
        assert self.known(ways) == [("lead", True), ("pwm", False)]

    @pytest.mark.parametrize(
        "pwm",
        [Annotated[Any, PlainValidator(copied)], Any, Pwm | Low, list[Pwm]],
        ids=["code-alone", "anything", "one-of-several-types", "an-array"],
    )
    def test_what_reads_no_such_key_knows_none(self, pwm: Any) -> None:
        kinds = Annotated[Lead, Tag("lead")] | Annotated[pwm, Tag("pwm")]
        pin = Annotated[kinds, Discriminator(lambda pin: pin["type"])]
        ways = with_kinds([("pin", "pwm")], create_model("Held", pin=(pin, ...)))
        assert self.known(ways) == [("pwm", False)]

    def test_a_model_was_given_the_keys_that_it_knows_and_those_it_refused(self) -> None:
        """Of one pin. Another one of the kind may have had none that is unknown to it."""
        held = create_model("Held", pins=(list[Pin], ...))
        ways = [("pins", 0, "pwm", "pwm"), ("pins", 0, "pwm", "odd"), ("pins", 1, "pwm", "type")]
        kinds = [way[2] for way in with_kinds(ways, held)]
        assert [
            [key for key in ("type", "pwm", "odd", "size") if kind.was_given(key)]
            for kind in kinds
            if isinstance(kind, Kind)
        ] == [["type", "pwm", "odd"], ["type", "pwm", "odd"], ["type"]]

    def test_what_a_model_refused_is_said_of_its_own_kind(self) -> None:
        """A board and the pin on it have each a key that is unknown to its model."""
        board = Annotated[Board | Pwm, Field(discriminator="type")]
        ways = with_kinds(
            [("held", "board", "odd"), ("held", "board", "pin", "pwm", "old")],
            create_model("Held", held=(board, ...)),
        )
        assert [
            (step.name, [key for key in ("odd", "old") if step.was_given(key)])
            for way in ways
            for step in way
            if isinstance(step, Kind)
        ] == [("board", ["odd"]), ("board", ["odd"]), ("pwm", ["old"])]

    def test_a_kind_that_is_one_of_several_again_is_followed_into_each(self) -> None:
        pin = Annotated[
            Annotated[AnyAdc, Tag("adc")] | Annotated[Pwm, Tag("pwm")],
            Discriminator(lambda pin: pin["type"]),
        ]
        ways = [("pin", "adc", "slow", "size"), ("pin", "adc", "fast", "size")]
        assert with_kinds(ways, create_model("Held", pin=(pin, ...))) == [
            ("pin", Kind("adc"), Kind("slow"), "size"),
            ("pin", Kind("adc"), Kind("fast"), "size"),
        ]

    def test_a_kind_that_is_itself_again_has_an_end(self) -> None:
        """pydantic builds such a model, and refuses an object that has no other kind."""
        model, document = create_model("Held", pin=(Again, ...)), {"pin": {"type": "again"}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        assert [place for place, _ in refusals(refused.value, document, model=model)] == [("pin",)]
        assert with_kinds([("pin", "again", "again", "lead")], model) == [
            ("pin", Kind("again"), Kind("again"), Kind("lead"))
        ]

    def test_what_comes_after_a_step_of_the_plugin_s_own_is_no_kind(self) -> None:
        """A validator may ask another model, which has keys of its own."""
        ways = [("held", "lead", "pin", "adc"), ("held", "lead", "pwm", "size")]
        read = Annotated[Board | Pwm, Field(discriminator="type"), BeforeValidator(copied)]
        held = create_model("Held", held=(read, ...))
        assert with_kinds(ways, held) == ways

    @pytest.mark.parametrize(
        ("made", "said"),
        [
            ({"lead": Unbound()}, "Field required"),
            ({"lead": Rows()}, "Field required"),
            ({"lead": 3, "size": Rows()}, 'Input should be a valid integer (got: "rows")'),
        ],
        ids=["of-no-class", "not-to-be-compared", "refused"],
    )
    def test_a_value_that_tells_nothing_of_itself_ends_no_run(
        self, made: dict[str, Any], said: str
    ) -> None:
        """A validator of the plugin's own may put one into a pin, and leave something else out."""
        read = BeforeValidator(lambda pin: {"type": "lead", **made})
        pin = Annotated[Lead | Pwm, Field(discriminator="type"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"lead": {"lead": 3}, "note": "spare"}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        assert refusals(refused.value, document, model=model) == [(("pin", "lead", "size"), said)]

    @pytest.mark.parametrize(
        "size", [20, "x", None, True], ids=["number", "letter", "null", "true"]
    )
    @pytest.mark.parametrize(
        ("kind", "name", "other"),
        [(Low, "low", []), (Strict, "strict", [("pin", "other")])],
        ids=["beside-one-that-the-model-knows", "beside-one-that-it-refuses"],
    )
    def test_a_value_that_the_file_has_elsewhere_too_is_refused_where_the_way_leads(
        self, kind: type[BaseModel], name: str, other: list[Place], size: Any
    ) -> None:
        """The plugin made it of a text under the name of the kind, and python has the same one for
        both. The model was given the ``other``, which is no old name of the ``size`` then."""
        read = BeforeValidator(lambda pin: {"type": name, "size": size, "other": pin["other"]})
        pin = Annotated[kind | Pwm, Field(discriminator="type"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"type": name, "other": size, name: {"size": f"{size} us"}}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", name, "size"), *other]

    @pytest.mark.parametrize(
        ("read", "document", "at"),
        [
            (Sizes, {"low": 1, "high": "x"}, ("high",)),
            (
                Annotated[
                    create_model("Made", made=(create_model("Bank", sizes=(Sizes, ...)), ...)),
                    BeforeValidator(lambda bank: {"made": bank}),
                ],
                {"sizes": {"low": 1, "high": "x"}},
                ("made", "sizes", "high"),
            ),
        ],
        ids=["the-document", "in-what-the-plugin-makes-of-it"],
    )
    def test_an_index_is_the_key_of_the_object_that_is_read_as_an_array(
        self, read: Any, document: dict[str, Any], at: tuple[str, ...]
    ) -> None:
        """Which may be the document itself, and may come after a step that it does not have."""
        model = RootModel[read]
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        assert [place for place, _ in refusals(refused.value, document, model=model)] == [at]

    def test_an_index_that_the_schema_says_nothing_of_is_no_type_that_was_tried(self) -> None:
        """A function of the plugin's own may read the array, by a model that it asks itself."""
        by_itself = Annotated[Any, PlainValidator(TypeAdapter(list[Low]).validate_python)]
        flag = Annotated[int | bool, Field(union_mode="left_to_right")]
        model = create_model("Held", lows=(flag | by_itself, ...))
        document = {"lows": [{"type": "low", "size": 1}, {"type": "low", "size": "big"}]}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert ("lows", 1, "size") in [place for place, _ in told], told

    def test_an_array_of_another_model_s_keeps_its_indexes(self) -> None:
        """Which the document has by another name: they are no keys of the object that lacks it."""
        bank = create_model("Bank", sizes=(list[int], ...))
        read = BeforeValidator(lambda held: bank.model_validate({"sizes": held["widths"]}))
        model = create_model("Held", bank=(Annotated[Any, read], ...))
        document = {"bank": {"name": "a", "widths": [1, "x"]}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("bank", "sizes", 1)]

    @pytest.mark.parametrize("stated", [{"type": "low"}, {}], ids=["stated", "by-its-key"])
    @pytest.mark.parametrize("size", ["in bytes", 2], ids=["a-text", "another-number"])
    def test_a_number_that_is_worked_out_is_one_under_the_kind_that_the_plugin_takes_away(
        self, size: Any, stated: dict[str, str]
    ) -> None:
        """Whatever the pin has by that name as well."""
        read = BeforeValidator(lambda pin: {"type": "low", "size": 8 * pin["low"]["size"]})
        pin = Annotated[Low | Pwm, Field(discriminator="type"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {**stated, "low": {"size": 4}, "size": size}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "low", "size")]

    def test_a_number_that_is_worked_out_is_one_of_the_pin_beside_a_key_that_it_may_not_have(
        self,
    ) -> None:
        """Though that is named like the kind, and has one by that name as well."""
        read = BeforeValidator(lambda pin: {**pin, "size": 8 * pin["size"]})
        pin = Annotated[Strict | Pwm, Field(discriminator="type"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"type": "strict", "strict": {"size": 4}, "size": 2}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "size"), ("pin", "strict")]

    def test_a_pin_in_forty_others_is_read_at_once(self) -> None:
        """Each of them may be a kind and a key, and the readings that have come to one pin go on as
        one: there are more ways to read them all than could ever be tried."""
        model, pin = create_model("Held", pin=(InANest, ...)), {"type": "nest", "size": "x"}
        for _ in range(40):
            pin = {"type": "nest", "nest": pin}
        document = {"pin": pin}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", *["nest"] * 40, "size")]

    @staticmethod
    def of_a_short_form(
        kind: type[BaseModel], stated: str, pin: dict[str, Any], made: Any
    ) -> list[Place]:
        """Where ``made`` is refused, which a plugin makes of a ``pin`` that has a short form."""

        def read(pin: dict[str, Any]) -> dict[str, Any]:
            kept = {key: held for key, held in pin.items() if kind is Kept or key != "short"}
            return {**kept, "type": "short", "held": made}

        held = Annotated[kind | Pwm, Field(discriminator="type"), BeforeValidator(read)]
        model = create_model("Held", pin=(held, ...))
        document = {"pin": {**({"type": "short"} if stated else {}), **pin}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        return [place for place, _ in refusals(refused.value, document, model=model)]

    @pytest.mark.parametrize(("kind", "stated"), FORMS, ids=OF_FORMS)
    @pytest.mark.parametrize(
        ("short", "beside", "made"),
        [
            ("medium", {}, "MEDIUM"),
            (13, ONE_OF_EACH_SORT, 103),
            ("PC6", ONE_OF_EACH_SORT, None),
            ("PC6", ONE_OF_EACH_SORT, "short"),
            ("PH8", ONE_OF_EACH_SORT, {"port": "H", "bit": 8}),
            (1, {"label": "UART1"}, "UART1"),
            ("PA4", {"pull": 4}, 4),
            ("PE7", {"pull": "4 kOhm"}, 4),
            ("fast", {"pull": "0x40000000"}, 0),
            ("PB7", {"pull": {"invert": True}}, 1),
            ("PC7", {"pull": None}, "none"),
            ("", {"pull": []}, []),
            ("PA7", {"note": 16.5}, float("16.5")),
        ],
        ids=[
            "alone",
            "worked-out",
            "that-a-table-lacks",
            "named-like-the-kind",
            "taken-apart",
            "a-name-that-another-key-has-too",
            "a-number-that-another-key-has-too",
            "a-number-that-begins-the-text-of-another-key",
            "a-number-that-begins-an-address",
            "a-number-that-python-has-for-a-truth",
            "the-name-that-python-has-for-a-null",
            "nothing-beside-nothing",
            "a-number-that-a-key-has-which-the-model-does-not-know",
        ],
    )
    def test_a_plugin_makes_a_value_of_the_short_form(
        self, kind: type[BaseModel], stated: str, short: Any, beside: dict[str, Any], made: Any
    ) -> None:
        """Whatever it makes of it, and whatever else the pin has: the document does not tell."""
        pin = {"short": short, **beside}
        assert self.of_a_short_form(kind, stated, pin, made) == [("pin", "short")]

    @pytest.mark.parametrize(("kind", "stated"), FORMS, ids=OF_FORMS)
    @pytest.mark.parametrize("short", [[1, 12], {"bit": 12}], ids=["an-array", "an-object"])
    def test_a_value_that_a_plugin_makes_of_more_than_one_is_a_key_that_they_lack(
        self, kind: type[BaseModel], stated: str, short: Any
    ) -> None:
        pin = {"short": short, "pull": 12}
        assert self.of_a_short_form(kind, stated, pin, 12) == [("pin", "short", "held")]

    def test_a_short_form_that_is_refused_itself_has_made_the_other(self) -> None:
        """The model knows the key, and wants another value there."""
        narrow = create_model("Narrow", __base__=Lead, lead=(Annotated[int, Field(le=15)], ...))
        made = BeforeValidator(lambda pin: {**pin, "size": pin["lead"] / 8})
        held = Annotated[narrow | Pwm, Field(discriminator="type"), made]
        model, document = create_model("Held", pin=(held, ...)), {"pin": {"lead": 20}}
        document["pin"]["type"] = "lead"
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "lead"), ("pin", "lead")]

    @pytest.mark.parametrize("stated", [{"type": "low"}, {}], ids=["stated", "by-its-key"])
    def test_an_array_that_a_plugin_makes_of_an_object_is_of_the_key_that_has_it(
        self, stated: dict[str, str]
    ) -> None:
        """Whichever index is refused, and though the pin has no key of the array's name."""
        low = create_model(
            "Bank", type=(Literal["low"], ...), low=(Any, ...), sizes=(list[int], ...)
        )
        made = BeforeValidator(
            lambda pin: {**pin, "type": "low", "sizes": [each / 8 for each in pin["low"].values()]}
        )
        held = Annotated[low | Pwm, Field(discriminator="type"), made]
        model = create_model("Held", pin=(held, ...))
        document = {"pin": {**stated, "low": {"left": 8, "right": 300}}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "low", "sizes", 1)]

    @pytest.mark.parametrize("stated", [{"type": "strict"}, {}], ids=["stated", "by-its-key"])
    @pytest.mark.parametrize("beside", [{"width": 3}, {}], ids=["beside-a-number", "alone"])
    @pytest.mark.parametrize(
        "left", [{"at": 1}, 3, "24 mm"], ids=["an-object", "a-number", "a-text-that-has-the-value"]
    )
    def test_nothing_is_made_of_a_key_that_the_plugin_has_left(
        self, left: Any, beside: dict[str, int], stated: dict[str, str]
    ) -> None:
        """Which the model refuses as one that it does not know."""
        made = BeforeValidator(lambda pin: {**pin, "type": "strict", "size": 24})
        held = Annotated[Strict | Pwm, Field(discriminator="type"), made]
        model = create_model("Held", pin=(held, ...))
        document = {"pin": {**stated, "strict": left, **beside}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "size"), ("pin", "strict")]

    def test_a_kind_that_is_named_by_a_number_may_be_an_index_as_well(self) -> None:
        """Into an array that the plugin makes an object of, whose model knows every key."""

        class First(BaseModel, extra="allow"):
            __pydantic_extra__: dict[str, int]
            type: Literal[0]
            size: int

        made = BeforeValidator(lambda held: {"type": 0, "size": held[1]})
        pin = Annotated[First | Pwm, Field(discriminator="type"), made]
        model, document = create_model("Held", pin=(pin, ...)), {"pin": [1, "x"]}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", 0)]

    @pytest.mark.parametrize("name", ["p3", "adc"], ids=["any", "that-of-the-kind"])
    def test_nothing_of_the_document_is_under_an_index_into_an_object(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        """Each of thousands of pins by name, which the plugin reads as an array, would look at the
        names of them all. What is under an index into them is nothing of the document's."""
        asked = []
        members = refusals_module._members

        def counted(value: Any) -> Any:
            asked.append(value)
            return members(value)

        monkeypatch.setattr(refusals_module, "_members", counted)
        read = BeforeValidator(lambda pins: [*pins.values()])
        model = create_model("Held", pins=(Annotated[list[Pin], read], ...))
        names = [name, "p1", "p2"]
        document = {"pins": {each: {"type": "adc", "size": f"x{each}"} for each in names}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pins", each) for each in names]
        assert document["pins"] not in asked

    def test_a_kind_says_nothing_of_the_keys_of_an_object_in_it(self) -> None:
        """The number is made of a text there, and python has the same one for a key under the name
        of the kind."""
        held = create_model("Range", high=(int, Field(le=15)))
        bound = create_model(
            "Bound", type=(Literal["bound"], ...), bound=(Any, ...), range=(held, ...)
        )
        read = BeforeValidator(
            lambda pin: {**pin, "range": {"high": int(pin["range"]["high"].split()[0])}}
        )
        pin = Annotated[bound | Pwm, Field(discriminator="type"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"type": "bound", "bound": {"gain": 20}, "range": {"high": "20 us"}}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "range", "high")]

    def test_a_truth_is_no_number(self) -> None:
        """The plugin reads a word as one, and the pin has a number by that name as well."""
        read = BeforeValidator(lambda pin: {"type": "low", "size": pin["low"]["size"] == "yes"})
        pin = Annotated[Low | Pwm, Field(discriminator="type"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"low": {"size": "yes"}, "size": 3}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "low", "size")]

    def test_what_lacks_a_key_of_a_kind_of_a_kind_is_the_object_that_was_copied(self) -> None:
        """And none that it has under the name of the first, of which its model says nothing."""
        pin = Annotated[
            Annotated[AnyAdc, Tag("adc")] | Annotated[Pwm, Tag("pwm")],
            Discriminator(lambda pin: pin["type"]),
            BeforeValidator(deepcopy),
        ]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"type": "adc", "mode": "slow", "adc": {"gain": 1}}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "size")]

    def test_an_object_may_state_its_kind_at_any_key(self) -> None:
        """And its model reads a key named like the kind then: a ``size`` that is worked out is the
        object's own, and not the one in there."""
        bound = create_model("Bound", sort=(Literal["bound"], ...), bound=(Any, ...), size=(int, 0))
        bare = create_model("Bare", sort=(Literal["bare"], ...))
        read = BeforeValidator(lambda pin: {**pin, "size": pin["size"] / 8})
        pin = Annotated[bound | bare, Field(discriminator="sort"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"sort": "bound", "bound": {"size": 3}, "size": 12}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "size")]

    @pytest.mark.parametrize("size", [{"size": 99}, {}], ids=["too-large", "missing"])
    @pytest.mark.parametrize("wrong", range(4))
    def test_an_object_may_hold_one_of_its_own_kind_under_that_name(
        self, wrong: int, size: dict[str, int]
    ) -> None:
        """Of four cases in one another one has a ``size`` that is wrong, or none, and a copy is
        made of each: every step to one is ``case``, as the key and as the kind."""
        held: dict[str, Any] = {"size": 9}
        for at in reversed(range(4)):
            held = {**(size if at == wrong else {"size": 9}), "case": held}
        model, document = create_model("Held", case=(InACase, ...)), {"case": held}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("case",) * (wrong + 1) + ("size",)]

    def test_a_key_that_the_document_lacks_is_no_sign_against_where_it_should_be(self) -> None:
        """The size that is refused was made of the bytes of a lid. The tray round it has a size."""
        document = {"pin": {"tray": {"size": 3, "tray": [{"lid": {"bytes": 9}}]}}}
        model = create_model("Held", pin=(InATray, ...))
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "tray", "tray", 0, "lid", "size")]

    def test_a_way_is_read_where_the_document_lacks_the_fewest_keys_of_it(self) -> None:
        """The plugin takes any case, of which the pin has one key in the right one."""

        def lowered(value: Any) -> Any:
            if not isinstance(value, dict):
                return value
            return {key.lower(): lowered(held) for key, held in value.items()}

        bounds = create_model("Bounds", low=(int, ...))
        gain = create_model("Gain", bounds=(bounds, ...))
        bound = create_model(
            "Bound", type=(Literal["bound"], ...), bound=(str, ...), gain=(gain, ...)
        )
        read = BeforeValidator(lambda pin: {"type": "bound", **lowered(pin)})
        pin = Annotated[bound | Pwm, Field(discriminator="type"), read]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"bound": "fast", "gain": {"Bounds": {"Low": "X"}}}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "gain", "bounds", "low")]

    def test_every_key_that_the_document_lacks_counts(self) -> None:
        """Where the value may be a number as well, pydantic names the type that it tried on the
        way, and no way to what is wrong with the pin is there as a whole."""
        made = BeforeValidator(lambda pin: {**pin["low"], "type": "low", "size": 8 * pin["size"]})
        pin = Annotated[Low | Pwm, Field(discriminator="type"), made]
        model = create_model("Held", pin=(pin | int, ...))
        document = {"pin": {"type": "low", "low": {"other": 1}, "size": 3}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "size")]

    def test_what_lacks_a_key_is_the_very_object_that_was_refused(self) -> None:
        """The model lets a key named like the kind pass, with an object in it that lacks the same
        key."""
        held = create_model("Range", low=(int, ...))
        bound = create_model("Bound", type=(Literal["bound"], ...), range=(held, ...))
        pin = Annotated[bound | Pwm, Field(discriminator="type")]
        model = create_model("Held", pin=(pin, ...))
        document = {"pin": {"type": "bound", "range": {}, "bound": {"range": {}}}}
        with pytest.raises(ValidationError) as refused:
            model.model_validate(document)
        told = refusals(refused.value, document, model=model)
        assert [place for place, _ in told] == [("pin", "range", "low")]

    def test_two_places_that_take_one_type_have_kinds_of_their_own(self) -> None:
        ways = [("one", "pin", "adc", "size"), ("other", "pin", "lead", "size")]
        assert with_kinds(ways, Ends) == [
            ("one", "pin", Kind("adc"), "size"),
            ("other", "pin", Kind("lead"), "size"),
        ]

    def test_what_an_array_holds_is_looked_up_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """And not once more at each of its indexes, of which a file may have thousands."""
        asked = []
        held = kinds_module._held

        def counted(node: Any, step: int | str) -> list[tuple[Any, Any]]:
            asked.append(step)
            return held(node, step)

        monkeypatch.setattr(kinds_module, "_held", counted)
        ways = with_kinds(
            [("all", index, "pin", "adc", "size") for index in range(100)],
            create_model("Sockets", all=(list[Wires], ...)),
        )
        assert ways == [("all", index, "pin", Kind("adc"), "size") for index in range(100)]
        assert [asked.count(step) for step in ("pin", "adc", "size")] == [1, 1, 1]


class Counted(tuple[int | str, ...]):
    """A place that counts each time somebody asks how long it is - what the quadratic filter did
    for every pair of places, and a linear one does a handful of times for each place - and each
    time a piece of it is cut."""

    asked = 0
    cut = 0

    def __len__(self) -> int:
        Counted.asked += 1
        return super().__len__()

    def __getitem__(self, item: Any) -> Any:
        Counted.cut += 1
        return super().__getitem__(item)


class TestWhatIsOnlyAConsequenceIsDroppedInOnePassOverThePlaces:
    """``_meaningful`` was asked, of every place that holds something, whether any other place
    sits under it, by walking all the places: the square of them, in a file where each
    definition breaks a rule of the model's own, since the refusal of a whole object holds
    something. Each place's proper prefixes are collected once, and each place asks that set."""

    @staticmethod
    def whole_definitions(count: int, place: Any = tuple, below: tuple[str, ...] = ()) -> list[Any]:
        """One refusal of a whole definition at each index, as an ``after`` validator makes it,
        ``below`` as many keys down as it is given."""
        return [
            (
                place((*below, "component", "interface", index, "definition")),
                {
                    "type": "value_error",
                    "loc": ("interface", index),
                    "msg": "Value error, a datatype wants a conversion",
                    "input": {"name": f"X{index}"},
                },
            )
            for index in range(count)
        ]

    def test_the_places_are_not_walked_for_each_other(self) -> None:
        count = 400
        Counted.asked = 0
        kept = _meaningful(self.whole_definitions(count, Counted))
        assert len(kept) == count
        # Four hundred places walked for each of four hundred is 160,000 questions of length.
        assert Counted.asked < 20 * count

    def test_a_prefix_met_before_is_every_shorter_one_met_before_too(self) -> None:
        """Places that share thirty keys cut one prefix each and find the rest there, rather than
        cutting the thirty again for every place."""
        count = 200
        Counted.cut = 0
        kept = _meaningful(self.whole_definitions(count, Counted, below=("k",) * 30))
        assert len(kept) == count
        assert Counted.cut < 5 * count

    def test_the_answers_are_those_of_the_walk_it_replaces(self) -> None:
        def inputs(kind: str) -> Any:
            return {"list": [1], "dict": {"a": 1}, "scalar": 1}[kind]

        shapes = [
            ((), "list"),
            (("a",), "dict"),
            (("a", 0), "scalar"),
            (("a", 0, "b"), "list"),
            (("a", 1), "list"),
            (("b",), "list"),
            (("b", 0), "dict"),
            (("c",), "dict"),
            (("c", "k"), "scalar"),
            (("d",), "list"),
            (("e", 2), "dict"),
        ]
        items: list[Any] = [
            (place, {"type": "value_error", "loc": place, "msg": "x", "input": inputs(kind)})
            for place, kind in shapes
        ]
        items.append((("d",), {"type": "too_short", "loc": ("d",), "msg": "x", "input": []}))
        items.append((("e",), {"type": "missing", "loc": ("e",), "msg": "x", "input": {"y": 1}}))
        items.append((("f",), {"type": "missing", "loc": ("f",), "msg": "x", "input": {}}))
        places = {place for place, _ in items}

        def below(place: tuple[Any, ...]) -> bool:
            return any(len(o) > len(place) and o[: len(place)] == place for o in places)

        expected = [
            (place, item)
            for place, item in items
            if item["type"] == "missing"
            or not (
                (item["type"] == "too_short" or isinstance(item["input"], list | dict))
                and below(place)
            )
        ]
        assert _meaningful(items) == expected
        assert 0 < len(expected) < len(items)


class TestANestingPydanticGivesUpOnIsSaidSoByEveryPydantic:
    """pydantic-core 2.46 refuses a value nested past its guard against recursion as
    ``recursion_loop``, a cyclic reference; the 2.50 CI installs says ``Recursion error - maximum
    validation depth exceeded``, under a type of another name, which CI's log does not print - a
    type the table does not know stands in for it. Both are said in DDD's sentence."""

    @pytest.mark.parametrize(
        "kind",
        [
            "recursion_loop",
            PydanticCustomError(
                "a_type_the_table_does_not_know",
                "Recursion error - maximum validation depth exceeded",
            ),
        ],
        ids=["pydantic-core-2.46", "pydantic-core-2.50"],
    )
    def test_either_refusal_is_said_in_ddd_s_sentence(self, kind: Any) -> None:
        document = {"x": {"inner": {"inner": {}}}}
        error = ValidationError.from_exception_data(
            "X", [{"type": kind, "loc": ("x", "inner"), "input": document["x"]["inner"]}]
        )
        assert refusals(error, document) == [
            (("x", "inner"), 'this value is nested too deeply to read (got: {"inner": {}})')
        ]

    def test_another_refusal_the_table_does_not_know_keeps_pydantic_s_words(self) -> None:
        error = ValidationError.from_exception_data(
            "X",
            [
                {
                    "type": PydanticCustomError("a_type_the_table_does_not_know", "Input is odd"),
                    "loc": ("x",),
                    "input": 1,
                }
            ],
        )
        assert refusals(error) == [(("x",), "Input is odd (got: 1)")]


def nested(depth: int) -> Any:
    """``depth`` levels of lists around a number: ``nested(2) == [[1]]``."""
    value: Any = 1
    for _ in range(depth):
        value = [value]
    return value


def deepest_validated() -> int:
    """The most levels of lists the running pydantic-core validates an ``init``'s elements to, its
    guard against recursion deciding and not DDD's bound: bisected in at most nine validations."""
    elements: TypeAdapter[Any] = TypeAdapter(tuple[InitElement, ...])
    low, high = 1, 511
    while low < high:
        middle = (low + high + 1) // 2
        try:
            elements.validate_python(nested(middle))
        except ValidationError:
            high = middle - 1
        else:
            low = middle
    return low


class TestTheDepthOfAValue:
    """How deep a value a description states may nest, counted from the value: each array or object
    in it is a level."""

    @pytest.mark.parametrize(
        ("value", "depth"),
        [
            (1, 0),
            ("text", 0),
            ([], 1),
            ([1, 2], 1),
            ([[1]], 2),
            ({"a": [1]}, 2),
            (((1,),), 2),
            ([1, [2, [3]], 4], 3),
            ([OrderedDict(a=[1])], 3),
        ],
    )
    def test_each_array_and_object_is_a_level(self, value: Any, depth: int) -> None:
        assert not nested_deeper_than(value, depth)
        assert depth == 0 or nested_deeper_than(value, depth - 1)

    def test_a_value_deeper_than_python_s_stack_is_asked_about(self) -> None:
        """However far down the question looks: a walk by recursion stops at python's stack."""
        value = nested(100_000)
        assert nested_deeper_than(value, MAX_VALUE_DEPTH)
        assert nested_deeper_than(value, 99_999)
        assert not nested_deeper_than(value, 100_000)

    def test_a_level_of_numbers_is_one_level_however_long(self) -> None:
        assert not nested_deeper_than([list(range(1_000_000)), [1.5] * 1_000], 2)
        assert nested_deeper_than([list(range(1_000_000)), [[1.5]]], 2)

    def test_the_bound_is_at_least_what_an_init_of_the_most_dimensions_needs(self) -> None:
        """One list per dimension, written out in full."""
        assert MAX_VALUE_DEPTH >= MAX_DIMENSIONS
        assert not nested_deeper_than(nested(MAX_DIMENSIONS), MAX_VALUE_DEPTH)

    def test_the_bound_is_the_deepest_value_an_edit_of_ddd_gui_writes(self) -> None:
        assert MAX_VALUE_DEPTH == GUI_MAX_DEPTH

    def test_the_running_validator_reads_an_init_as_deep_as_the_bound(self) -> None:
        """The premise of the bound, measured on the system the suite runs on: pydantic-core gives
        up on a value that holds itself as deep as its guard against recursion lets it - 98 lists
        on CI's windows legs, 254 on the others - and an ``init`` the bound lets through has to be
        read whole, so that the guard never answers in DDD's place."""
        assert deepest_validated() >= MAX_VALUE_DEPTH
        TypeAdapter(InitValue).validate_python(nested(MAX_VALUE_DEPTH))
