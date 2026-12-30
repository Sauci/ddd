# A Vendor's Default Header Found Before the Project's Own

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** where a vendor's package brings a default of a header and the project has a header of that name, what is generated finds the project's, as the components that link the package do.

**Architecture:** the headers of an image carry the include directories of the components by reading them, and CMake has only those searched last that come from a target which a reader links. So the headers themselves list the directories of packages after all others that they carry, for every target that reads them, as plain directories, and nothing is told that one is a system directory. Which are a package's is settled while CMake configures, off the properties of every target that the components and the images reach by their links, once the top directory is done; each of these says of its own which they are, in a property that CMake collects along the links as it collects the directories. It is all of them or none: where a target takes such a directory for a plain one, or the module cannot tell, each stays where it was, and the configure says why.

**Tech Stack:** CMake 3.30 and later for the collected mode, 3.20 for the module, pytest driving `cmake` under Ninja and make, Python 3.12+ (the venv is 3.14), ruff, mypy, Sphinx for the pages.

**Spec:** [`SPEC.md`](../../../SPEC.md) section 7.1.

## What this answers

A row that [the plan before this one](2026-12-27-cmake-late-components-and-own-files.md) left open, found in the review of that work on 2026-12-27. Section 7.1 says that a header an external type names is found and read by the generated files the way the target declaring it reads it. In this project it is not:

```cmake
add_library(vendor INTERFACE IMPORTED)                 # as find_package() defines it
target_include_directories(vendor INTERFACE vendor/include vendor/default)   # radio_types.h, and a default radio_config.h
add_library(lamp STATIC lamp.c)
target_link_libraries(lamp PUBLIC vendor)
ddd_add_component(lamp JSON Lamp.ddd.json)
add_library(radio STATIC radio.c)
target_link_libraries(radio PUBLIC vendor)
target_include_directories(radio PUBLIC config)        # the radio_config.h of this project: 64 slots, not 4
ddd_add_component(radio JSON Radio.ddd.json)
add_executable(product main.c)
target_link_libraries(product PRIVATE lamp radio)
ddd_generate(product TEMPLATE_DIRECTORY templates)
```

An imported target's directories are system ones, so `lamp.c` and `radio.c` are compiled with `-I config -isystem vendor/include -isystem vendor/default` and read 64 slots. The definition file links neither, is given the same directories as `-I vendor/include -I vendor/default -I config`, and reads 4. So the image reserves 4 bytes for what `radio.c` fills with 64, and the variable behind it is written over. Configure, build and link end without a word.

| Case | Before | After |
| --- | --- | --- |
| the directories that a component brings of an imported target, of a target whose `SYSTEM` property is set, or stated with `SYSTEM`, in the definition file and in each component that does not link their owner | among the others, in the order of the registrations | after all others, in that order |
| the same in a component that links their owner | system directories, in the order of its links | the same |
| the order of the directories of two packages, and that of any two others | that of the registrations, or of the links of the component itself | the same |
| a directory that one target takes for a plain one and another for a system one | where the registrations put it | every directory where they put it, and the configure names the two |
| one that a target states in a way that cannot be read while CMake configures, or that comes from a package which the module cannot see | the same | the same, and the configure names the target |
| what is generated for a unit test that links components of the product | in the order of the registrations | first what was registered before the call of the product, its packages last, then the rest, packages last again |
| an image whose compiled components read no generated header, and one given a `PROJECT` | in the order of the registrations; its headers carry none | the same |
| a package told that it is none, by `SYSTEM OFF` or `IMPORTED_NO_SYSTEM` | among the others | the same |
| what a compiler warns of in a header of a package, in the definition file | shown | the same |
| a source compiled without these headers, in a vendor's library that is built with the project say | what its own links bring | the same; the definitions agree with the components now, and may no longer agree with it |

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/system-include-directories`, cut from `25e36520`, the merge of [#117](https://github.com/Sauci/ddd/pull/117).
- **Python** is the venv of the main checkout, `$PY/python` below; `cmake` 4.4.3 and `ninja` are in it.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **What a component and the definitions find today, both of them, they find both of them afterwards.** No two directories of packages change places for any source, and no two others do.
- **What the module cannot read keeps every directory where it is, and is said.**
- **No directory is lost** for any source, none is added but where static libraries link each other in a circle (*Left open*), and of the flags the order of the directories alone changes. A project in which no component brings a package gets the build files it got before, byte for byte but for the comments in which CMake names a line of the module.
- **CMake 3.30 is the floor of the collected mode** and 3.20 that of the module: no command, property or generator expression of a later release, and none of 3.21 to 3.30 where a `PROJECT` is given. Nor what a later release alone takes: before 4.1, `string(REGEX REPLACE)` ends the configure where it matches nothing at all, and where the replacement names a part that the match leaves out.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a project is likely to have that the specification does not name. Each is pinned in Task 1.

1. **Two packages with a header of one name each**, one of which a component links and the other not. Each source finds the one it found.
2. **A unit test with a fake of a header that a package of the product brings.** What is generated for the test finds the header that the components of the product were compiled with, and not the fake.
3. **A target that states a directory of the package itself**, by its path or by the name of the package. No directory moves, and the configure names it.
4. **A component of headers alone**, which hands the generated ones on to whatever links it, and links a package, or a library, after them. What is found later still counts.
5. **A package that is told to be none after all was registered**, in a call that a directory defers, or in another directory than the one that imports it.
6. **A component that is exported**, for the build tree and for an installation. The export says of no directory and no target more than it did: beside `DDD_JSON` it names one property more, `DDD_DIRECTORIES`, which CMake is to follow along the links.
7. **A package that a library of another directory imports for itself**, `third_party/CMakeLists.txt` say, which registers nothing, and one of a source directory that is added twice. No directory moves, the configure says so, and nothing stops.
8. **A cache variable of the project that has the name of a variable of the module**, but one that begins with `its_` or `is_`. It changes nothing.
9. **A command of the project that reads the include directories of a target**, for a static analysis say, and puts an option before each. It finds no empty item that was not there before, before which the option would stand alone.
10. **A directory that does not exist yet**, since a step of the build creates it. CMake warns of nothing and stops for nothing for which it did not before.
11. **A package that this build does not have**, linked under an option that is off, or by an expression that drops it. The directories are listed in order, or the configure says which target names it.
12. **A source directory that is added once more below itself**, as a tree is that is built for the target and for the host. The configure ends, and sees what each copy imports that calls the module.
13. **A program that comes to what is generated by another target**: a library of test support that links the definitions, one that has their objects among its sources, an image that is a library itself. It counts as one that links them.
14. **A top directory that enables no C or sets no build type**, and a package that has its directories for a release alone. Nothing unset is read, and the package counts in each build.
15. **What the project lists before the generated headers**, for a unit test say that has a fake of one. It stays there.
16. **What the project lists behind them, or a variable of the directory of the product adds there.** The components of the product find it, and what is generated for a unit test does not. The two agree as they did, or the configure says why no directory moves. So it does where the directory is a package's, or one of an expression.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `cmake/Ddd.cmake` | what settles which directories are a package's, what keeps them where they are, and the order that the headers list them in | 1 |
| `tests/test_cmake.py` | the tests, each a project configured, and built where the build tells | 1 |
| `SPEC.md`, `docs/build_integration.rst`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, and its pins | 2 |
| `.github/workflows/ci.yml`, `tests/test_documentation.py` | how long a test job of CI may take | 3 |

## Interfaces Between Tasks

```cmake
_ddd_await_packages()
    # in ddd_add_component(), and in ddd_generate() in the collected mode: has the packages noted of the directory that
    # is read now and of those above it, when each is done, and the order settled, once, when the top directory is
_ddd_note_packages()
    # when such a directory is done: the imported targets that it alone knows, and those below it
_ddd_settle_the_order()
    # when the top directory is done: asks _ddd_hindrances and _ddd_note_whose_order, says what keeps the order as it is,
    # and else has the headers of each image list the directories
_ddd_walk_the_directories(<variable> <packages>)
    # every directory of the build: which targets link which, the packages that the top directory knows, and those that
    # one directory alone knows and that calls nothing of the module
_ddd_hindrances(<variable> <found>)
    # every target that the components and the images reach by their links, noted; what keeps the order as it is; and
    # whether the components bring a directory of a package at all
_ddd_note_whose_order(<variable>)
    # by the headers of which image the order of each goes, and what else keeps it as it is
_ddd_follow_the_links(<variable> <noting> LINKED|HANDED|SERVED [<target>...])
_ddd_images_behind(<variable> LINKED|HANDED [<target>...])
    # along every link, along those alone that a target hands on to whatever links it, or against them all, to what links it
_ddd_note_target(<target>), _ddd_note_directories(<target> <links>)
_ddd_read_links(<links> <names> <interface> <target>)
    # what a target links, and hands on to whatever links it; and which directories are plain ones by it and which are
    # system ones
_ddd_published_directories(<variable> <target>)
    # those that it publishes, with the two that CMake adds for CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE
_ddd_say_which_are_system_ones(<variable> <system>)
    # adds to the directories those of them that are system ones, between two marks
_ddd_read_expressions(<variable> <text>), _ddd_read_condition(<variable> <condition>)
_ddd_read_names(<variable> <text>), _ddd_read_directories(<variable> <text>)
    # a property as CMake will read it, as far as that can be known, and "?" for the rest; the names and the directories
    # in it
_ddd_list_up_to_the_output(<variable> <headers>), _ddd_stated_directories(<first> <behind> <image>)
    # what the headers of an image list up to the directory of the generated ones; and what the project has them list
    # before that, and behind it
_ddd_put_in_order(<variable> <all> <carried>)
    # the expression by which the headers list the others first and those of packages last

# on each target noted:  INTERFACE_DDD_DIRECTORIES    what it publishes, and once more the system ones between two marks,
#                                                     collected along the links (TRANSITIVE_COMPILE_PROPERTIES of the
#                                                     components: DDD_DIRECTORIES)
#                        DDD_LATE_DIRECTORIES_<n>     the same for a component that is late for the image of that number
# on the headers of each image:   DDD_IMAGE           the image
#                                 DDD_OUTPUT          the directory of the generated headers
#                                 DDD_ORDER           what stands in their list after the generated headers, each
#                                                     directory once and nothing empty; DDD_ORDER_OF, what stood there
# on each image:         DDD_REGISTERED_BEFORE        how many components were registered when it was generated
#                        DDD_ORDER_LIKE               by the headers of which image its order goes
# on a directory:        DDD_PACKAGES_AWAITED         true once its packages are to be noted
#                        DDD_IS_ABOVE                 inherited, by which one is asked whether another is above it
# for the whole build:   DDD_ORDER_AWAITED, DDD_DIRECTORIES_AWAITED    what is to come, and of which directories
#                        DDD_PACKAGES_OUT_OF_SIGHT    the packages that the top directory does not know
#                        DDD_LINKED_BY_<target>, DDD_HANDED_BY_<target>, DDD_SERVED_BY_<target>, DDD_BROUGHT_BY_<target>,
#                        DDD_PLAIN_BY_<target>, DDD_SYSTEM_BY_<target>, DDD_MISSING_BY_<target>, DDD_HINDRANCES_BY_<target>,
#                        DDD_TYPE_OF_<target>, DDD_IMPORTED
```

---

### Task 1: The headers list the directories of packages last

- [ ] **Step 1: The failing tests.** One tree that has a target for each way there is to say what a directory is, configured with everything registered before the call and once more after it: the definition file, and a component that links no package, search them in the order in which CMake has a library search them that links the components. A build in which the vendor's default stops the compiler where it is found. Two packages of which a component links one; a unit test and the product, each kind of component handing the headers on.
- [ ] **Step 2: The controls.** A small project for each way in which a target takes a package's directory for a plain one, and for each that only looks like it; for each text that cannot be read, and for each that can; for the packages of other directories; for the images whose components read the headers of another. Each says which order the definitions search in, and the reasons that the configure gives, or that it gives none.
- [ ] **Step 3: The functions above.** Commit.

### Task 2: What a user reads

- [ ] **Step 1: The pins**, failing: the rule and what keeps the order in section 7.1; the same on the build page, each reason in the words of the configure with what helps against it; and in the changelog who finds another header after the change.
- [ ] **Step 2: The texts.** Every way out that they name is tried in a real build first. Commit.

### Task 3: Verification

- [ ] **Step 1: Projects drawn at random**, with packages, libraries, tests, several images and components in every arrangement above, directories that do not exist and optional packages that the build does not have among them, configured with both modules. For each source and each header name that two directories have: what it finds, and what the definitions find. Where they agreed and no longer do, where two packages changed places, where a directory was added or lost, and where a package still comes before the project's own with nothing said, the project is looked at.
- [ ] **Step 2: Projects drawn at random without a rule**, from the generator of the plan before this one: no flag changed, and nothing at all where no component brings a package.
- [ ] **Step 3: The program** of *What this answers*, built and run, with both modules; the unit tests below the product and their doubles; exports; make; CMake 3.31.7 and 4.5.1, the oldest and the newest on this PC.
- [ ] **Step 4: Time**: 300 components and 1000.
- [ ] **Step 5: Each new line ablated**: a test dies.
- [ ] **Step 6: One independent reviewer** over the branch, given the specification and not this plan's conclusions; and again over what its findings changed.
- [ ] **Step 7: The gate**, whole, and CI's limit for it on Windows. Commit.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **The headers read the components and do not link them.** Linked for their usage alone, `$<COMPILE_ONLY:...>`, they would have CMake's own answer for every directory. They would have the rest of what a target publishes too: the sources of an interface library were compiled into three targets of a small project where they belong in one, and the specification says that the headers carry no link. Cost: the module has to find out what CMake knows, which is most of this work.
2. **The headers order the directories, and tell nothing.** A form of this work that was reviewed had the headers say which directories are system ones, for each reader. Then a component that links one of two packages searches the one it links behind the other, which it did not, and where both have a header of one name it finds another than before, and than the definitions. Listed last as plain ones, no two of them change places for anybody. Cost: a warning that a vendor's header draws is shown for the definition file as before, and stops it under `-Werror`; the package named in `LINK_LIBRARIES` spares it that.
3. **All of them or none, for the whole build.** Moved one at a time, one of a package's two directories changes places with the other. Where a single target of the build searches such a directory among its own, its sources find the vendor's header, and what is generated has to find the same. Cost: one target that states a directory of a package itself leaves the fault as it is, for every package. So the configure says so, with the target and the directory; the build page has what helps.
4. **Every component counts, every image, every target that links the definitions generated for one, by way of others too, and what these reach by their links or by the objects among their sources.** What nothing links that is part of an image cannot disagree with one. Cost: a unit test that links neither a component nor the definitions, states a directory of the package itself and links the headers by hand found what the definitions found, and now does not.
5. **What a component states for its own sources is a plain directory to them, be it stated with `SYSTEM`.** No property tells `SYSTEM PUBLIC x` from `PRIVATE x` and `SYSTEM INTERFACE x`, by which a library spares its users the warnings of its headers and still finds its own first. In a library that is no component it is left alone: a vendor's library that is built with the project is compiled so, and would keep every project from this that has one. Cost: `SYSTEM PUBLIC` on a component leaves the fault as it is until the directory comes to it through a library, which the page says; and what is generated agrees with the components, and not with such a library of the vendor's.
6. **The module reads what can be read while CMake configures**: paths, names, conditions, and the expressions that pass on what they hold. Under a condition each directory counts and each target, but where it is known by then that the condition is not met, for an option of the project, the system or the compiler: a package under an option that is off is no part of the build, and would keep the fault in each project that has one. The build type is not known by then: a directory may set its own, and CMake may be told to take the release of a package for a debug build. An expression is a condition by its place, whatever its name, since CMake has many and gets more. Anything else keeps every directory where it is: a directory taken from a target by name, one that an expression puts together, a package that one directory alone knows and that calls nothing of the module, or that a further copy of a source directory imports which calls nothing either. Cost: such a project keeps the fault until it states the thing otherwise, and is told so.
7. **Which directories are a package's comes along the links, and is not a list of the module's own.** What the headers carry depends on who reads them: while CMake reads a component of headers alone that hands the generated ones on, they bring nothing of that component. A list made while configuring put the directories of others before its own for some readers. Said by each target, in a property that CMake follows as it follows the directories, each reader gets what it gets of the directories themselves. Cost: the headers take one text apart in an expression, since CMake follows a property once for one reader.
8. **What a reader finds only after the headers is listed before the packages too.** Where a component of headers alone hands the generated ones on and links a library behind them, whatever links that component searched the packages of others before the library. The definitions do not, now, so neither does the reader. Cost: each target says of its directories once more, in a property of the module's, and whatever it says there that CMake does not have it publish would be searched by its readers. So the module adds what CMake adds and no more: the two directories of `CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE` to a library that is neither an object one nor imported, to a program only where that exports its symbols, and to no custom target.
9. **What is generated for an image whose components were compiled against the headers of another lists first what was registered before the call of that one.** For a unit test, a fake listed before the packages of the product would be found by its definitions, and the components of the product were compiled without it. What is registered later comes behind all that, and is in order by itself: a double of the test that links a package of its own finds a fake of a header of that, and so do the definitions. That takes the headers of the other to carry nothing else: its call comes first, and after each component that it links; no third image takes part; and they list no directory that no component brings. Cost: with the calls the other way round every directory of the build stays where it was, and the configure says so.
10. **An image whose compiled components read no generated header stays as it is**, unsaid. Its components find what their own links bring, whatever the definitions do. Cost: in such a project the definitions may find the vendor's header, as before.
11. **Two directories are one where their names lead to one place, whatever their case.** A component names its neighbour `../sdk`, and a package its own directory `cmake/../include`; and some disks take two names that differ by case for one. Cost: where two directories do differ by case alone, and one is a package's, every directory stays where it was.
12. **An image whose headers have their `SYSTEM` property set keeps every directory of the build where it was.** CMake has all that they carry for system directories then, and a component finds a package that it links itself before them. The directory of the image sets the property where it is added with `SYSTEM`, and so may the project, to be spared the warnings of a package's headers. Cost: such a project keeps the fault until the property is off, and is told so; the page names `LINK_LIBRARIES` of the call for the warnings in what is generated, and for those in a component a link to the package that is `PRIVATE`.
13. **It is a message and no warning**, once for a configure and with five reasons at most, each of which names what stands in the way. A project has such a target for its own reasons, and nothing may be wrong with it. It is not given where no component brings a package. Cost: a project that has the fault and reads no message keeps it.
14. **All of it is read at each configure.** 300 components that link 20 packages between them were configured in 1.7 s and now in 2.7, and 1000 of them in 15.4 and now in 26.8; registered after the call, in 2.1 and 2.9, and in 17.9 and 25.6. Without a package, 300 take 1.9 s in place of 1.6 and 1000 take 15.5 in place of 14.4. 50 that link five packages take 0.56 in place of 0.48, and 6.8 in place of 6.2 beside 2000 targets that have nothing to do with them. That was measured on a quiet machine with an earlier form; the last takes as long as that one, in six to eight rounds of each in turns on a busy one. There 100 components with 20 unit tests beside the product take 0.96 s in place of 0.60, and 400 with 80 take 9.1 in place of 5.0. Nearly all of it is spent when CMake generates: each target that reads the headers has it evaluate their list anew.
15. **A test job of CI gets 60 minutes, and no longer 40.** The Windows ones took up to 36.1 on `master`, and one took twice as long as another of the same run. The tests of the module that were there took 731, 1040 and 1149 s of the last run, and those of this work should add two or three minutes. Cost: a job that hangs holds the run twenty minutes longer.
16. **The headers list each directory once behind the generated ones, and nothing empty.** A command of the project may read the list and put an option before each item. Before an empty one it stands alone, and the compiler takes the next argument for the missing directory. CMake leaves an empty item wherever it has given what stands there before, so what was listed follows the ordered directories in one expression that drops these. Cost: where a component of headers alone hands the generated ones on, a command that reads the list finds their directory in it twice. The compiler is given it once.
17. **What is compiled without the headers is left alone, and the texts say so.** A library of the vendor's that is built with the project, one of the project's own that is no component, a component that `NO_PROPAGATE_HEADERS` leaves without them: each finds the vendor's default where it links the package and nothing brings it the project's directory first. The definitions found it too where the package was registered first, and no longer do. No property tells what such a source includes, and a message for each library that links a package and is not handed the headers would be given in nearly every project that has a package. Cost: where no component reads the header in question, such a project was right by luck, and is wrong until the library is given the project's directory. The changelog says who has to look, and the page what to write.
18. **A link to a name that no target has is told of where it may be a package that the module cannot see**, and by the target that links it. In the top directory there is none that cannot be seen, so nothing is said there of an optional package that is missing. In another directory the two look alike. Cost: a library of another directory that names a missing package in an expression that drops it keeps every directory of the build where it was, and the configure and the page say to link it in an `if(TARGET ...)`.
19. **A directory that does not exist is read as it is written.** A step of the build may create it. Asked to follow the links in such a path, CMake 3.28 and later warn, which ends a configure that takes the warnings for developers for errors. Cost: two names of one place, by a link, count as two until the directory is there and CMake configures again.
20. **Where such a directory is missing and an imported target that something links hands the headers on, every directory stays where it was.** CMake stops where an imported target brings a directory that does not exist, but where what reads the target had the directory from another before. A component of headers alone hands the generated ones on, with all that they carry. One that is imported, or that a package was told to link, passed by the order of the links, and the headers in order, which name each directory once more, stopped the configure of a fresh tree. Cost: such a project keeps the fault until it creates the directory while CMake configures, and is told so.
21. **What the project has the headers list is a plain directory to whatever reads them.** So a package's there keeps every directory where it was, as one does that a component states, and so does one that cannot be read. Named by the package's name, `$<TARGET_PROPERTY:hal,INTERFACE_INCLUDE_DIRECTORIES>`, it stopped the configure of a form of this work, since the headers in order ask each target for more than its directories. Any other stays before the generated headers if it stands there, where a unit test has its own fake of one found, and is in order with the rest if it stands behind them. Cost: a project that lists a package's directory there keeps the fault until the headers link the package, and is told so. What the project has the headers say to be a system directory, with `SYSTEM INTERFACE` or in `INTERFACE_SYSTEM_INCLUDE_DIRECTORIES`, is one to whatever reads them. A package's changes nothing by that. One that a component has among its own keeps every directory where it was, and so do marks that cannot be read, such as all that the headers list, by their own name. Any other is listed with those of packages: a component that is registered after the call is handed it as a plain one, and finds it where the definitions do, unless it stands before the generated headers (*Left open*). Where no component brings a package, nothing is moved for what the headers say, and nothing is said: a configure that speaks of packages in a project that has none sends its reader looking for one. Where the project has taken the directory of the generated headers out of the list, what is left of it is in order.
22. **Where a unit test links the components of a product, a directory that the project lists behind the generated headers of the product, and that no component brings, keeps every directory where it was.** A component of the product that links the package finds that directory before the package's, and what is generated for the test never had it. In order, one that links no package would find in it what the test does not. The directory of the generated headers itself, listed once more, is no such directory. Cost: `CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE`, set for a whole project, keeps the fault in one that has a unit test and defines its product in a directory of its own, until it is off there; the configure says so.
23. **Where a unit test links components of a product, and the project has made another list of the headers of either, no directory moves.** As the module writes them, both list first, behind the generated headers, what was registered before the call of the product. What the project puts in front of the generated ones is no such change (*Left open*). A project may have taken the component that brings the package out of one, which has helped against this very fault, or put a directory of its own in front. The components of the product were compiled with what came of that. Forms of this work that followed the list of the product, or what the two lists have in common, or what was registered before the call whether it is listed or not, each had the definitions of the test search two directories of the project's own the other way round in some such project, or a fake before a package of the product, and said nothing. Cost: such a project keeps the fault where its own list does not help, until it leaves the lists as the module makes them, and is told so.
24. **The older property that names the links of an imported library is followed where CMake follows it**, `IMPORTED_LINK_INTERFACE_LIBRARIES`, with the name of a configuration behind it, `NOCONFIG` for a build without a build type, or without. CMake goes by it where `INTERFACE_LINK_LIBRARIES` is empty, as a package has it that was exported long ago or that a find module defines, and never for an interface library. Read beside the newer one, a name in it that no target has kept every directory of a build where it was. Whichever of its configurations the build takes counts, and so do the others. Cost: a package that names another for a configuration that the build does not use counts as linking it.

## Left open

- **What is compiled with the vendor's default** (ruling 17): a library of the vendor's that is built with the project, one that is no component, and an archive that the vendor compiled. Nothing can tell which header each was compiled with. The page and the changelog say what to do: give the library the project's directory first, or tell the package `SYSTEM OFF`.
- **Two packages with a header of one name.** The order of the registrations decides for the definitions, and that of the links for a component, as before. A header of that name in a directory that a component publishes is found by both.
- **Two directories of the project's own with a header of one name, behind a package's.** In a unit test, or for a reader that has the headers by a component of headers alone, the two may stand in another order than for the definitions. Where a package had a header of that name too, and hid both, each now finds one of the two, and not the same. It takes three headers of one name: 2 of 500 random projects made for it had it. Such a reader may also find two directories in another order than before with no package's in front of them, where a component that it links hands it one of the two after the headers: 1 of some 11,000 random projects had that.
- **A circle of static libraries.** CMake leaves out a directory of one of them that it comes to while it is reading that circle, and which one depends on where it entered. The definitions, and what is handed the headers, may have one of these now that they had not before. It stands behind all that they had, but for the packages: 1 of 500 random projects made with such circles had it. Two directories of the project's own may change places for a reader so, too.
- **A package that a unit test alone brings, and what is compiled against the headers of the product.** A component of the product may link the package for itself alone, and a double of the test bring it beside a fake of a header of it; or a double that links it is compiled against the headers of the product, and not against those of the test. What is generated for the test may find the fake now where it found the package's header before, and the component or the double finds the package's. The headers of the product bring no header of that name, nor one that is generated for the double, so no variable that these know is laid out by it. 5 of 500 random projects that have such doubles had it.
- **A directory that the project lists before the generated headers of a product.** The components of the product find a header there first. What is generated for a unit test of them does not search it, or, where a component brings it, searches it in its place among the others, as before this work. Nothing is said of it. Where such a header and the package's default of it say the same, and another directory of the project has a third that says something else, the test was right by that and finds the third now. Listed before the generated headers of both, the directory is searched first by all of them.
- **A system directory that the project has the headers list before the generated ones**, with `SYSTEM BEFORE INTERFACE`. A component that is registered after the call and that the image links is handed it as a plain one, and searches it first, as before this work; the definitions search it last. Stated without `BEFORE`, both search it last where the components bring a package; where they bring none, nothing moves.
- **The objects of a library that a target names among its sources under an option that is off** count as if it were on, since the objects are looked for by their expression alone. A reason too many may come of it, and never one too few.
- **What no property of a target shows**: the include directories of a source file, a `-I` among the options.
- **What a call changes that is deferred three times over**, in the top directory. The module puts the directories in order in such a call, so that all that is deferred once or twice is done by then, and it does not see what comes later. A directory that the project puts in front of what the headers of a product list is then found by the components of the product, and not by what is generated for their unit test. And a list that the project reads, turns round and sets again so late stops CMake, since the headers no longer list one item for each component.
- **A directory of the project's own that is a system one to the sources of one component alone.** An `include_directories(SYSTEM …)` of the directory that defines the component names what the component publishes as a plain one, or its own `SYSTEM PRIVATE` what another does, and no property shows that either. Such a component searches the packages before that directory. The definitions did where the package was registered first, and do not any more: 7 of some 14,000 random projects had it, among whose statements these were.
- **A directory that is stated for the C++ sources of a target alone** counts for the target.
- **The copies of a source directory that is added twice** are asked for themselves where they call the module, and else are taken for the first. What such a copy imports is told of. A program in it that links what is generated is not seen.
- **An alias without `::`** of a package that is imported where nothing calls the module cannot be told from a library of the system, which is linked by such a name. No directory of it counts, and nothing is said. The page says to give it a name with `::`.
- **`$<CONFIG>` within a path** is read for the build type of the directory that is asked, the top one for most. Where another directory has another, or an imported target stands for another, one directory may be read as two.
- **An imported target that hands the headers on beside a missing directory**, where one directory alone knows it that calls nothing of the module. CMake stops where a program there has the missing directory from another target first, and did not before; it names the path and the target. One that links the definitions there, for a program that takes a package's directory for a plain one, is not seen either: the directories are listed in order, and such a program finds the package's header where the definitions find the project's.
- **A warning in a header of a package** is shown for the definition file, as before (ruling 2).
- **What else a component publishes**, `INTERFACE_COMPILE_FEATURES` and `INTERFACE_PRECOMPILE_HEADERS`, is not carried by the headers, before this work and after it.
- **CI has one release of CMake, the newest.** What an older one refuses is not seen there. The tests of the module pass with 3.31.7 and with 4.5.1 on this PC; none of 3.30 is on it.
- **A check through CMake's file API**, kept for later (the maintainer, 2026-12-29). From CMake 3.27 on a project can ask for the answer of that API itself, with `cmake_file_api(QUERY API_VERSION 1 CODEMODEL 2)`. It lists the include directories of every target in their order and says which are system ones, for what this work leaves as it is as well. CMake writes it when it has generated the build, too late to put a directory anywhere, and in time for a step of the build that says where a component and the definitions find two files for one header. Two components that each have a `version.h` of their own are no fault, so it has to follow the includes from the headers that the external types name.
- What [the plan before this one](2026-12-27-cmake-late-components-and-own-files.md) left open stays open, but for the system include directory.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 25e36520 | `master` after the plan before this one, whose gate is in it: 16203 passed, 100 % |
| 1 | 55356331 | 227 tests in a class of their own; 208 of them fail with `master`'s module, and the others hold what stays. Several of the last came of the ablation, each for a line that no test held, and one of these found a fault |
| 2 | 609647a3 | Section 7.1, a section of its own on the build page, the changelog, and their pins. Every way out that the page names was built and run, 97 cases with those that only look like one, each for what the program reads in the end. Five texts were wrong before that or before a reviewer tried them: a way out that did nothing for a package exported with `SYSTEM`, one that did nothing for a component, one that made it worse, one that led to another reason, and one that turned a directory aside of which the configure says something else |
| 3 | 426640c0 | The limit of a test job of CI, and its pin |
| review | 55356331, 609647a3 | Eight looks of independent reviewers, each over what the one before had changed, and all that they led to is in these commits. **The first** saw a form that told each reader which of its directories are a package's. Eight kinds of project went from right to wrong by it: a directory with two owners became a system one for both, and a component that spells its own directory `../sdk` found another header than before. **The second** saw the directories moved one by one, so that two of one package changed places (rulings 2 and 3 come of these two). **The third** found that the order holds, and a warning of CMake at each configure for a directory that is not there yet (ruling 19), a package that this build does not have (ruling 18), and that what a unit test alone brings was not in order (ruling 9). **The fourth** found a configure that never ended, where a source directory is added once more below itself; one that stopped at an imported component which the top directory does not know; and programs that come to the definitions by another target, which nobody had looked at (ruling 4). **The fifth** found that memory was written over where the project marks what the headers list by the older property (ruling 21), that two directories were added for whatever reads the headers where a program is a component, and that two kinds of links were not followed: those that an imported target names by an older property, and those of a program that comes to the definitions by an imported library. **The sixth** looked at projects that change the lists of the headers by hand: what is generated for a unit test went by the calls, and no longer by the list of the product. It also found reasons given in a project that has no package. **The seventh** found that the answer made it worse: with the list of the product followed instead, the package of a component that the project had taken out of that list was searched behind the fakes. So nothing moves where either list is another than the module makes it (ruling 23). **The eighth** found nothing to mend in the module, and its five remarks on sentences are in |
| 3 | 55356331 | The checks on the last code. **Random projects**, each configured with `master`'s module, with this one and without either, and compared source by source, pair by pair of directories, and three by three: 9,180, of them 1,200 with CMake 3.31.7 under make and with 4.5.1 under Ninja. No two packages change places, no two others do, nothing is lost or added, and what a component and the definitions agreed on they still do, but for the gaps of *Left open*: five projects have the first of these, and one has that of a directory which is a system one to the sources of one target alone. 1,476 projects are mended. 720 more, with every menu of statements, show 985 reasons, each of them true. 480 have a command read the lists by the property, and it finds what it found. **The generators of the reviewers**: 840 projects, none worse. **A wide menu** of what people write in a `CMakeLists.txt`, from the plan before this one: of 300 the same 271 configure, and of 150 that were built the same do; where no directory of a package moves, 229 projects, CMake writes the same files byte for byte, but for the lines of the module that it names. **The program** of *What this answers* and the unit tests below a product, with the real tool, under the address sanitizer. **Exports**: 32 set-ups, each with one property more, or two where a component comes late. **The tests of the module** pass with CMake 3.31.7, 4.4.3 and 4.5.1. **Time**: as ruling 14 says. **Ablation**: of 707 changes 24 lived. Six have a test since. Of the others 12 cost time alone, five take away a property that the caller has read already, and one leaves empty items in a text, which a filter drops in any case. The gate: 16430 passed, 100 % |
