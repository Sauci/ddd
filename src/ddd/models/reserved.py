"""Names a c compiler claims for itself, and which DDD therefore cannot allocate.

They belong in :mod:`ddd.models`, because generating c is not optional - it is the reason DDD
exists (SPEC 1.3) - so "this name is usable" is a property of the *input contract*, checked
before any backend runs, rather than something the c backend discovers while rendering. They
are in a module of their own, as the words of the a2l are in :mod:`ddd.models.a2l_keywords`, so
that the layering test can look for such spellings in the rest of the package. The rest does read
c where a description states a piece of it: :mod:`ddd.models.component` reads a ``condition`` as
a preprocessor reads an ``#if``.

What c keeps from a name depends on where the generated c writes it, as C11 7.1.3 reserves by
scope:

* everywhere: the keywords of C11 and C23, plus what ``<stdbool.h>`` defines; everything
  ``<stdint.h>`` declares, because a project's types header may include it - the example
  templates' one does - and a variable named ``uint16_t`` would then produce the definition
  ``uint16_t uint16_t;``, with the handful of ``<stddef.h>`` names it pulls in on the common
  toolchains, which are refused for the same reason and were reaching the compiler as
  ``size_t size_t;``; and a name beginning with two underscores, or with one and a capital,
  which C11 reserves for any use;
* at file scope, which a project's objects, structures, enums, enumerators and constants share
  in the generated c: also a name beginning with an underscore, and a name the C library
  declares with external linkage (:data:`C11_LIBRARY_NAMES`).

Beside c's, DDD keeps one family of its own wherever a name is written, a double underscore
anywhere in it (:func:`is_reserved_identifier`). And, apart from the identifiers, the names of
the headers of the C library (:data:`C11_HEADER_NAMES`), which a component's generated header can
take the place of.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

C_KEYWORDS: Final[frozenset[str]] = frozenset(
    {
        "alignas", "alignof", "auto", "bool", "break", "case", "char", "const",
        "constexpr", "continue", "default", "do", "double", "else", "enum", "extern",
        "false", "float", "for", "goto", "if", "inline", "int", "long", "nullptr",
        "register", "restrict", "return", "short", "signed", "sizeof", "static",
        "static_assert", "struct", "switch", "thread_local", "true", "typedef",
        "typeof", "typeof_unqual", "union", "unsigned", "void", "volatile", "while",
        "_Alignas", "_Alignof", "_Atomic", "_BitInt", "_Bool", "_Complex", "_Decimal32",
        "_Decimal64", "_Decimal128", "_Generic", "_Imaginary", "_Noreturn",
        "_Static_assert", "_Thread_local",
    }
)  # fmt: skip

C11_HEADER_NAMES: Final[frozenset[str]] = frozenset(
    {
        "assert", "complex", "ctype", "errno", "fenv", "float", "inttypes", "iso646", "limits",
        "locale", "math", "setjmp", "signal", "stdalign", "stdarg", "stdatomic", "stdbool",
        "stddef", "stdint", "stdio", "stdlib", "stdnoreturn", "string", "tgmath", "threads",
        "time", "uchar", "wchar", "wctype",
    }
)  # fmt: skip
"""The 29 standard headers of C11 (its clause 7.1.2), each without its ``.h``.

A component's generated header is ``<name>.h``, written into the directory the components'
compiles put on the include path ahead of the system's, so a component of one of these names is
included where the library's header was meant. All lower case, since a case insensitive file
system - Windows's, macOS's by default - takes the generated ``Signal.h`` for ``<signal.h>`` and
compares without regard to case.
"""

STDDEF_NAMES: Final[frozenset[str]] = frozenset(
    {"NULL", "max_align_t", "offsetof", "ptrdiff_t", "size_t", "wchar_t"}
)
"""What ``<stddef.h>`` declares, which ``<stdint.h>`` brings in with it.

The standard does not require the one header to include the other, so the promise above is
read as what a project's types header actually ends up with: MinGW's ``<stdint.h>`` reaches
these through ``<crtdefs.h>``, and glibc's through ``__need_size_t``. A measurement named
``size_t`` passed every check and then stopped the build with ``'size_t' redeclared as a
different kind of symbol``, which is the compiler saying what belongs here instead.
``errno`` is ``<errno.h>``'s, and refused wherever a name is written, not at file scope alone with
the C library's names (:data:`C11_LIBRARY_NAMES`): it is a macro in both C libraries CI builds
with, glibc's ``(*__errno_location ())`` and MinGW's ``(*_errno())``, and on MinGW the generated
header's own includes define it, so that a member named ``errno`` stops that header compiling.
Every other macro of the C library that takes no arguments stays a project's own risk as a
member's name - ``EOF``, or ``math_errhandling`` where the library makes it a macro, as glibc
does: a source that includes the macro's header ahead of the generated one breaks, the macro
expanding where the member is declared.
"""

# Read-only, as the frozensets beside it are: _LIBRARY below is made of it once, and a table that
# could still be written to would part from it.
C11_LIBRARY_NAMES: Final[Mapping[str, frozenset[str]]] = MappingProxyType(
    {
        header: frozenset(names.split())
        for header, names in {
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
        }.items()
    }
)
"""The names C11's library declares with external linkage (its clause 7, as Annex B lists them),
header by header, each header without its ``.h`` as in :data:`C11_HEADER_NAMES`.

Every function, with ``errno`` and the names the standard lets an implementation declare either
as a macro or with external linkage - ``setjmp``, ``va_copy``, ``va_end``, ``math_errhandling``
and the generic functions of ``<stdatomic.h>`` - since a program defining one as an identifier
with external linkage is undefined. Neither Annex K's functions, which are reserved only for a
program using one of them, nor the future library directions, whose prefixes would take
``total`` and ``strength``.

Refused at file scope, where C11 reserves them and where the generated c declares every object: a
source including the library's header beside a generated one meets the name declared twice, as
``'time' redeclared as different kind of symbol``.
"""

_LIBRARY: Final = frozenset[str]().union(*C11_LIBRARY_NAMES.values())

# The exact width, least width and fast width sets follow the same three shapes, so they are
# matched by pattern instead of listed one by one. ``_WIDTH`` is C23's; it is reserved here
# although this toolchain does not define it, because the promise is what <stdint.h>
# declares rather than what one compiler got round to.
_STANDARD_TYPE_PATTERN: Final = re.compile(
    r"^u?int(?:_least|_fast)?(?:8|16|32|64)_t$|^u?int(?:max|ptr)_t$"
)
_STANDARD_MACRO_PATTERN: Final = re.compile(
    r"^U?INT(?:_LEAST|_FAST)?(?:8|16|32|64)_(?:MIN|MAX|C|WIDTH)$"
    r"|^U?INT(?:MAX|PTR)_(?:MIN|MAX|C|WIDTH)$"
    r"|^(?:PTRDIFF|SIG_ATOMIC|WCHAR|WINT)_(?:MIN|MAX|WIDTH)$"
    r"|^SIZE_(?:MAX|WIDTH)$"
)


def names_a_c_library_header(component: str) -> bool:
    """Whether the header ``<component>.h`` of a component is a header of the C library, without
    regard to case (:data:`C11_HEADER_NAMES`): the one judge of the analysis's ``name-collision``
    and of the plan that creates a component."""
    return component.lower() in C11_HEADER_NAMES


def external_header_key(spelling: str) -> str:
    """What an external type's header ``spelling`` is compared by, without regard to case: the
    spelling without the angle brackets of its angle form, and without a leading ``./``, as often
    as it is written, which an include reads as the same file. Any other path keeps its slash, and
    so equals no component's ``<name>.h``: a bare name is one with no directory. The one reading
    of the analysis's ``name-collision`` and of the plan that creates a component."""
    bare = spelling.removeprefix("<").removesuffix(">")
    while bare.startswith("./"):
        bare = bare.removeprefix("./")
    return bare.lower()


def reserved_by_c(name: str, *, file_scope: bool = True) -> bool:
    """Whether c keeps ``name`` from a program where the generated c writes it (C11 7.1.3).

    Everywhere: a keyword (:data:`C_KEYWORDS`), a name ``<stdint.h>`` declares or brings in,
    ``errno`` (:data:`STDDEF_NAMES` says why), and a name beginning with two underscores, or with
    one and a capital. At file scope, unless
    ``file_scope`` is false, also a name beginning with an underscore, and a name of the C library
    (:data:`C11_LIBRARY_NAMES`). A structure member, a scalar type, a component and a project are
    at no file scope of the generated c: a member is declared inside its structure, a scalar
    type's name reaches no generated c, and a component's or a project's name names files and
    the a2l.
    """
    if name in C_KEYWORDS or name in STDDEF_NAMES or name == "errno":
        return True
    if _STANDARD_TYPE_PATTERN.match(name) or _STANDARD_MACRO_PATTERN.match(name):
        return True
    if name.startswith("__") or (len(name) >= 2 and name[0] == "_" and name[1].isupper()):
        return True
    return file_scope and (name.startswith("_") or name in _LIBRARY)


def is_reserved_identifier(name: str, *, file_scope: bool = True) -> bool:
    """Whether a project may not give ``name`` where the generated c writes it: c keeps it there
    (:func:`reserved_by_c`), or it holds a double underscore anywhere.

    The double underscore is DDD's own rule, not c's, which reserves only a name beginning with
    one. The names DDD generates beside a project's rely on it: the example templates' scale
    macros, ``<name>__FACTOR`` and ``<name>__OFFSET``, which no name of a project can then be,
    and a component header's include guard, which joins a run of underscores into one, so that
    ``Valve__Hub`` would share the guard of ``Valve_Hub``. An external type's name is held to
    :data:`C_KEYWORDS` alone, by the analysis: its header declares it.
    """
    return reserved_by_c(name, file_scope=file_scope) or "__" in name
