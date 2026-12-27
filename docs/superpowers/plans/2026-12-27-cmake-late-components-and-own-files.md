# Two Faults of the CMake Module: Flags Lost, and a File Overwritten

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a component registered after `ddd_generate()` gives the image its compile flags and is given the headers, and a configure never writes its project description over a file that somebody wrote.

**Architecture:** the compile usage of a registered target travels the link graph as its description does, through a transitive property of its own, so that whatever is generated from a description is compiled under the flags of the target that brought it. Only where something was registered after the call does `<stem>_ddd_headers` ask for it: every other project stays as it is, to the byte of its build files. And before it writes the collected description, the module reads what stands in its place, and stops where that is not a collected description.

**Tech Stack:** CMake 3.30 and later for the collected mode, 3.20 for the module, pytest driving `cmake` under Ninja and make, Python 3.12+ (the venv is 3.14), ruff, mypy, Sphinx for the pages.

**Spec:** [`SPEC.md`](../../../SPEC.md) section 7.1.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 7.1 says that the interface library carries the compile usage of every registered target, and that it is linked into every registered component. The module carries, and hands out, what was registered when `ddd_generate()` was called:

```cmake
add_library(common INTERFACE)                          # declares Buffer_t, out of buffer.h
ddd_add_component(common JSON types.ddd.json)
add_executable(firmware.elf main.c)
ddd_generate(firmware.elf TEMPLATE_DIRECTORY templates)
add_library(motor STATIC motor.c)
target_link_libraries(motor PUBLIC common)
target_compile_definitions(motor PUBLIC LONG_BUFFER)   # buffer.h: 64 bytes with it, 4 without
ddd_add_component(motor JSON Motor.ddd.json)           # its Box is a Buffer_t
target_link_libraries(firmware.elf PRIVATE motor)
```

`Box` is in the image, described by `motor`. The definition file is compiled without `LONG_BUFFER`, so the image reserves 4 bytes for it, and `motor.c`, compiled with the flag, writes 64. Configure, build and link end without a word.

The other fault is in the collected mode, where the output directory holds a project description that somebody wrote:

```text
$ cat firmware.ddd.json        # written by hand, with point_counts, given with PROJECT until now
$ cmake -B build               # the call without PROJECT, OUTPUT_DIRECTORY being this directory
-- Generating done
$ cat firmware.ddd.json        # the description the module collected
```

| Case | Today | After |
| --- | --- | --- |
| a component registered after the call, in that directory or one it adds, that the image links | its flags reach no generated file, unsaid; it finds its header only where something it links carries the library | the flags are carried, and it is handed the headers |
| a vocabulary registered after the call that the image reaches only through a private link | the same, unsaid | the flags are carried, whenever it is registered |
| a target registered after the call that the image does not link, as a mock of the unit tests written below the product | neither | the same |
| a file in the place of the collected description that is none | written over, unsaid | a configure error naming the file, which stays as it is |

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/cmake-late-components-and-own-files`, cut from `3ba9be14`, the merge of [#116](https://github.com/Sauci/ddd/pull/116).
- **Python** is the venv of the main checkout, `$PY/python` below; `cmake` 4.4.3 and `ninja` are in it.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A project that is right today stays as it is.** One that registers everything before the call gets the build files it got before, byte for byte, and no configure that ends today stops, but at a file it would have written over.
- **A refusal is asserted by its whole message**, and the file by its bytes. Each way out that a message names is tried.
- **CMake 3.30 is the floor of the collected mode** and 3.20 that of the module: no command, property or generator expression of a later release.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a project is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **The unit tests below the product**, in one `CMakeLists.txt`: a mock registered under the component's own name, with flags of its own, and a second image (Task 2). Neither image changes.
2. **A component whose own `CMakeLists.txt` uses `target_link_libraries(motor common)`**, without a keyword, or a policy level below 3.13 (Task 2). It configures today when it is registered after the call, and still does.
3. **A supplier's archive**, an `IMPORTED` library registered with its description after the call (Task 2). The same.
4. **A vocabulary registered in a directory processed after the image's** (Task 2). Its flags are carried.
5. **A collected description that is under version control**, or that another build tree, another image or an older DDD wrote (Task 1). It is written over, as before.
6. **A description given with `PROJECT` until now, and the keyword dropped** (Task 1). It is kept, though it began as a copy of a collected one.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `cmake/Ddd.cmake` | what stands in the place of the collected description; what a target registered after the call gives and is given | 1, 2 |
| `tests/test_cmake.py` | the tests, each a project configured, and built where the build tells | 1, 2 |
| `SPEC.md`, `docs/build_integration.rst`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, and its pins | 1, 2 |

## Interfaces Between Tasks

```cmake
# Task 1
_ddd_refuse_a_file_in_the_way(<project_file> <image>)
    # in the collected mode of ddd_generate(), before the description is written

# Task 2, on each registered target, beside DDD_JSON:
#   DDD_INCLUDE_DIRECTORIES, DDD_COMPILE_DEFINITIONS, DDD_COMPILE_OPTIONS, and their INTERFACE_ forms
# and on the image:
#   DDD_REGISTERED_BY_THE_CALL   the targets registered when ddd_generate() was called
#   DDD_PROPAGATED_HEADERS       <stem>_ddd_headers, unset with NO_PROPAGATE_HEADERS
_ddd_registered_since_the_call(<variable> <image>)
_ddd_hand_out_headers(<image> <linked>)
    # once the directory calling ddd_generate() is done, from _ddd_add_generation
_ddd_carry_late_usage(<image> <headers>)
    # once the top directory is done, in the collected mode
```

The two refusals:

```text
ddd_generate: the project description collected for "firmware.elf" goes into "/work/firmware.ddd.json", and the file
there does not read as one that this module collected: writing the description would lose it. Name the file with PROJECT
if the image is generated from it, give the image an OUTPUT_DIRECTORY of its own, or delete the file if nobody needs it.

ddd_generate: the project description collected for "firmware.elf" goes into "/work/firmware.ddd.json", and
"/work/ddd-build.json" says that a build with this OUTPUT_DIRECTORY was given that file with PROJECT: writing the
description could lose what somebody changed in it. Name the file with PROJECT here too, give the image an
OUTPUT_DIRECTORY of its own, or, if no build with this one is given the file any more, delete "/work/ddd-build.json".
```

---

### Task 1: The collected description replaces only a collected description

- [ ] **Step 1: The failing tests.** A project whose `OUTPUT_DIRECTORY` holds, at `<NAME>.ddd.json`, in turn: a project written by hand, a registered component's own description, a vocabulary, no json, a collected description that a merge left in conflict, one completed by hand with a key the module does not write, a file that cannot be read, one in a directory that cannot be listed, a link to a directory and one to nothing, and a collected description that the record beside it says was given to the build, through a link too, and where a link has since taken the place of the directory. Each stops the configure with the whole message, and the bytes are what they were. Each way out of either message, taken alone, configures: the project named with `PROJECT`, another `OUTPUT_DIRECTORY`, the file deleted, the record deleted.
- [ ] **Step 2: The controls.** Written over as before: the module's own file at the next configure, after its record was deleted, under another image's name, with the includes of another build tree, without the `plugins` key, which releases up to 0.8.0 did not write, and with the plugin the call named by mistake, a backslash or a quote in it. An empty file, which a full disk leaves, is written over too.
- [ ] **Step 3: `_ddd_refuse_a_file_in_the_way`.** Commit, with the sentence of the specification, that of the build page, the changelog entry and their pins.

### Task 2: What is registered after the call

- [ ] **Step 1: The failing tests of the flags.** A header that stops the compiler where the flag its owner publishes is missing, the owner registered after the call: in that directory, in one it adds, linked under an alias, and privately by a library that is registered nowhere; a vocabulary registered in a directory processed after the image's and linked privately. Each builds.
- [ ] **Step 2: The failing tests of the headers.** A component registered after the call that links nothing DDD knows includes its own header and builds, in the collected mode and with `PROJECT`, by either signature of `target_link_libraries`, and is compiled after the generation under Ninja and make; with `NO_PROPAGATE_HEADERS` it is handed nothing.
- [ ] **Step 3: The controls.** The mock of the unit tests below the product gives the product no flag and is handed none of its headers, in either mode; an interface library shared by both passes nothing on; an `IMPORTED` library registered after the call configures; a project that registers everything first gets the same build files as before.
- [ ] **Step 4: `_ddd_carry_late_usage` and `_ddd_hand_out_headers`**, and the words of the refusal that said to register before the call. Commit, with the specification, the build page, the changelog and their pins.

### Task 3: Verification

- [ ] **Step 1: The layouts** a registered target can come late in, each built with both modules and the size of a variable in the image held to what the component writes, under Ninja and make here, and under the oldest and the newest CMake there is on this PC.
- [ ] **Step 2: Projects drawn at random**, the call at a random place among the registrations, subdirectories, aliases, private and public links, two images: what the image reserves is what each component writes, and a second build has nothing to do.
- [ ] **Step 3: Files drawn at random** in the place of the collected description: none that the module did not write is lost.
- [ ] **Step 4: Time**: 300 components, with nothing registered late and with one.
- [ ] **Step 5: Each new branch ablated**: a test dies.
- [ ] **Step 6: One independent reviewer** over the branch, given the specification and not this plan's conclusions; and again over what its findings changed.
- [ ] **Step 7: The gate**, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **A target registered after the call is reached where the image links it, and nowhere else.** What is registered by then is reached whether the image links it or not, and stays so. Reaching everything whenever it is registered was tried, and changed projects that are right today: a mock of the unit tests, below the product and compiled with `LONG_BUFFER`, had the product reserve 64 bytes where it reserved 4. Cost: two rules to know instead of one, and the pages say both.
2. **The flags travel as a transitive property, evaluated by CMake, and not by the module's own walk of the links.** The walk takes every target that an expression names, whatever the expression comes to, which is right for a header to declare and wrong for a flag: the product would be compiled under the flags of a simulation it does not link. Cost: three more properties on each registered target.
3. **They are asked for only where something was registered after the call.** Asked for always, a project of 300 components took a second longer to configure, for nothing. Cost: the rule has a condition, which a reader of the module has to understand.
4. **The headers are handed to what compiles sources of its own.** An interface library registered after the call would pass them on to whoever links it, the other image's components among them, and change which header those read. Cost: a library that DDD does not know, linking only such an interface library, does not find the headers, as today; it links `<stem>_ddd_headers`.
5. **They are handed through the `LINK_LIBRARIES` property**, where `target_link_libraries()` refuses a target that used it without a keyword, or one of another directory under a policy level below 3.13. Both configure today. Cost: none known. Before the call the command stays, and refuses both as it did.
6. **Whoever registered a component after the call to keep its flags from the others** finds them compiled under those flags now. The page said that the call comes last; a flag that is nobody else's is `PRIVATE`. The changelog says so.
7. **A collected description is told by what it holds**: the `description` that the module writes, the same since 0.5.0, and no key that it does not write. An empty file holds nothing and is written over. A record that says a build was given the file overrules what it holds, and has a message of its own, since two builds may share the directory. Cost: a copy of a collected description, edited in nothing but its `includes` and never given with `PROJECT`, is written over. It says of itself that it is collected. So is one with an addition that CMake's reader of json passes over, a comment, a key given twice or text after the last brace, none of which DDD reads as a project either. A collected description that a merge left in conflict is kept, and was mended by the next configure until now. And a link to a collected description elsewhere is replaced by the file, as before, what it leads to staying as it was.

## Left open

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 3ba9be14 | `master` after [the plan before this one](2026-12-27-files-a-run-reads.md), whose gate is in it: 16053 passed, 100 % |
