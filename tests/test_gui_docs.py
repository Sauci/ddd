"""The security page's table of routes, held against the server's own route table, and the sizes
it states, against the server's own limits."""

import re
from pathlib import Path

from ddd.file_names import CREATED_NAME_MAX, NAME_MAX, STAGING_SUFFIX, STAGING_TOKEN_DIGITS
from ddd.gui.api import ROUTES
from ddd.gui.depth import (
    FILE_DEPTH,
    MAX_DEPTH,
    OBJECT_BLOCK_DEPTH,
    PROJECT_BLOCK_DEPTH,
    SERIALIZED_DEPTH,
)
from ddd.gui.server import EDIT_BODY, IDLE_SECONDS, LINGER_SECONDS, MAX_BODY, OPEN_BODY

PAGE = Path(__file__).parents[1] / "docs" / "gui_security.rst"


def _rows() -> list[tuple[str, ...]]:
    """The list-table's rows under ``.. _gui-security-routes:``, each cell stripped of its
    literal markup. An empty cell's line is ``     - `` with a trailing space; a line an
    editor trimmed to ``     -`` still counts as one, since nothing under ``docs/`` otherwise
    carries trailing whitespace to protect. The header row is checked, not merely dropped: a
    swapped or renamed column would otherwise pass unseen, every data row still lining up."""
    lines = PAGE.read_text(encoding="utf-8").split(".. _gui-security-routes:", 1)[1].splitlines()
    rows: list[list[str]] = []
    for line in lines:
        if line.startswith("   * - "):
            rows.append([line[7:].strip().strip("`")])
        elif rows and (line.startswith("     - ") or line.rstrip() == "     -"):
            rows[-1].append(line[7:].strip().strip("`"))
        elif rows and line and not line.startswith(" "):
            break
    assert rows[0] == ["Method", "Path", "Writes", "Opens a project", "Runs plugins", "Waits"]
    return [tuple(row) for row in rows[1:]]  # the header row checked above, then left out


def _yes(flag: bool) -> str:
    return "yes" if flag else ""


def test_the_page_names_every_route_with_its_policy() -> None:
    expected = [
        (
            route.method,
            route.path,
            _yes(route.policy.writes),
            _yes(route.policy.opens),
            _yes(route.policy.runs_plugins),
            _yes(route.policy.waits),
        )
        for route in ROUTES
    ]
    assert _rows() == expected


def _prose() -> str:
    """The page as one line, every run of whitespace a single space, so a sentence is matched
    whatever width it is wrapped to."""
    return " ".join(PAGE.read_text(encoding="utf-8").split())


def test_the_page_likens_running_a_project_to_make() -> None:
    assert (
        "``ddd gui`` runs the code a project names, as ``make`` runs the recipes a Makefile names"
        in _prose()
    )


def test_the_page_says_opening_a_project_here_is_running_it() -> None:
    assert "Opening a project here is running it." in _prose()


def test_the_page_says_what_holding_the_token_lets_one_do() -> None:
    assert (
        "It is code execution as the reader: whoever holds it acts on the project's descriptions "
        "as the reader does, and ``ddd gui`` runs the plugins they name, as ``ddd check`` does."
        in _prose()
    )


def test_the_page_says_an_edit_cannot_change_which_plugins_the_descriptions_name() -> None:
    assert (
        "The token names no new code: an edit that would change which plugins the project's "
        "descriptions name is refused, ``409``, so the reader makes that change in a text "
        "editor, not through the page." in _prose()
    )


def test_the_page_says_what_the_token_can_run() -> None:
    assert (
        "What it can run is what descriptions already name: the open project's, and those of a "
        "project the start page offers or a baseline under the directory ``ddd gui`` was "
        "started in, which the page may open or compare against." in _prose()
    )


def test_the_page_says_a_description_that_does_not_load_runs_none_of_its_plugins() -> None:
    assert (
        "A description that does not load runs none of the plugins it names, whichever way an "
        "edit leaves it." in _prose()
    )


def test_the_page_leaves_a_process_of_the_reader_s_own_account_undefended() -> None:
    assert (
        "A process already running as this same user is outside what this page defends: it "
        "reads these files and runs this code with no token at all." in _prose()
    )


def test_the_page_says_the_launch_race_winner_runs_the_project_code() -> None:
    assert "holds the token, and so runs the project's code as the reader" in _prose()


def test_the_page_says_the_launch_race_winner_holds_what_any_holder_of_the_token_holds() -> None:
    assert (
        "What the winner holds is what any holder of the token holds, as *Whoever holds the "
        "token*, under *What it trusts*, says: it acts on the project's descriptions as the "
        "reader, and runs no code but what descriptions already name." in _prose()
    )


def test_the_page_says_the_launch_race_winner_may_be_any_local_user_s_program() -> None:
    assert (
        "The winner may be any local user's program, not only one of the reader's own account: "
        "on a shared machine, another user's program that wins holds the reader's power over "
        "the project for the rest of the run, which a program of another user did not hold "
        "before. A process already running as this same user is outside what this page "
        "defends, as *Whoever holds the token* says; the race is where any other local user's "
        "program reaches the same ground." in _prose()
    )


def test_the_page_says_the_opener_s_command_line_is_readable_on_linux_and_macos_alike() -> None:
    assert (
        "launcher's command line, which any local user can read on Linux and on macOS alike, "
        "and presenting that code" in _prose()
    )


def test_the_page_says_either_cause_leaves_the_browser_signed_out_and_the_advice_the_same() -> None:
    assert (
        "Either way, the browser ``ddd gui`` opened says it is signed out, and the advice is the "
        "same: restart ``ddd gui``." in _prose()
    )


def test_the_page_says_what_the_line_on_the_terminal_tells_the_reader_to_do() -> None:
    assert (
        "The line says that nothing more is needed only if the browser ``ddd gui`` opened is "
        "signed in, and that if it says it is signed out, the reader is to stop ``ddd gui``, "
        "start it again and open the address it prints then: this run's address, opened since, "
        "does not take the token back." in _prose()
    )


def test_the_page_says_a_restart_mints_a_new_code_and_a_new_token() -> None:
    assert (
        "A restart mints a new code and a new token, and so takes the token from the winner."
        in _prose()
    )


def test_the_page_says_every_reading_of_a_build_record_s_project_meets_a_request_s_rule() -> None:
    assert (
        "Its build records are read as well, for the projects the start page offers and for how "
        "a project is generated: a record's ``project`` is read only under the rule a request's "
        "path meets, and only as a file named ``*.ddd.json``, and a record naming anything else "
        "is read as no record" in _prose()
    )


def test_the_page_says_localhost_is_ddd_gui_whichever_address_a_browser_tries() -> None:
    assert (
        "When it listens on loopback, as it does by default, ``ddd gui`` listens on ``[::1]`` "
        "too, on the very same port, and answers there as it answers on ``127.0.0.1``: "
        "``localhost`` is ``ddd gui`` itself, whichever of the two a browser tries, signed out "
        "until the address it printed is opened there." in _prose()
    )


def test_the_page_says_no_other_program_can_listen_on_ipv6_loopback_at_the_port() -> None:
    assert (
        "No other program can listen on ``[::1]`` at that port: on Windows, ``ddd gui`` binds "
        "both addresses exclusively (``SO_EXCLUSIVEADDRUSE``)." in _prose()
    )


def test_the_page_says_a_fixed_port_listened_on_at_ipv6_loopback_is_refused_naming_it() -> None:
    assert (
        "A fixed ``--port`` another program already listens on at ``[::1]`` is refused before "
        "``ddd gui`` starts, naming the port; left to the system, ``--port 0`` tries another "
        "port instead." in _prose()
    )


def test_the_page_says_none_of_it_is_tested_on_macos() -> None:
    assert "None of this is tested on macOS." in _prose()


def test_the_page_says_ddd_gui_listens_on_ipv6_loopback_only_beside_ipv4_loopback() -> None:
    assert (
        "There ``ddd gui`` listens on ``--host 0.0.0.0``, published on the host's "
        "``127.0.0.1`` alone, as *Running it in a container* above describes, and not on "
        "``[::1]``, which it listens on only when it listens on loopback." in _prose()
    )


def test_the_page_says_a_navigation_a_redirect_continues_is_one_the_browser_began() -> None:
    assert (
        "the gate lets through by design a navigation marked ``Sec-Fetch-Site: none``, which a "
        "browser sends for a navigation it begins itself - an address typed, or chosen from a "
        "bookmark - and for one a redirect continues from such a beginning, whatever site the "
        "address typed or chosen was; an older browser marks such a navigation with nothing."
        in _prose()
    )


def test_the_page_says_such_a_navigation_lands_signed_in_on_its_last_address() -> None:
    assert "Either way it lands, signed in, on the page its last address names, just as above." in (
        _prose()
    )


def test_the_page_says_a_cookie_rode_the_two_navigations_a_browser_begins_itself() -> None:
    assert (
        "The two a browser begins itself landed so when the token was a cookie as well: a "
        "``SameSite=Strict`` cookie rode them." in _prose()
    )


def test_the_page_says_which_requests_need_the_origin_and_what_an_undo_s_preview_changes() -> None:
    """What holds since an undo's preview takes off the stack an edit its refusal says the disk
    moved past (16:M23): a write or an open needs this server's own origin as json, and the
    preview, a ``GET``, the token alone."""
    assert (
        "and one that writes a file of the open project, or opens a project, needs this server's "
        "own ``Origin`` and a json body besides. ``GET /api/undo``, an undo's preview, writes "
        "nothing and needs the token alone, but takes the edit it previews off the undo stack "
        "where a file of that edit is gone or holds other bytes than it left: an edit no undo "
        "could put back."
    ) in _prose()


def test_the_page_says_to_open_ddd_gui_from_its_own_address_alone() -> None:
    assert (
        "Open ``ddd gui``'s pages from the address it prints, or from the page itself, rather "
        "than from a link someone else wrote, or an address that sends the browser on to it."
        in _prose()
    )


def test_the_page_says_how_much_an_edit_may_post_once_it_has_shown_the_token() -> None:
    """The edit's own limit, as the server holds it (15:I4), what it holds, and read only past
    the gate."""
    assert (
        f"``POST /api/edit`` alone may promise more, up to {EDIT_BODY:,} bytes, since an Apply "
        "posts every change of its plan"
    ) in _prose()
    assert (
        "up to 4,725,352 bytes to rename a unit across a generated project of 100,000 "
        "declarations, measured over each of the generator's four shapes and its densities of "
        "findings, the chain shape's the most"
    ) in _prose()
    assert (
        "but only once it has shown the token and this server's own origin: refused before "
        "that, it is read and drained as any other ``POST`` is."
    ) in _prose()


def _in_words(number: float) -> str:
    """A number the page spells out. One that moves to a number with no word here is given in
    digits, which the page does not hold either."""
    return {2: "two", 8: "eight", 30: "thirty"}.get(number, str(number))


def test_the_page_says_how_long_a_request_is_waited_for_and_how_much_one_may_promise() -> None:
    """The limits of the server itself, an edit's aside."""
    prose = _prose()
    idle = _in_words(IDLE_SECONDS)
    assert f"is closed unanswered when its connection has been idle {idle} seconds.)" in prose
    assert f"follows an answer already given, unlike the {idle} seconds above" in prose
    assert f"and one promising more than {MAX_BODY:,} bytes ``413``" in prose
    assert (
        f"until the client closes, {_in_words(LINGER_SECONDS)} seconds pass, or {MAX_BODY:,} "
        "bytes are read, whichever is first"
    ) in prose
    assert (
        "``POST /open``, which anyone who reaches the port may send without the token, takes at "
        f"most {OPEN_BODY:,} bytes"
    ) in prose


def test_the_page_says_how_deep_json_may_nest() -> None:
    """What is asked of the server, and what it answers: a file, and a plugin's block."""
    prose = _prose()
    assert f"so is json nested more than {MAX_DEPTH} levels deep" in prose
    assert f"An answer carrying json nested more than {SERIALIZED_DEPTH} levels deep" in prose
    assert f"{SERIALIZED_DEPTH} levels are the most its serializer writes on Windows" in prose
    files = re.findall(r"a file nested more than (\d+) levels deep", prose)
    assert set(files) == {str(FILE_DEPTH)}
    assert (
        f"an extension block nested more than {OBJECT_BLOCK_DEPTH} levels deep, or "
        f"{PROJECT_BLOCK_DEPTH} among the project's own settings."
    ) in prose


def test_the_page_says_how_long_the_name_of_a_new_file_may_be() -> None:
    """The longest, and what keeps it under the file system's own: the name of its stage."""
    prose = _prose()
    assert f"where the name is longer than {CREATED_NAME_MAX} bytes" in prose
    assert (
        f"the file is staged under its name, a dot, {_in_words(STAGING_TOKEN_DIGITS)} hexadecimal "
        f"digits of its own and ``{STAGING_SUFFIX}`` first, ext4 takes a name of at most "
        f"{NAME_MAX} bytes and NTFS one of at most {NAME_MAX} UTF-16 units, which a name of "
        f"{NAME_MAX} bytes never exceeds"
    ) in prose


def test_the_page_says_what_the_standard_library_refuses_itself() -> None:
    """Its sizes are no constant of DDD's. ``TestTheStandardLibrarysLimits`` of
    ``tests/test_gui_server.py`` meets them on a server that runs: the two lines in
    ``test_a_request_line_of_more_than_65536_bytes_is_answered_414`` and
    ``test_a_header_line_of_more_than_65536_bytes_is_answered_431``, and the headers in
    ``test_a_request_of_100_headers_is_answered_431`` and
    ``test_a_request_of_99_headers_is_read``."""
    assert (
        "a request line over 65,536 bytes answers ``414``, and a header line over 65,536 bytes, "
        "or a request carrying 100 header lines or more - the blank line that ends them counted "
        "- answers ``431``; ninety-nine is the most ``ddd gui`` ever reads."
    ) in _prose()


def test_the_page_says_the_standard_library_s_refusals_are_drained_before_their_close() -> None:
    """``send_error``'s drain (12:M7, the plan's *Left open* entry), said beside the shapes the
    standard library refuses."""
    assert (
        "Each of the standard library's refusals closes its connection behind the answer as "
        "``ddd gui``'s own do, reading and throwing away what still arrives first, so that the "
        "close is no reset to erase the answer."
    ) in _prose()


def test_the_page_says_a_wait_for_the_state_gives_its_slot_back_once_the_page_has_gone() -> None:
    assert (
        "A wait for the state to change, which the page keeps open, looks every second whether "
        "the page is still there, and gives its slot back once it is not - reloaded, or its tab "
        "closed." in _prose()
    )


def test_the_page_says_a_component_s_table_refuses_a_file_too_deep_as_a_file_is_refused() -> None:
    assert (
        "``GET /api/component`` reads a component's file as ``GET /api/file`` reads it, and "
        "refuses a file nested more than 99 levels deep in the same words." in _prose()
    )
