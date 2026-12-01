"""Names a c compiler claims for itself, and which DDD therefore cannot allocate.

This is the one place in :mod:`ddd.models` that spells out c. It has to be: generating c is
not optional - it is the reason DDD exists (SPEC 1.3) - so "this name is usable" is a
property of the *input contract*, checked before any backend runs, rather than something the
c backend discovers while rendering. Keeping the spellings in a module of their own means
the rest of the contract stays free of any output format, and the layering test can say so.

Three families of identifiers are covered:

* the keywords of C11 and C23, plus what ``<stdbool.h>`` defines,
* everything ``<stdint.h>`` declares, because a project's types header may include it - the
  example templates' one does - and a variable named ``uint16_t`` would then produce the
  definition ``uint16_t uint16_t;``; with it the handful of ``<stddef.h>`` names it pulls in
  on the common toolchains, which are refused for the same reason and were reaching the
  compiler as ``size_t size_t;``,
* the identifiers C11 7.1.3 reserves for the implementation,

and, apart from the identifiers, the names of the headers of the C library
(:data:`C11_HEADER_NAMES`), which a component's generated header can take the place of.
"""

from __future__ import annotations

import re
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
``errno`` is ``<errno.h>``'s and stays a project's own risk.
"""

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


def is_reserved_identifier(name: str) -> bool:
    """Return ``True`` for names a c compiler or a header DDD includes reserves."""
    if name in C_KEYWORDS or name in STDDEF_NAMES:
        return True
    if _STANDARD_TYPE_PATTERN.match(name) or _STANDARD_MACRO_PATTERN.match(name):
        return True
    # C11 7.1.3: an identifier containing a double underscore, or starting with an
    # underscore followed by an uppercase letter, belongs to the implementation.
    if "__" in name:
        return True
    return len(name) >= 2 and name[0] == "_" and name[1].isupper()
