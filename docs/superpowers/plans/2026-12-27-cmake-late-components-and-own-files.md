# Two Faults of the CMake Module: Flags Lost, and a File Overwritten

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a component registered after `ddd_generate()` gives the image its compile flags and is given the headers, and a configure never writes its project description over a file that somebody wrote.

**Architecture:** what is registered after the call says of itself, down the links, that the image links it and what compile usage it publishes, as its description travels already. It says so at the registration, so that whatever is generated from a description is compiled under the flags of the target that brought it, however late that target comes; and CMake decides who counts. Such a target is handed the headers by a library of its own, which gives them to whatever reads it and the image links, and nothing to anything else, once every link is known and where the generation declares its header. All of it is asked for only where something was registered after the call: every other project keeps the build files it had, but for the comments in which CMake names a line of the module. And before it writes the collected description, the module reads what stands in its place, and stops where that is not a collected description.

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
| a target registered after the call whose name a link only spells: `$<$<BOOL:OFF>:double>`, an archive below a directory `double` | neither | the same, but that it waits for the generation |
| a component registered after the call that the image links and that no generation declares, since the module does not find it in time | neither: its build stops at its own header | the flags are carried, and its build stops at its own header, until a link made in time names it |
| a component that two images link, compiled against the headers of the one that links a flag's owner, registered after the calls | the flag is on neither image's definitions, unsaid | on both, as the component has it |
| two images that reach two static libraries linking each other at either side | the one that CMake evaluates second misses the descriptions behind them, unsaid | each finds them, and the flags |
| a component linked or registered in a call that the project defers to the end of the top directory | the image is built, and under Ninja a change of its header reaches its readers a build late, unsaid | the configure stops, naming it, where that comes after the directory of the call is done |
| a file in the place of the collected description that is none | written over, unsaid | a configure error naming the file, which stays as it is |

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/cmake-late-components-and-own-files`, cut from `3ba9be14`, the merge of [#116](https://github.com/Sauci/ddd/pull/116).
- **Python** is the venv of the main checkout, `$PY/python` below; `cmake` 4.4.3 and `ninja` are in it.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A project that is right today stays as it is.** One that registers everything before the call gets the build files it got before, byte for byte but for the comments in which CMake names a line of the module. No configure that ends today stops, but at a file it would have written over, at the circle of ruling 9, and at the links and the `APPEND` of ruling 11. What a late component is compiled under changes, and rulings 6 and 10 say what that can cost.
- **A refusal is asserted by its whole message**, and the file by its bytes. Each way out that a message names is tried.
- **CMake 3.30 is the floor of the collected mode** and 3.20 that of the module: no command, property or generator expression of a later release.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a project is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **The unit tests below the product**, in one `CMakeLists.txt`: a mock registered under the component's own name, with flags of its own, and a second image (Task 2). Neither image changes.
2. **A component whose own `CMakeLists.txt` uses `target_link_libraries(motor common)`**, without a keyword, and a project that includes the module under a policy level below 3.13 (Task 2). Each configures today when the component is registered after the call, and still does.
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

# Task 2, on each target registered once some image was generated, beside DDD_JSON, for each image generated by then:
#   DDD_LATE_USAGE_<number>, with its INTERFACE_ form
#                                the name to read what it publishes under, <target>_ddd_usage_<n>: an alias of a
#                                library, or, for an imported target, an interface library that links it, imported too
# and, where it compiles sources and an image propagates its headers:
#   INTERFACE_DDD_LINKED_TARGETS its name
#   DDD_AWAITS_HEADERS           true until it is handed them
# on <stem>_ddd_headers, once the links of the image are asked, and on <stem>_ddd_late_headers:
#   INTERFACE_DDD_HEADERS_USAGE  such names once more, of all that came to the headers since the call: another image
#                                that links something compiled against them takes the flags of each
# on the image:
#   DDD_STEM                     what its targets are named after
#   DDD_NUMBER                   its place among the images generated
#   DDD_LINKS_ASKED              true once its links are asked
#   DDD_LINKS_READ               each link list a walk read, for a later one to start from what they name by then
# and for the whole build:
#   DDD_GENERATED_IMAGES         the images whose ddd_generate() was called
#   DDD_REGISTERED_LATE          true once a target was registered after such a call
#   DDD_HEADERS_AWAITED          true from the registration that defers the handing until it is done
_ddd_targets_spelled(<variable> <links>)
    # the targets a link list spells, each by its own name; the walk of the links reads them through it too
_ddd_linked_component_names(<names_variable> <targets_variable> <image> [<target>...])
    # the walk of the links as it was, from the image and from the targets given, if any
_ddd_undeclared_components(<variable> <image> <target>)
    # the components of the target whose headers the generation of the image does not declare: none with PROJECT
_ddd_serve_late_component(<target>)
    # in ddd_add_component(), the first time a target is registered: nothing where no image was generated yet; else the
    # usage, the links of every image asked, and the handing deferred
_ddd_ask_the_links(<image>)
    # once for an image: its links bring what the properties above say, and its headers carry the usage among it, by a
    # text that names the image: CMake takes the same text within itself for a loop, and a target that two images link
    # may pass the headers of one on. From _ddd_serve_late_component, and from the call of an image given a PROJECT that
    # comes after such a registration
_ddd_open_the_links(<target>...)
    # where several images are generated: each target reached says something of every property that several of them ask
    # their links for, be it nothing, so that CMake never settles for one in a circle that nothing is behind it
_ddd_hand_late_headers()
    # once the top directory is done and the calls that the project defers are made: <stem>_ddd_late_headers, linked
    # into each target that awaits the headers, that the links name and whose components the generation declares, and
    # named on the interface of each as $<LINK_ONLY:...>, for another image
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

- [ ] **Step 1: The failing tests of the flags.** A header that stops the compiler where the flag its owner publishes is missing, the owner registered after the call: in that directory, in one it adds, in a call that the project defers there or to the end of the top directory, publishing an option instead, linked under an alias, privately by a library that is registered nowhere, directly on behalf of another library, and linking the headers by hand and passing them on; a vocabulary registered in a directory processed after the image's and linked privately, by a name that the call has served too. Each builds. A component registered two and three deferred calls later has its flags carried all the same. A requirement that asks for its reader is answered for each, that of an imported package too, which one of the readers links itself. A component registered late is compiled under the flag of another late one. Two images link one component, compiled against the headers of one of them, which it links by hand or is handed, as a static library or a shared one, the other image collected or given a `PROJECT`, and called before the owner of a flag is registered or after it: the definitions of both have what came to these headers since their call, the directory and the definition or option, and what asks for its reader is answered for each. So has a third image that shares another component with the second; and it comes after what an image has of its own. Two images that link the same late component configure where it links the headers of either and passes them on. What the headers carried from their call on is on the definitions of no other image. And two images that reach two static libraries linking each other at either side have the description, the directory, the definition and the option behind them, each of them, whichever asks first, whenever the component is registered, and where what is behind them is compiled against the headers of another image, given a `PROJECT` or not.
- [ ] **Step 2: The failing tests of the headers.** A component registered after the call that links nothing DDD knows includes its own header and builds, in the collected mode and with `PROJECT`, by either signature of `target_link_libraries`, is compiled under the flags of the others, and after the generation under Ninja and make; one of a later directory is handed them where the image links it by a target that its own directory alone sees, with `PROJECT`, and in the collected mode where it is registered in time; one that the module does not find in time - a property of a target names it, a target imported elsewhere, a call that a deferred call defers - is handed none, and is handed them once a link names it; with `PROJECT`, one registered and linked after others were handed theirs is handed them too, and those not twice; with `NO_PROPAGATE_HEADERS` it is handed nothing.
- [ ] **Step 3: The controls.** The mock of the unit tests below the product gives the product no flag and is handed none of its headers, in either mode, nor where a link of the image spells its name, behind an expression that comes to nothing, in a path or in a flag, nor where it has the name of an archive that the image links, imported in the image's directory and registered or not; an interface library shared by both passes nothing on; an `IMPORTED` library registered after the call configures; a component that links the headers of an image itself, under an alias or not, is handed no others, nor finds them by way of one that is; a library registered nowhere is compiled as it was; a component exported to another build, alone, with the headers or with the image it links, is exported as it was; a directory that compiles nothing but an archive has no target that a project could take for one of its own; the links are asked once, however many components are late; a project that registers everything first asks for nothing more. The recipe of the page for a component of another directory whose own step writes its description builds, registered before the call and after it, under Ninja and make.
- [ ] **Step 4: `_ddd_serve_late_component`, `_ddd_ask_the_links`, `_ddd_hand_late_headers` and `_ddd_open_the_links`**, and the words of the refusal that said to register before the call. Commit, with the specification, the build page, the changelog and their pins.

### Task 3: Verification

- [ ] **Step 1: The layouts** a registered target can come late in, each built with both modules and the size of a variable in the image held to what the component writes, under Ninja and make here, and under the oldest and the newest CMake there is on this PC.
- [ ] **Step 2: Projects drawn at random**, the call at a random place among the registrations, subdirectories, aliases, private and public links, two images: what the image reserves is what each component writes, and a second build has nothing to do.
- [ ] **Step 3: Files drawn at random** in the place of the collected description: none that the module did not write is lost.
- [ ] **Step 4: Time**: 300 components and 1000, linking nothing and five others each, with nothing registered late, with one, and with all.
- [ ] **Step 5: Each new branch ablated**: a test dies.
- [ ] **Step 6: One independent reviewer** over the branch, given the specification and not this plan's conclusions; and again over what its findings changed.
- [ ] **Step 7: The gate**, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **A target registered after the call is reached where the image links it, and nowhere else.** What is registered by then is reached whether the image links it or not, and stays so. Reaching everything whenever it is registered was tried, and changed projects that are right today: a mock of the unit tests, below the product and compiled with `LONG_BUFFER`, had the product reserve 64 bytes where it reserved 4. Cost: two rules to know instead of one, and the pages say both; and with several images what a component is compiled under may differ from what an image is, which ruling 15 answers as far as it can be.
2. **CMake says whom the image links, and the module's own walk of the links does not.** The walk takes every target whose name it finds in a link list, whatever an expression comes to, which is right for a header to declare and wrong for a flag: the product would be compiled under the flags of a simulation it does not link, and a unit test's double under the product's, for a supplier's archive that lies below a directory of the double's name. Cost: two more properties on each target registered after a call for each image generated by then, and two on one that is handed the headers.
3. **They are asked for only where something was registered after the call, and once.** Asked for always, a project of 300 components, all registered before the call, takes 2.3 s to configure instead of 1.6 s, for nothing; asked for at the registration of each of 300, 12.3 s instead of 2.7 s. Cost: the rule has a condition, which a reader of the module has to understand.
4. **The headers are handed to what compiles sources of its own.** An interface library registered after the call would pass them on to whoever links it, the other image's components among them, and change which header those read. Cost: a library that DDD does not know, linking only such an interface library, does not find the headers, as today; it links `<stem>_ddd_headers`.
5. **They are handed through the `LINK_LIBRARIES` property**, where `target_link_libraries()` refuses a target that used it without a keyword, or, where the module is included under a policy level below 3.13, one of another directory. Both configure today. Cost: none known. Before the call the command stays, and refuses both as it did. An export is a second reason: the command names the headers on the interface of a static library, and CMake refuses to export that library without them.
6. **Whoever registered a component after the call to keep its flags from the others** finds them compiled under those flags now. The page said that the call comes last; a flag that is nobody else's is `PRIVATE`. The changelog says so.
7. **A collected description is told by what it holds**: the `description` that the module writes, the same since 0.5.0, and no key that it does not write. An empty file holds nothing and is written over. A record that says a build was given the file overrules what it holds, and has a message of its own, since two builds may share the directory. Cost: a copy of a collected description, edited in nothing but its `includes` and never given with `PROJECT`, is written over. It says of itself that it is collected. So is one with an addition that CMake's reader of json passes over, a comment, a key given twice or text after the last brace, none of which DDD reads as a project either. A collected description that a merge left in conflict is kept, and was mended by the next configure until now. And a link to a collected description elsewhere is replaced by the file, as before, what it leads to staying as it was.
8. **The headers are handed by a library that gives them only where the image links its reader, and only to a component whose header the generation declares.** CMake follows a property of the project's along the links for whatever reads them, and not while it evaluates the links themselves, so no link can depend on it; what a library gives can. The walk still says which targets that library is linked into, since a link is made when the project is configured. So a component that the image links by no name the walk finds in time is handed nothing, as today, and its build stops at its own header: one named by a property of a target, one that a deferred call defers, one of a later directory behind a target that the image's directory alone sees. Handed its header all the same, it would build, and read a change of it a build late, unsaid: nobody declared it. A link that names it in time was tried for each, in both modes and under both generators; the headers linked by hand were tried too, and leave the same change unread under Ninja, so the pages do not advise it there. Cost: a late target whose name a link only spells waits for the generation, though it is given nothing.
9. **A component that the generation itself waits for closes a circle, and CMake says so.** Linked into a tool that writes a file of `DEPENDS`, a component registered after the call configured until now, and is refused as one registered before the call always was, the targets of the circle named. The module cannot see it coming: CMake tells nobody what a custom command depends on. The page and the changelog give the way out, `NO_PROPAGATE_HEADERS` and the headers linked by hand, which was tried. A component of another directory whose own step writes its description closes one too, under Ninja, where the generation waits for the file and the step, a part of the component, for the generation: the build stops there, and not the configure, as it did for one registered before the call. A target of its own for that step, named in `DEPENDS`, opens the circle in either order. Under make that target is needed in any case, make having no rule for a file of another directory's step, with `master` neither. Cost: such a project changes a line, or adds two.
10. **A late component is compiled under the flags of the others**, as the specification asks of every component. One that included no generated header compiled without them until now, and may not compile under them, or find another header of the same name. The changelog names it, with the way out of ruling 9, tried too.
11. **What the walk finds, it declares, and what it finds late is refused.** It reads two more things now. A library linked on behalf of whoever links another one, through `INTERFACE_LINK_LIBRARIES_DIRECT`, since CMake links it. And whatever a call links that the project defers, the module's own calls being deferred twice: the generation is added, the check made and the headers handed after them. So a component that comes in either way has its header declared, which a build file shows; and where it comes once the directory of the call is done, by a call deferred to the end of the top directory say, the configure stops at it as at any other late link. The other way round, what the directory of the image defers once comes before the generation is added now, so that an `APPEND` to its command there stops the configure; deferred twice it comes after, which was tried, and the changelog says so. A project with such a late link ended its configure until now, and a change of that header reached its readers a build late; of the projects drawn at random that are refused now and were not, each named component had no declared header before. Cost: such a project links it in time; and where the library that names one directly stands behind a private link, its description does not travel (*Left open*), so that the header is declared and never written, and the generation runs at every build under Ninja; so it does where a deferred call makes a link behind an expression that comes to nothing, as for such a link that no call defers.
12. **What a target registered after the call publishes is read under a name of the module's.** CMake takes one name twice where a directory imports a target and another, which does not see it, compiles one: a supplier's archive in the product, and the mock of it in the unit tests. It looks up what the headers name from the directory of the call, which may not know the one, or know the other by that name. So `<target>_ddd_usage_<n>` stands for each, an alias, or, for an imported target, an interface library that links it: its usage cannot be carried as it stands, since a requirement that asks for its reader was answered once, for the image, where a component links the archive itself as well. That library is imported too, so that a project which gives each target of a directory its warnings does not come upon it, and CMake refuse them. And an imported target does not say its name, under which the mock was handed the headers, and the flags of the product with them; it compiles nothing, and is handed nothing. Cost: a target more for each imported one registered after a call, and an alias for each other library.
13. **Whether a target is late is asked of the target, when it is registered.** The first form kept the names registered by the call and compared, once the top directory was done, with those registered by then: a target of a name that the call had served was taken for served, and whatever was registered later still, in a call that a deferred call defers, was served by nobody, unsaid either way. Cost: none known.
14. **An export says nothing of this.** CMake exports of a target whatever travels its links, and what travels here names targets of this build, so what a component says is said to this build alone, `$<BUILD_LOCAL_INTERFACE:...>`, and the image's object library asks for the properties rather than the image, which a project may export. What a project exported before is the same to the word, but where it exports that object library, which lists up to three properties that nothing sets there.
15. **The flags that came to an image's headers since its call go on to every image that links something compiled against them.** A component that two images link is compiled once. What is registered before both calls is carried by the headers of either, so that it does not matter whose the component reads. A flag registered after them is carried by the images that link its owner alone, and the first form of this change had the other image reserve 4 bytes for what the shared component fills with 64, in a project that is right today, neither image having the flag. So the headers say down the links what came to them since their call: what was registered later, and what this same rule brought them, which takes it to an image behind another image. One given a `PROJECT`, whose headers carry no usage otherwise, takes part, since it was right in the same way. So does an image that is itself a component of another and is handed its headers, a library with a dictionary of its own to be tested alone: its sources have the flag from then on, and what is generated for it has to follow. The library that hands a late component the headers says all this, and the interface of the component names that library and not the headers: a project may have linked its late components into the headers by hand, which it had to until now. Followed from there, a shared or an object library among them would wait for itself, and CMake stop; and a unit test linking one would have the product's real component beside its own double of another, and DDD stop. So a flag that a project puts on the headers itself, by a link or by a property, is not said by this rule, and an image that lacks it for that reason disagrees with a component that is handed it. On `master` the component lacked it and the first image had it, so that those two disagreed there, over each type that a description names. Options come behind those which an image has of its own: of two that contradict each other a compiler takes the last, which is the one the component was compiled under. Definitions CMake sorts, whatever their order: a macro to which the image gives another value itself stays contradicted, as gcc says. The include directories do not go on. A form that passed them too was built and given up: a unit test found the product's header in place of its own fake of it, unsaid, where the fake stood in a system directory, came with an imported target or was linked after the call, since a compiler looks there later. The price is a type that changes with a header alone, one image having a directory with another version of it than the other finds: it has two layouts then, unsaid, and there too the owner is registered before the first of the calls, which was tried. What the headers carried from their call on is not said. A form that said it too was built and given up: it compiled a unit test under every flag of the rest of the product, for the one component that it shares with it, the `NDEBUG` of another component among them, and turned more projects wrong that are right today (*Progress log*). Nothing can be carried the other way round, where the image links the owner of a flag and the component reads the headers of an image that does not, one object having one layout; and nothing is reported, since every unit test below a product looks the same, which links a component of the product and a double with flags of its own. The page and the changelog say what to do, which is to register the owner before the first of the calls; and since the headers of an image given a `PROJECT` carry nothing from their call on either, such an image links the owner and names it in `LINK_LIBRARIES`, which reaches the definitions alone, and what is compiled against its headers links the owner too. Followed in 500 projects drawn at random, that leaves no image wrong but where a component is compiled against the headers of none. Cost: where such a project had the flag on neither image, and the component agreed with both, it has to change a line, and nothing tells it but the changelog. A unit test that shares a component with the product is compiled under what the late components of the product publish: an `NDEBUG` silences its asserts, and a C++ test may stop at an option meant for C. Either is a flag to publish otherwise, and the changelog says how. An image is compiled under a flag it has no use for where it links a component that a link of another only names. And a flag that names a header by its bare name reaches an image that may not find the header, whose compiler says so.
16. **Each target on the way says something of every property that several images ask their links for.** CMake asks a target that says nothing whether the property may come through it, settles that once for the whole build, and takes one that it meets again on its way for one with nothing behind it. One image finds everything all the same, since whatever such a target leads to is reached through the one asked before it; a second one that enters a circle of static libraries at another side does not. A target that says something itself is not asked, so each is given an expression that comes to nothing, and that no export shows. `master` loses descriptions that way, whenever they are registered, and what goes on to another image would be lost the same way. What an image asks for under its own number, no other image asks for, and it needs none of this. Cost: a little time at each configure, which a build of one image is spared. The links of an image given a `PROJECT` are opened only once they are asked: opened always, 31 such images of 300 components took 13.7 s to configure instead of 12.4 s, for nothing.
17. **A late component costs more time than an early one.** 300 that link five others each take 2.3 s to configure where as many registered before the call take 1.4 s, and 1000 take 20 s where those take 11 s; they took 0.8 s and 2.2 s while their flags were lost. What travels the links are names, one property for all three kinds of usage, and the expression that reads each kind is made of them once they arrive: a form where the expressions travelled took as long, with three times the properties. Cost: a project of that size that waits too long registers its components before the call, and the changelog has the figures.

## Left open

- **A component registered before the call** is still refused in CMake's own words where it uses `target_link_libraries()` without a keyword, is `IMPORTED` and no interface library, is imported in a directory that the one of the call does not see, or belongs to another directory of a project that includes the module under a policy level below 3.13; and a static library registered before the call can be exported only with `<stem>_ddd_headers`, which is on its interface. Registered after it, each works. The page names them.
- **A target imported in a directory that the one of the call does not see**, registered before the call with `NO_PROPAGATE_HEADERS`, is read by its name there, as before: CMake stops where nothing has that name, and reads another target where one does.
- **A component imported from another build's export** has its description collected, which the export carries, and its flags not, as before; nor is its header declared as an output of the generation.
- **A name in a link list that is no link**, in a path or a flag, still has the header of its component declared and never written, so that the generation runs at every build under Ninja, and still has a component registered in a later directory refused as reached too late, though the image does not link it.
- **A component registered before the call that the image links through no name in a list, or by a call that a deferred call defers and that comes after the module's own,** has its header written and not declared, so that under Ninja a change of it reaches its readers a build late. Registered after the call, it is handed no headers there, and its build stops at its own. So does the build of one of a later directory, in the collected mode, that the image links only through a package imported in its own: the configure could stop at it, by its name in a link list, as at one reached too late, and does not, since such a name may be no link (above), and the project configures today.
- **A component that a library behind a private link names in `INTERFACE_LINK_LIBRARIES_DIRECT`** is on the link line of the image, and CMake lets no property travel from it: its description is not collected, as before.
- **A late component that borrows the directories of another**, `$<TARGET_PROPERTY:other,INCLUDE_DIRECTORIES>`, finds no headers where a link of the image names that other one and comes to nothing: CMake visits each target once in an evaluation, and the question whom the image links is answered for the other. Registered before the call, both have them.
- **A component that two images link, and that is compiled against the headers of the one that does not link the owner of a flag it reads a type under,** or against the headers of neither, does not fit the other image, unsaid (ruling 15). The same goes for one that is handed the headers of an image where the flag's owner was registered between the two calls: these headers carry it from their call on, and those of the image called first do not.
- **What a shared library links privately is seen by nobody**, which is CMake's rule. So an image that links one compiled against the headers of another image does not take what came to them, but where the module handed them.
- **A component registered before the calls that publishes what a late one does**, linking it `PUBLIC`, has had the flag carried from the call on, and it goes on to other images all the same, its owner being late. That is what a component compiled under it needs, and more than ruling 15 promises.
- **A late component does not wait for what a project linked into the headers by hand,** though it is given the flags and the directories of it. One registered before the call waits as well, by the link. So where a step of the build writes a header that comes that way, the first build of a fresh tree may stop, and the component has to link that library itself. The library that hands the headers over could link them, and CMake would refuse the project where a late component is among what was linked by hand (ruling 15).
- **The definitions do not wait for a step that writes a header which a component publishes,** whenever that component was registered, as before: the headers carry flags and directories and no link. `DEPENDS` with the target of the step has them wait, or a link into the headers by hand.
- **A circle of static libraries that every image reaches through a target imported in its own directory** is not opened (ruling 16): the walk, made in the top directory, does not see such a target.
- **On a Linux disk that tells no case apart**, a copy of a collected description given with `PROJECT` under a name in another case, then collected again, is written over: the module compares the name in the record without its case on Windows alone.
- **Two images with one `OUTPUT_DIRECTORY`** write over each other's files, unsaid.
- **A system include directory is carried as a plain one**, that of a component registered before the call, as on `master`, and now that of a late one too, which was not carried. A compiler searches a system directory last, and CMake takes what an imported target publishes for one. So where a vendor's package has a default configuration of its type, and a component of the project another of that name in a directory of its own, the components read the project's and the definitions the vendor's, if it is carried first: 4 bytes reserved for what every component fills with 64, in a project of one image that registers everything before the call. It is a fault of its own, found on the way, and `master` has it for whatever is registered before the call.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 3ba9be14 | `master` after [the plan before this one](2026-12-27-files-a-run-reads.md), whose gate is in it: 16053 passed, 100 % |
| 1 | 124fce9b | 28 tests. 12 of the first 16 failed before the code; six more came from forms of the code that passed without them: a file that cannot be read, one in a directory that cannot be listed, a link to nothing, a description with no record beside it, and a directory that is a link, or has become one. The other six came of the review: a merge left in conflict, a plugin mistyped with a backslash and with a quote, and the three ways out of the second message; an empty file, kept until then, is written over. By hand, 16 odd directory names, a disk that tells no case apart, a full disk, and each way out that either message names |
