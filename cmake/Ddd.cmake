# Ddd.cmake
#
# CMake integration of the DDD data dictionary. It provides two functions:
#
# * ddd_add_component(<target> JSON <file>...): registers the DDD description(s) of a component on its target, and
#   creates the on-demand <target>.ddd target checking that component on its own.
# * ddd_generate(<image> ...): collects the descriptions of all components in the link closure of the given image,
#   generates the global definition file, the per-component interface headers and the a2l, writes the resolved data
#   dictionary beside them, and links the result into the image. With ADDRESSES_FROM_IMAGE or ADDRESS_MAP the a2l is
#   written after the link instead, every address it carries read out of the linked image, or out of the map a step
#   of the project's extracts from it.
#
# The collection relies on the custom transitive property DDD_JSON, introduced with the TRANSITIVE_LINK_PROPERTIES
# feature of CMake 3.30: the description files travel through the link graph like usage requirements, so an image
# collects exactly the components it actually links - no more, no less. Only the collecting mode needs 3.30; passing
# a ready made project description with PROJECT works on older CMake as well.
#
# Typical use:
#
#   list(APPEND CMAKE_MODULE_PATH "/path/to/ddd/cmake")   # or: ddd cmake-dir
#   include(Ddd)
#
#   add_library(sensor_hub STATIC sensor_hub.c)
#   ddd_add_component(sensor_hub JSON sensor_hub.ddd.json)
#
#   add_executable(firmware main.c)
#   target_link_libraries(firmware PRIVATE sensor_hub)
#   ddd_generate(firmware)
#
# Any single-config generator does: Ninja, or a Makefile generator.

# The module itself needs CMake 3.20: it relies on cmake_path() and string(JSON) throughout. Checked at include
# time, because an older CMake would otherwise fail on whichever of those commands it reaches first, with a message
# that names the command rather than the actual floor. Collecting descriptions through the link graph needs 3.30 on
# top of this - see _ddd_require_transitive_properties below.
if(CMAKE_VERSION VERSION_LESS 3.20)
    message(FATAL_ERROR "Ddd.cmake requires CMake 3.20 or newer (found ${CMAKE_VERSION}): it relies on cmake_path() "
                        "and string(JSON).")
endif()

# The tool itself. Set -DDDD_EXECUTABLE=<path> to use a specific installation, for example the one of a virtual
# environment, or a wrapper script running "python -m ddd".
find_program(DDD_EXECUTABLE NAMES ddd DOC "The ddd data dictionary tool")

# The release this module belongs to, spelled the way "ddd --version" spells it. Bumped with every other place the
# release states its version; tests/test_documentation.py compares it with the package's own.
set(DDD_MODULE_VERSION "0.11.0")

# The module and the tool it drives have to be one release. "ddd cmake-dir" and the header above invite a project to
# copy this file into its own tree, where it then sits beside whichever ddd the environment happens to have - and the
# two drift apart silently: every option this module passes is checked by argparse at *build* time, so a module newer
# than its tool configures cleanly and then fails on "unrecognized arguments: --dictionary", which names the option
# and not the mismatch behind it, while a module older than its tool builds happily with the option set of a release
# nobody is running. Asked at include time, because it is a property of the pair rather than of anything a call says.
#
# And asked at every configure, the answer kept for that run alone: the release answering at a path can change while
# the path stays - "pip install -U" into the environment DDD_EXECUTABLE names, or an editable install whose checkout
# moved on - and an answer the cache kept by the path skipped the question there, the one case it exists for, until a
# fresh build tree asked it. "ddd --version" answers without loading the rest of the tool, so the question costs next
# to nothing; a global property, which lasts for the configure run, keeps it from being asked again by each directory
# including the module, which has no include guard.
#
# Tolerant where it cannot tell - a tool that does not answer --version at all is broken in a way the next
# execute_process() will say more about - and fatal where it can: a mismatch is a build that fails later, with less
# to go on.
function(_ddd_verify_tool_version)
    execute_process(COMMAND "${DDD_EXECUTABLE}" --version
                    OUTPUT_VARIABLE output
                    RESULT_VARIABLE status
                    ERROR_VARIABLE error
                    OUTPUT_STRIP_TRAILING_WHITESPACE
                    ERROR_STRIP_TRAILING_WHITESPACE
                    ENCODING UTF-8)
    if(NOT status EQUAL 0 OR NOT output MATCHES "ddd +([^ \t\r\n]+)")
        message(WARNING "Ddd.cmake: cannot tell which release \"${DDD_EXECUTABLE}\" is (${status}): "
                        "${error}${output}")
        return()
    endif()
    set(found "${CMAKE_MATCH_1}")
    # Spelled rather than compared as versions: a prerelease ("0.10.0rc1") is not a CMake version, and VERSION_EQUAL
    # would read it as the release it precedes.
    if(NOT found STREQUAL DDD_MODULE_VERSION)
        message(FATAL_ERROR "Ddd.cmake is ${DDD_MODULE_VERSION} and \"${DDD_EXECUTABLE}\" is ddd ${found}. The "
                            "module and the tool are one release: this pair configures cleanly and fails at build "
                            "time, on an option one of the two does not know. Point DDD_EXECUTABLE at the ddd of "
                            "this release, or include the Ddd.cmake that ships with the tool - \"ddd cmake-dir\" "
                            "prints the directory it is in.")
    endif()
endfunction()

get_property(_ddd_asked GLOBAL PROPERTY DDD_VERSION_ASKED)
if(DDD_EXECUTABLE AND NOT _ddd_asked STREQUAL "${DDD_EXECUTABLE}|${DDD_MODULE_VERSION}")
    _ddd_verify_tool_version()
    set_property(GLOBAL PROPERTY DDD_VERSION_ASKED "${DDD_EXECUTABLE}|${DDD_MODULE_VERSION}")
endif()

# As get_property(), with the variable empty where the property is not set. That removes the variable then, and CMake
# finds a cache variable of its name in its place: an option of the project called "images" was taken for the list of
# the images. What is read without this function goes into a name that no option has, its_ or is_ something.
function(_ddd_get_property variable)
    if(ARGC EQUAL 4)
        get_property(_ddd_value ${ARGV1} PROPERTY "${ARGV3}")
    else()
        get_property(_ddd_value ${ARGV1} "${ARGV2}" PROPERTY "${ARGV4}")
    endif()
    set(${variable} "${_ddd_value}" PARENT_SCOPE)
endfunction()

# A keyword whose value expanded to nothing - ddd_generate(... ADDRESS_MAP ${DDD_MAP}) with DDD_MAP unset or empty,
# the ordinary CMake mistake - reads to cmake_parse_arguments() as a keyword that was never given at all, and every
# check below is written as if(arg_X), which cannot tell the two apart. Dropped in silence, each one changes what the
# call does: ADDRESS_MAP writes the a2l before the link, with every ECU_ADDRESS 0x00000000, and adds no step reading
# the map after it; PROJECT falls into the collected mode and generates out of the link closure instead of out of the
# file the caller named. Refused here, once, for both functions.
#
# The bare form is what KEYWORDS_MISSING_VALUES names. The quoted form, ADDRESS_MAP "${DDD_MAP}", which every recipe
# writes, is a value to PARSE_ARGV - an empty string - and is named by nothing it reports, so the arguments are walked
# here, each value by the keyword it belongs to: the options end a keyword's values, a keyword taking one value has
# it after one argument, and one taking several has them up to the next keyword. A keyword whose values are all empty
# was given none. An empty one among others drops out of the list without a word, and the call does without it - a
# SEVERITY "unused-output=info" "${RAISE}" with RAISE mistyped is a policy weaker than the call says - so it is refused
# as well. It is a macro because ARGV<n> belongs to the function that was called, not to a helper; it reads them by
# number, up to the count its caller hands it (ARGV<n> beyond it may be an outer function's), and works from CMake 3.20
# on. The keywords are the caller's cmake_parse_arguments() lists, which it hands over spelled the same way.
# A macro, so its locals - each spelled _ddd_<name> - are set in the scope of the function calling it.
macro(_ddd_refuse_empty_keywords context argument_count options one_value multi_value)
    set(_ddd_options "${options}")
    set(_ddd_one_value "${one_value}")
    set(_ddd_multi_value "${multi_value}")
    set(_ddd_empty ${arg_KEYWORDS_MISSING_VALUES})
    set(_ddd_blank "")
    set(_ddd_filled "")
    set(_ddd_keyword "")
    set(_ddd_index 1)
    while(_ddd_index LESS ${argument_count})
        set(_ddd_argument "${ARGV${_ddd_index}}")
        set(_ddd_value TRUE)
        if(_ddd_argument STREQUAL "")
            # A value, and never a keyword, though IN_LIST finds "" in a list that is empty, as one of these may be.
            if(NOT _ddd_keyword STREQUAL "")
                list(APPEND _ddd_blank "${_ddd_keyword}")
            endif()
        elseif(_ddd_argument IN_LIST _ddd_one_value OR _ddd_argument IN_LIST _ddd_multi_value)
            set(_ddd_keyword "${_ddd_argument}")
            set(_ddd_value FALSE)
        elseif(_ddd_argument IN_LIST _ddd_options)
            set(_ddd_keyword "")
        elseif(NOT _ddd_keyword STREQUAL "")
            list(APPEND _ddd_filled "${_ddd_keyword}")
        endif()
        # A keyword taking one value has it now, and what follows belongs to none.
        if(_ddd_value AND NOT _ddd_keyword STREQUAL "" AND _ddd_keyword IN_LIST _ddd_one_value)
            set(_ddd_keyword "")
        endif()
        math(EXPR _ddd_index "${_ddd_index} + 1")
    endwhile()
    set(_ddd_among "")
    foreach(_ddd_name IN LISTS _ddd_blank)
        if(_ddd_name IN_LIST _ddd_filled)
            list(APPEND _ddd_among "${_ddd_name}")
        else()
            list(APPEND _ddd_empty "${_ddd_name}")
        endif()
    endforeach()
    set(_ddd_refusals "")
    if(_ddd_empty)
        list(REMOVE_DUPLICATES _ddd_empty)
        list(JOIN _ddd_empty "\", \"" _ddd_spelled)
        string(APPEND _ddd_refusals
               "${context}: \"${_ddd_spelled}\" was given no value. A variable that expands to nothing leaves the "
               "keyword with no argument, which reads exactly like a keyword that was never given - so the call "
               "would quietly have done something else. Give it a value, or leave the keyword out.\n")
    endif()
    if(_ddd_among)
        list(REMOVE_DUPLICATES _ddd_among)
        list(JOIN _ddd_among "\", \"" _ddd_spelled)
        string(APPEND _ddd_refusals
               "${context}: \"${_ddd_spelled}\" was given an empty value among its values. A variable that expands "
               "to nothing there drops out of the list without a word, so the call would quietly have done without "
               "it. Give it a value, or leave it out.\n")
    endif()
    if(NOT _ddd_refusals STREQUAL "")
        message(FATAL_ERROR "${_ddd_refusals}")
    endif()
endmacro()

# A path spelled as the pattern file(GLOB) matches that path with, and nothing else: the glob reads "[", "*" and "?" as
# pattern syntax wherever they are, so a checkout in "pr[1]" would have its own directory read as a character class.
function(_ddd_literal_pattern variable path)
    string(REGEX REPLACE "([[*?])" "[\\1]" literal "${path}")
    set(${variable} "${literal}" PARENT_SCOPE)
endfunction()

# Has the build configure again, before it does anything else, once a file appears where there is none now, or goes
# where there is one: a glob of its own path with CONFIGURE_DEPENDS, which every build checks first. The configure
# dependencies cannot do it, CMake taking none on a file in the build tree, and none on a file that does not exist.
function(_ddd_watch_file path)
    _ddd_literal_pattern(literal "${path}")
    file(GLOB ignored CONFIGURE_DEPENDS "${literal}")
endfunction()

# The transitive property feature is only needed when the component descriptions are collected through the link
# graph; a caller passing PROJECT never reaches this check.
function(_ddd_require_transitive_properties context)
    if(CMAKE_VERSION VERSION_LESS 3.30)
        message(FATAL_ERROR
                "${context}: collecting the DDD descriptions through the link graph requires CMake 3.30 or newer "
                "(found ${CMAKE_VERSION}): it relies on the TRANSITIVE_LINK_PROPERTIES feature. An older CMake would "
                "silently collect an incomplete set of components. Pass a ready made project description with "
                "PROJECT to ddd_generate() instead.")
    endif()
endfunction()

# Watches the "includes" wildcards of a project description, so that a file one starts or stops matching is noticed.
# The files "ddd sources" lists are dependencies of the configure, which is a watch over the files there were when it
# ran: one created later is not among them, and one deleted only leaves the generation with fewer inputs and the same
# command. Each include is therefore globbed with CONFIGURE_DEPENDS, as the templates are, and the build looks at it
# again before it does anything else, re-running configure when the files found differ. The result is not used: the
# tool is the one that resolves the includes. A pattern with "**" is watched by its last segment at every depth of two
# directories, which is more than it matches: of the one before its first wildcard, as CMake reads some of these
# otherwise than the tool, "[^a]" say; and of those before its first "**", as their wildcards may lead through a link.
# No link below the two is followed, since CMake would warn at every build of one that leads back up, so what the tool
# finds through one is not noticed. And every build scans the whole tree below them, which an include of a large tree
# should keep in mind.
#
# A relative include is the tool's to read from the directory of the file naming it, whatever characters that
# directory has, so those of the directory are escaped before the include is joined to it: a checkout in "proj [v2]"
# is no character class. The ".." that the include begins with are followed before that, in the path alone, as a glob
# finds none in a directory that it reads as a pattern; the path that the tool names the file by has no link. An
# absolute include is read whole as a pattern, by the tool as here. Tolerant like the call asking for the list: a file
# that is missing - the tool lists an include that does not exist, and says so - or is no project, or whose "includes"
# is no list, has nothing to watch, and is no reason to refuse to configure.
function(_ddd_watch_includes description)
    if(NOT EXISTS "${description}" OR IS_DIRECTORY "${description}")
        return()
    endif()
    file(READ "${description}" content)
    string(JSON kind ERROR_VARIABLE error TYPE "${content}" "project" "includes")
    if(error OR NOT kind STREQUAL "ARRAY")
        return()
    endif()
    string(JSON count LENGTH "${content}" "project" "includes")
    if(count EQUAL 0)
        return()
    endif()
    cmake_path(GET description PARENT_PATH base)
    math(EXPR last "${count} - 1")
    foreach(index RANGE 0 ${last})
        string(JSON entry GET "${content}" "project" "includes" ${index})
        if(WIN32)
            string(REPLACE "\\" "/" entry "${entry}")
        endif()
        cmake_path(HAS_ROOT_NAME entry rooted)
        cmake_path(HAS_ROOT_DIRECTORY entry has_root_directory)
        if(rooted OR has_root_directory)
            set(where "")
        else()
            string(REGEX MATCH "^(\\.\\.?/+)+" up "${entry}")
            string(LENGTH "${up}" length)
            string(SUBSTRING "${entry}" ${length} -1 entry)
            cmake_path(SET where NORMALIZE "${base}/${up}")
            _ddd_literal_pattern(where "${where}")
        endif()
        string(FIND "/${entry}" "/**" length)
        if(NOT length EQUAL -1)
            string(SUBSTRING "${entry}" 0 ${length} directories)
            string(REGEX MATCH "^[^*?[]*/" directory "${entry}")
            string(REGEX REPLACE "^.*/" "" final "${entry}")
            file(GLOB_RECURSE ignored CONFIGURE_DEPENDS "${where}${directory}${final}" "${where}${directories}${final}")
        else()
            file(GLOB ignored CONFIGURE_DEPENDS "${where}${entry}")
        endif()
    endforeach()
endfunction()

# Keeps the list of files a project is made of in the build tree, and rewrites it only when it differs: the generation
# depends on it, so that a list that changed - a file added to a wildcard, or one removed from it, which leaves every
# other input of the generation and its command line as they were - runs it again, and one that did not leaves the
# build with nothing to do.
function(_ddd_write_source_list file sources)
    string(REPLACE ";" "\n" listed "${sources}")
    set(current "")
    if(EXISTS "${file}")
        file(READ "${file}" current)
    endif()
    if(NOT "${current}" STREQUAL "${listed}\n")
        file(WRITE "${file}" "${listed}\n")
    endif()
endfunction()

# Asks the tool which files a project description is built out of. A hand written project pulls its components in
# through "includes" - possibly with wildcards - so the project file alone is a wholly insufficient dependency: edit a
# component and the build would happily link yesterday's globals and a2l. The list is resolved at configure time and
# registered with CMAKE_CONFIGURE_DEPENDS, so that an edit of any of the files re-runs configure; the wildcards
# themselves are globbed with CONFIGURE_DEPENDS (_ddd_watch_includes), which is what notices a file starting or
# stopping to match, and the list is kept in the build tree for the generation to depend on (_ddd_write_source_list).
#
# Tolerant on purpose, and never silent: what the tool lists is what the project names, whether or not it could be read
# - a plugin that stopped importing is listed, and so is one whose model raises - so that the edit repairing it re-runs
# configure. What it has to say about the project (stderr: a plugin that does not import, an include that is missing) is
# printed as a warning, graded by the build's SEVERITY and STRICT, the configure being the one place that reaches a
# developer before the build does. The file exists and parses by now (ddd_generate refuses it otherwise); if the tool
# cannot resolve it all the same - a root failing its schema - or cannot be run, the result is empty, a warning says
# so, and the build falls back to depending on the project file alone, as a configure dependency, rather than failing
# to configure at all. A usage error is not the project's, and no fallback mends it: the tool refusing what the call
# asks of it - a SEVERITY naming no check, exit 2 where a project it cannot resolve is exit 1 - stops the configure in
# its own words, as the record written next would.
function(_ddd_project_sources variable project_file)
    # The rest of the arguments are the severity policy of the build (-W, --strict): what the tool says about the
    # project is graded as the build grades it, so that a check the build relaxed is not warned of at every configure.
    execute_process(COMMAND "${DDD_EXECUTABLE}" sources "${project_file}" ${ARGN}
                    OUTPUT_VARIABLE output
                    RESULT_VARIABLE status
                    ERROR_VARIABLE error
                    OUTPUT_STRIP_TRAILING_WHITESPACE
                    ERROR_STRIP_TRAILING_WHITESPACE
                    ENCODING UTF-8)
    if(status EQUAL 2)
        message(FATAL_ERROR "ddd_generate: cannot list the sources of \"${project_file}\" "
                            "using \"${DDD_EXECUTABLE}\" (${status}): ${error}")
    endif()
    if(NOT status EQUAL 0)
        message(WARNING "ddd_generate: cannot resolve the sources of \"${project_file}\" (${error}); the "
                        "generation will depend on that file alone.")
        # The file stays a dependency of the configure, so that its repair is what runs it again.
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${project_file}")
        set(${variable} "" PARENT_SCOPE)
        return()
    endif()
    if(NOT "${error}" STREQUAL "")
        message(WARNING "ddd_generate: \"ddd sources ${project_file}\" reported:\n${error}")
    endif()
    string(REPLACE "\r" "" output "${output}")
    string(REPLACE "\n" ";" sources "${output}")
    list(REMOVE_ITEM sources "")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${sources})
    # Every file listed that is a project, the root and the sub-projects it includes, has wildcards of its own.
    foreach(source IN LISTS sources)
        string(TOLOWER "${source}" spelled)
        if(spelled MATCHES "\\.json$")
            _ddd_watch_includes("${source}")
        endif()
    endforeach()
    set(${variable} "${sources}" PARENT_SCOPE)
endfunction()

# Writes the json schemas of the description file formats into a directory of the project's choosing, at configure
# time, so that an editor can validate a *.ddd.json while it is being written. The project decides where they go and
# points the "$schema" key of each description at the matching file - the same division as everywhere else here: DDD
# owns what the data means, the project owns where things live.
#
# Configure time rather than build time on purpose: the schemas describe the *installed* DDD, so regenerating them
# whenever the build is configured is what keeps them from describing a version that is no longer there. The flip side
# is that they only exist once the project has been configured at least once, which is why a project whose developers
# expect editor support straight after cloning commits them instead and runs "ddd schema all -o <dir>" by hand after
# an upgrade. Both are supported; SCHEMA_DIRECTORY is the choice that cannot go stale.
function(_ddd_write_schemas directory plugins)
    cmake_path(ABSOLUTE_PATH directory BASE_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" NORMALIZE)
    # Closed over the project's plugins, so that an editor validates a plugin's block as it is typed; a path spec
    # reaches the tool absolute, so the working directory of the configure step does not matter.
    set(plugin_arguments "")
    foreach(spec IN LISTS plugins)
        list(APPEND plugin_arguments --plugin "${spec}")
    endforeach()
    execute_process(COMMAND "${DDD_EXECUTABLE}" schema all --output "${directory}" ${plugin_arguments}
                    RESULT_VARIABLE status
                    ERROR_VARIABLE error
                    OUTPUT_QUIET
                    ENCODING UTF-8)
    if(NOT status EQUAL 0)
        # status carries the reason when the tool could not be started at all, in which case
        # stderr is empty and the message would otherwise say nothing.
        message(FATAL_ERROR "ddd_generate: cannot write the json schemas into \"${directory}\" "
                            "using \"${DDD_EXECUTABLE}\" (${status}): ${error}")
    endif()
    message(STATUS "ddd_generate: wrote the json schemas into \"${directory}\".")
endfunction()

# Records how this build runs DDD - the project description in use and the severity policy applied to it - next to the
# generated sources, so that an editor can report what the build reports. Neither is discoverable from the description
# files: without PROJECT the project description is written into the build directory out of the link closure, so which
# components belong together is a property of this build and nothing in the source tree names it at all.
#
# The same bargain as SCHEMA_DIRECTORY above: no step of the build consumes this file, it exists so that a tool
# outside the build can see what the build sees. "options" is the very list handed to "check" and "generate", so those
# three apply one severity policy. The <target>.ddd check of a component is not one of them: it applies the default.
#
# "origin" says where this build has the project description from - "collected" by this module out of the link graph,
# which writes it again at every configure, or "given" to it as PROJECT, a file somebody wrote. Only a given one is
# written into the record, which ddd gui edits the project of and no other, and which that stamps format 2.
#
# Configure time, and the project description is named rather than read - without PROJECT it is produced by
# file(GENERATE) at the end of this configure run, so it does not exist yet while this executes.
function(_ddd_write_build_info directory image project_file origin options)
    execute_process(COMMAND "${DDD_EXECUTABLE}" build-info "${project_file}"
                            --output "${directory}/ddd-build.json" --image "${image}"
                            --origin "${origin}" ${options}
                    RESULT_VARIABLE status
                    ERROR_VARIABLE error
                    OUTPUT_QUIET
                    ENCODING UTF-8)
    # Fatal rather than tolerant, unlike _ddd_project_sources over a project the tool cannot resolve: this reads nothing
    # that might not be ready yet, so a failure means either that the tool is broken or that SEVERITY names a check that
    # does not exist - and the second would fail the build a moment later anyway, with less to go on.
    if(NOT status EQUAL 0)
        message(FATAL_ERROR "ddd_generate: cannot record the build information in \"${directory}\" "
                            "using \"${DDD_EXECUTABLE}\" (${status}): ${error}")
    endif()
endfunction()

# Whether a description file's top level key is "component". The per-component check target may only run "ddd check"
# on component files: a vocabulary file - types, units, sections, constants or rasters - has no interfaces of its
# own, and handing one to "check" is an unrelaxable file-kind error that would break the <target>.ddd target for
# good. Such files still register on the target and are checked in context, through the project of every image that
# links the component.
#
# A file that does not exist yet - one the build writes into the build tree - says nothing about its kind either, and
# is taken to be a component until the configure that finds it reads what it is: the first build to find it there runs
# that configure by itself (ddd_add_component watches the file), so a vocabulary the build writes is checked in context
# from then on, and only a target built before the file is there checks it as a component - which it cannot pass.
#
# So is a file whose json does not parse at all, which is a different answer from "this is not a component": the file
# says nothing about its kind, and the reading it has to be told about is exactly what "ddd check" says. Answering
# FALSE dropped it from the target, so ninja reported "no work to do" over a file that does not parse and went on
# doing so - the target is built at configure time - until somebody configured again, which is not what a developer
# does after fixing a typo in a description.
function(_ddd_is_component_file variable description)
    if(NOT EXISTS "${description}")
        set(${variable} TRUE PARENT_SCOPE)
        return()
    endif()
    file(READ "${description}" content)
    string(JSON kind ERROR_VARIABLE unreadable TYPE "${content}")
    if(unreadable)
        set(${variable} TRUE PARENT_SCOPE)
        return()
    endif()
    string(JSON unused ERROR_VARIABLE error GET "${content}" "component")
    if(error)
        set(${variable} FALSE PARENT_SCOPE)
    else()
        set(${variable} TRUE PARENT_SCOPE)
    endif()
endfunction()

# The name a component description gives its component, read at configure time, or an empty string where none can be
# read: a vocabulary file has none, and neither has a file that does not exist yet or does not parse. A {component}
# template renders one file per component under this name, which is how the generation can declare those files at all
# (see ddd_generate).
function(_ddd_component_name variable description)
    set(name "")
    if(EXISTS "${description}")
        file(READ "${description}" content)
        string(JSON name ERROR_VARIABLE error GET "${content}" "component" "name")
        if(error)
            set(name "")
        endif()
    endif()
    set(${variable} "${name}" PARENT_SCOPE)
endfunction()

# Turns a path into an absolute one and refuses a source file that does not exist. A file below the binary directory
# is accepted unconditionally: it may well be generated later during the build. A project description is not taken
# so, being read when the build is configured (ddd_generate).
function(_ddd_absolute_input variable base context)
    set(path "${${variable}}")
    cmake_path(ABSOLUTE_PATH path BASE_DIRECTORY "${base}" NORMALIZE)
    cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${path}" NORMALIZE path_is_generated)
    if(NOT path_is_generated AND NOT EXISTS "${path}")
        message(FATAL_ERROR "${context}: the file \"${path}\" does not exist.")
    endif()
    set(${variable} "${path}" PARENT_SCOPE)
endfunction()

# Whether a file is named as a DDD description, *.ddd.json, compared without regard to case as the tool compares a name:
# X.DDD.JSON is one, as the tool reads it.
function(_ddd_is_description variable file)
    string(TOLOWER "${file}" spelled)
    if(spelled MATCHES "\\.ddd\\.json$")
        set(${variable} TRUE PARENT_SCOPE)
    else()
        set(${variable} FALSE PARENT_SCOPE)
    endif()
endfunction()

# Refuses a description whose top level key is "project". ddd_add_component() registers components and vocabulary files,
# whose includes nothing follows: a project file registered here is collected into the generation, but only the file
# itself is a dependency, so an edit to what it includes - or to a plugin it names - builds to "no work to do" over
# generated sources that no longer match the project. PROJECT of ddd_generate() is where a project file goes. A file
# that does not exist yet or does not parse says nothing about its kind, and passes.
function(_ddd_refuse_project_file target description)
    if(NOT EXISTS "${description}")
        return()
    endif()
    file(READ "${description}" content)
    string(JSON unused ERROR_VARIABLE absent GET "${content}" "project")
    if(NOT absent)
        message(FATAL_ERROR "ddd_add_component: \"${description}\" registered on target \"${target}\" describes a "
                            "project, and a component is not one. Name a project file with PROJECT of "
                            "ddd_generate(), which follows what it includes.")
    endif()
endfunction()

# Registers one or more DDD description files (*.ddd.json) on the given component target. The files are attached as
# transitive usage requirements: every image linking the component, directly or transitively, collects them with
# ddd_generate(). Files in the source tree must exist at configure time; files in the build tree may be generated
# later during the build.
function(ddd_add_component target)
    cmake_parse_arguments(PARSE_ARGV 1 arg "" "" "JSON")
    if(arg_UNPARSED_ARGUMENTS)
        message(FATAL_ERROR "ddd_add_component: unknown argument(s) \"${arg_UNPARSED_ARGUMENTS}\".")
    endif()
    _ddd_refuse_empty_keywords("ddd_add_component" ${ARGC} "" "" "JSON")
    if(NOT arg_JSON)
        message(FATAL_ERROR "ddd_add_component: at least one description file is required (JSON <file>...).")
    endif()
    if(NOT TARGET ${target})
        message(FATAL_ERROR "ddd_add_component: \"${target}\" is not a target.")
    endif()
    _ddd_require_transitive_properties("ddd_add_component")
    # The target says itself whether it was registered before, and not its name, which two targets may have where one of
    # them is imported: a supplier's archive in the product, and the double of it in the unit tests.
    get_property(registered_before TARGET ${target} PROPERTY DDD_OWN_JSON SET)

    foreach(description IN LISTS arg_JSON)
        _ddd_absolute_input(description "${CMAKE_CURRENT_SOURCE_DIR}" "ddd_add_component")
        _ddd_is_description(is_description "${description}")
        if(NOT is_description)
            message(FATAL_ERROR "ddd_add_component: \"${description}\" registered on target \"${target}\" is a DDD "
                                "description and has to be named \"*.ddd.json\".")
        endif()
        _ddd_refuse_project_file("${target}" "${description}")
        set_property(TARGET ${target} APPEND PROPERTY DDD_JSON "${description}")
        set_property(TARGET ${target} APPEND PROPERTY INTERFACE_DDD_JSON "${description}")
        # DDD_JSON travels through the link graph; the component's own files are recorded separately for the
        # per-component check target, which must not see the files of the components it links.
        set_property(TARGET ${target} APPEND PROPERTY DDD_OWN_JSON "${description}")
        # The name the description gives its component, read now for the headers ddd_generate() declares in the
        # images linking this target (see there). A file that may be a component and names none - its json does not
        # parse, or its component has no name yet - is a dependency of the configure step until it does, so that the
        # configure reading the name comes with the build after the repair: without it, that component's header would
        # be written by a generation that does not declare it until somebody next configured. A file that does not
        # exist yet, written into the build tree by the build, says nothing yet - neither the component it may
        # describe nor its kind - and no configure came by itself once it was there: under Ninja the build after its
        # header changed compiled the readers against the old one, and its .ddd target checked a vocabulary as a
        # component. It is watched instead, so that the first build to find it there configures again before it does
        # anything else, and reads both.
        _ddd_component_name(name "${description}")
        if(NOT "${name}" STREQUAL "")
            set_property(TARGET ${target} APPEND PROPERTY DDD_COMPONENT_NAMES "${name}")
        elseif(EXISTS "${description}")
            _ddd_is_component_file(is_component "${description}")
            if(is_component)
                set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${description}")
            endif()
        else()
            _ddd_watch_file("${description}")
            message(STATUS "ddd_add_component: \"${description}\" does not exist yet, so neither the component it "
                           "may describe nor its kind can be read; the first build to find it there configures "
                           "again, and reads both.")
        endif()
    endforeach()
    set_property(TARGET ${target} APPEND PROPERTY TRANSITIVE_LINK_PROPERTIES DDD_JSON)
    set_property(TARGET ${target} APPEND PROPERTY TRANSITIVE_COMPILE_PROPERTIES DDD_DIRECTORIES)
    _ddd_await_packages()
    if(NOT registered_before)
        _ddd_serve_late_component(${target})
    endif()

    # Remembered so that ddd_generate() can hand the generated interface headers to every component (see
    # PROPAGATE_HEADERS). A target registered twice is listed once.
    set_property(GLOBAL APPEND PROPERTY DDD_COMPONENT_TARGETS ${target})

    # On-demand convenience target (for example `ninja sensor_hub.ddd`) checking this component on its own, before it
    # is integrated into any image. A lone component has no counterpart and no shared vocabulary, so --standalone
    # holds back the checks that need every component of the project - the registry says which ones - and
    # everything else - datatypes, conversions, limits, initial values, bitfields, reserved names - is verified.
    # It runs under the default severity policy: one component may be linked into several images and has no STRICT nor
    # SEVERITY keyword of its own, so there is no image whose policy it could take (the build page says so).
    if(NOT TARGET ${target}.ddd)
        if(NOT DDD_EXECUTABLE)
            message(STATUS "ddd_add_component: not creating the ${target}.ddd check target (the ddd tool was not "
                           "found).")
        else()
            add_custom_target(${target}.ddd
                              COMMENT "Checking the DDD description of ${target}"
                              VERBATIM)
            set_property(TARGET ${target} PROPERTY DDD_CHECK_TARGET ${target}.ddd)
        endif()
    endif()
    _ddd_get_property(check_target TARGET ${target} PROPERTY DDD_CHECK_TARGET)
    if(check_target)
        foreach(description IN LISTS arg_JSON)
            _ddd_absolute_input(description "${CMAKE_CURRENT_SOURCE_DIR}" "ddd_add_component")
            # Only component files are checked on their own; a registered vocabulary file (types, units, sections,
            # constants or rasters) is checked through the image project instead. A target registering only such
            # files keeps its <target>.ddd target as a no-op rather than one that can never pass.
            _ddd_is_component_file(is_component "${description}")
            if(NOT is_component)
                continue()
            endif()
            add_custom_command(TARGET ${check_target} POST_BUILD
                               COMMAND ${DDD_EXECUTABLE} check "${description}" --standalone
                               VERBATIM)
        endforeach()
    endif()
endfunction()

# Writes the project description that ties the collected component descriptions together. The list of components is
# a generator expression - only at generate time is the link graph of the image known - so the file is produced with
# file(GENERATE) rather than being written here. An image without any registered component yields an empty
# "includes" list, which DDD accepts and reports as a project without variables.
function(_ddd_write_project_file output name description components plugins)
    # $<COMMA> keeps the comma of the json separator out of the argument splitting of $<JOIN>.
    set(entries "$<$<BOOL:${components}>:\n      \"$<JOIN:${components},\"$<COMMA>\n      \">\"\n    >")
    # The plugins are known at configure time, so they need no generator expression: a plain json list of strings,
    # in the order the call gave them, which is the order the tool runs their hooks in.
    # A backslash and a quote, which a spec mistyped may hold, are json's own in a string.
    set(plugin_entries "")
    if(plugins)
        string(REPLACE "\\" "\\\\" plugins "${plugins}")
        string(REPLACE "\"" "\\\"" plugins "${plugins}")
        list(JOIN plugins "\", \"" joined)
        set(plugin_entries "\"${joined}\"")
    endif()
    file(GENERATE
         OUTPUT "${output}"
         CONTENT "{
  \"project\": {
    \"name\": \"${name}\",
    \"description\": \"${description}\",
    \"plugins\": [${plugin_entries}],
    \"includes\": [${entries}]
  }
}
")
endfunction()

# Where a path leads, spelled as the tool spells it in the record of a build: with each link on it followed and, on
# Windows, a drive that stands for a directory. CMake follows no such drive, and no link there before its release 4.0.
# Fatal where the tool cannot say: the answer decides whether a file may be written over.
function(_ddd_resolve_as_the_tool variable path)
    set(record "${CMAKE_CURRENT_BINARY_DIR}/ddd-resolved.json")
    execute_process(COMMAND "${DDD_EXECUTABLE}" build-info "${path}" --output "${record}"
                    RESULT_VARIABLE status
                    ERROR_VARIABLE error
                    OUTPUT_QUIET
                    ENCODING UTF-8)
    if(NOT status EQUAL 0)
        message(FATAL_ERROR "ddd_generate: cannot tell where \"${path}\" leads "
                            "using \"${DDD_EXECUTABLE}\" (${status}): ${error}")
    endif()
    file(READ "${record}" recorded)
    file(REMOVE "${record}")
    string(JSON path GET "${recorded}" "project")
    set(${variable} "${path}" PARENT_SCOPE)
endfunction()

# Stops the configure where the collected project description would be written over a file that this module did not
# write. OUTPUT_DIRECTORY may be a directory of the source tree, where <NAME>.ddd.json may be the project somebody wrote
# by hand - given with PROJECT until the keyword was dropped, say - or a registered component: file(GENERATE) replaced
# it without a word, and what it said beside its includes was gone.
#
# A collected description is told by what it holds, since it may be under version control, or left there by another
# build tree, by the image under the name it had before, or by an older release: the "description" that ddd_generate()
# gives it, which has read the same since 0.5.0, and no key that _ddd_write_project_file does not write. A copy of one
# may be somebody's all the same once it was given with PROJECT, which the build record beside it says of it.
function(_ddd_refuse_a_file_in_the_way project_file image)
    # EXISTS is false of a file that cannot be read and of a link that leads nowhere, both of which would be replaced.
    # The glob sees both, but no file of a directory that cannot be listed, nor one whose name differs in case alone, on
    # a disk that does not tell case apart.
    _ddd_literal_pattern(pattern "${project_file}")
    file(GLOB listed "${pattern}")
    if(NOT EXISTS "${project_file}" AND listed STREQUAL "")
        return()
    endif()
    # A directory is not read, which only some systems allow: it is no collected description, nor is what is not read.
    # An empty file holds nothing to lose: a configure that finds the disk full leaves one.
    set(content "")
    if(EXISTS "${project_file}" AND NOT IS_DIRECTORY "${project_file}")
        file(SIZE "${project_file}" size)
        if(size EQUAL 0)
            return()
        endif()
        file(READ "${project_file}" content)
    endif()
    string(JSON description ERROR_VARIABLE unread GET "${content}" "project" "description")
    set(rest "")
    if(description MATCHES "^Collected from the link closure of .+ by ddd_generate\\(\\)$")
        # Each key taken away that the module writes, nothing of a collected description is left.
        set(rest "${content}")
        foreach(key IN ITEMS "name" "description" "plugins" "includes")
            string(JSON rest REMOVE "${rest}" "project" "${key}")
        endforeach()
        string(REGEX REPLACE "[ \t\r\n]" "" rest "${rest}")
    endif()
    set(goes_into "ddd_generate: the project description collected for \"${image}\" goes into \"${project_file}\"")
    if(NOT rest STREQUAL "{\"project\":{}}")
        message(FATAL_ERROR "${goes_into}, and the file there does not read as one that this module collected: "
                            "writing the description would lose it. Name the file with PROJECT if the image is "
                            "generated from it, give the image an OUTPUT_DIRECTORY of its own, or delete the file if "
                            "nobody needs it.")
    endif()
    cmake_path(REPLACE_FILENAME project_file "ddd-build.json" OUTPUT_VARIABLE record)
    if(NOT EXISTS "${record}")
        return()
    endif()
    file(READ "${record}" recorded)
    string(JSON origin ERROR_VARIABLE unread GET "${recorded}" "origin")
    string(JSON recorded_file ERROR_VARIABLE unread GET "${recorded}" "project")
    if(NOT origin STREQUAL "given" OR recorded_file STREQUAL "")
        return()
    endif()
    # The record spells the file as the tool resolved it then, and the call as somebody typed it.
    _ddd_resolve_as_the_tool(recorded_file "${recorded_file}")
    _ddd_resolve_as_the_tool(this_file "${project_file}")
    if(recorded_file STREQUAL this_file)
        message(FATAL_ERROR "${goes_into}, and \"${record}\" says that a build with this OUTPUT_DIRECTORY was given "
                            "that file with PROJECT: writing the description could lose what somebody changed in it. "
                            "Name the file with PROJECT here too, give the image an OUTPUT_DIRECTORY of its own, or, "
                            "if no build with this one is given the file any more, delete \"${record}\".")
    endif()
endfunction()

# Resolves the PLUGINS of a ddd_generate() call: a spec ending in .py is a path, made absolute against the calling
# directory and required to exist, and is also a file the generation depends on; any other spec is a dotted module
# name the tool imports from its environment, passed through as written.
function(_ddd_plugin_specs specs_variable files_variable specs base)
    set(resolved "")
    set(files "")
    foreach(spec IN LISTS specs)
        if(spec MATCHES "\\.py$")
            _ddd_absolute_input(spec "${base}" "ddd_generate")
            list(APPEND files "${spec}")
        endif()
        list(APPEND resolved "${spec}")
    endforeach()
    set(${specs_variable} "${resolved}" PARENT_SCOPE)
    set(${files_variable} "${files}" PARENT_SCOPE)
endfunction()

# The plugins a hand written project description names, read off its "plugins" array, a .py path resolved against the
# directory of the file the way the tool resolves it. Nothing here imports anything: the list only closes the schemas.
function(_ddd_project_plugins variable project_file)
    file(READ "${project_file}" content)
    set(specs "")
    string(JSON count ERROR_VARIABLE error LENGTH "${content}" "project" "plugins")
    if(NOT error AND count GREATER 0)
        cmake_path(GET project_file PARENT_PATH base)
        math(EXPR last "${count} - 1")
        foreach(index RANGE 0 ${last})
            string(JSON spec GET "${content}" "project" "plugins" ${index})
            if(spec MATCHES "\\.py$")
                cmake_path(ABSOLUTE_PATH spec BASE_DIRECTORY "${base}" NORMALIZE)
            endif()
            list(APPEND specs "${spec}")
        endforeach()
    endif()
    set(${variable} "${specs}" PARENT_SCOPE)
endfunction()

# The components a hand written project is made of, by name: read off the files "ddd sources" lists for it, since only
# the tool resolves the includes - their wildcards and sub-projects among them - and each component file then names
# its own. Only a json file is read: the others the listing holds are a plugin's modules, which name no component and
# may be many - every file of a package plugin. A vocabulary names none either. The files are dependencies of the
# configure step already (_ddd_project_sources), so a component renamed in one of them is read again by the configure
# that edit runs, and one that does not parse names nothing until it does.
function(_ddd_project_component_names variable sources)
    set(names "")
    foreach(source IN LISTS sources)
        string(TOLOWER "${source}" spelled)
        if(NOT spelled MATCHES "\\.json$")
            continue()
        endif()
        _ddd_component_name(name "${source}")
        list(APPEND names ${name})
    endforeach()
    set(${variable} "${names}" PARENT_SCOPE)
endfunction()

# Reads each $<$<CONFIG:...>:...> of a link list holding no other expression for the build type the tree is configured
# for, as CMake reads it: its content where CMAKE_BUILD_TYPE is one of the configurations it names, in any case, and
# nothing where it is not. The module takes no multi-config generator, so that build type is the one configuration
# there is. Any other expression is left as it is, to be taken whatever it comes to - one inside such a $<CONFIG:...>
# included, or one around it once that is read, such as a static library's $<LINK_ONLY:...>.
function(_ddd_for_this_configuration variable text)
    string(TOUPPER "${CMAKE_BUILD_TYPE}" build_type)
    while(text MATCHES "\\$<\\$<CONFIG:([^<>]*)>:([^<>]*)>")
        set(expression "${CMAKE_MATCH_0}")
        set(content "${CMAKE_MATCH_2}")
        string(TOUPPER "${CMAKE_MATCH_1}" configurations)
        string(REPLACE "," ";" configurations "${configurations}")
        if(NOT "${build_type}" IN_LIST configurations)
            set(content "")
        endif()
        string(REPLACE "${expression}" "${content}" text "${text}")
    endwhile()
    set(${variable} "${text}" PARENT_SCOPE)
endfunction()

# The targets a link list spells, each by its own name where the list has an alias: an entry is a target's name, a path,
# a flag or an expression, and whatever in it spells a target, a namespaced one included, is one it may link.
function(_ddd_targets_spelled variable links)
    set(targets "")
    string(REGEX MATCHALL "[A-Za-z0-9_.+-]+(::[A-Za-z0-9_.+-]+)*" candidates "${links}")
    foreach(candidate IN LISTS candidates)
        if(TARGET "${candidate}")
            _ddd_get_property(name TARGET "${candidate}" PROPERTY NAME)
            list(APPEND targets "${name}")
        endif()
    endforeach()
    set(${variable} "${targets}" PARENT_SCOPE)
endfunction()

# The components an image links, by name: the image's own registrations and those of every target in its link
# closure - its LINK_LIBRARIES and, from each target found there, that target's INTERFACE_LINK_LIBRARIES, where a static
# library's private links appear as $<LINK_ONLY:...>, and INTERFACE_LINK_LIBRARIES_DIRECT, which whatever links it
# links as if it had named them itself. That is the closure DDD_JSON is collected over, walked here by
# hand because BYPRODUCTS cannot take the generator expression that collects it: CMake evaluates an output before it
# knows any target, and refuses an expression naming one. Nor can an expression in a link list be evaluated here, but
# for a $<CONFIG:...> around names alone, which is read for the build type (_ddd_for_this_configuration), so every
# target any other one names is taken: a header declared and never written costs a generation at every build under
# Ninja, which the build log shows, where a header written and never declared is a reader compiled against the old
# one, with nothing to show for it. Each target is visited once, since two static libraries may link each other.
#
# The targets visited are returned as well. The walk starts from the image and from the targets given after it, if any,
# and keeps every link list it read in the image's DDD_LINKS_READ: a later walk may start from what they name by then.
function(_ddd_linked_component_names names_variable targets_variable image)
    set(visited "")
    set(pending "${image}" ${ARGN})
    set(names "")
    while(NOT "${pending}" STREQUAL "")
        list(POP_FRONT pending target)
        if("${target}" IN_LIST visited)
            continue()
        endif()
        list(APPEND visited "${target}")
        _ddd_get_property(own TARGET "${target}" PROPERTY DDD_COMPONENT_NAMES)
        list(APPEND names ${own})
        if("${target}" STREQUAL "${image}")
            _ddd_get_property(linked TARGET "${target}" PROPERTY LINK_LIBRARIES)
        else()
            _ddd_get_property(linked TARGET "${target}" PROPERTY INTERFACE_LINK_LIBRARIES)
            _ddd_get_property(direct TARGET "${target}" PROPERTY INTERFACE_LINK_LIBRARIES_DIRECT)
            list(APPEND linked "${direct}")
        endif()
        _ddd_for_this_configuration(linked "${linked}")
        set_property(TARGET "${image}" APPEND PROPERTY DDD_LINKS_READ "${linked}")
        _ddd_targets_spelled(spelled "${linked}")
        list(APPEND pending ${spelled})
    endwhile()
    set(${names_variable} "${names}" PARENT_SCOPE)
    set(${targets_variable} "${visited}" PARENT_SCOPE)
endfunction()

# Under a Makefile generator, a rule for each file a stamped step writes and a step of the project's may read by its
# path: the a2l, the dictionary and the files the template names give away. Make knows a file only as the output of a
# rule, and a stamp's files were the output of none: a step depending on one by its path - a copy of the dictionary, a
# delivery's archive of the a2l - had no rule to make it with in a fresh tree, ran before the step under -j, and after
# an edit read what the build before had left. Each rule does nothing and depends on the step's target, so that a step
# depending on the file depends on that target, in the directory calling ddd_generate(), and runs once the step has. A
# rule apiece, because CMake touches every output but the first of one rule once it has run, and ddd_types.h among them
# would compile every component again.
function(_ddd_files_of_a_step files target)
    foreach(file IN LISTS files)
        add_custom_command(OUTPUT "${file}" DEPENDS ${target} COMMENT "" VERBATIM)
    endforeach()
endfunction()

# The generation of an image, added at the end of the directory that called ddd_generate() rather than in the call:
# its byproducts are the files of the {component} templates for every component the image links, and in the collected
# mode the link graph is only whole once the directory is done - an image may well be linked after the call that
# generates it, and a link the walk missed would leave a reader compiled against the old header. Everything else was
# decided by the call and is read off the image's properties. With PROJECT, the components are the project's, which
# the call already asked the tool for.
function(_ddd_add_generation image)
    # The definitions the templates render are C, compiled by <stem>_ddd_globals in this directory, which CMake builds
    # only where C is enabled - in this directory, or in one above it before this one was added - and reads for it
    # once the directory is done, which it is now. A project that enables no C, project(<name> LANGUAGES CXX), stopped
    # at that library, CMake unable to determine its linker language; one enabling C in a sibling directory alone
    # stopped on a variable of CMake's missing. Both named a target of this module's, and not the language.
    if(NOT CMAKE_C_COMPILER_LOADED)
        _ddd_get_property(definition_files TARGET ${image} PROPERTY DDD_DEFINITION_FILES)
        _ddd_get_property(template_directory TARGET ${image} PROPERTY DDD_TEMPLATE_DIRECTORY)
        set(rendered_c "")
        foreach(definition_file IN LISTS definition_files)
            cmake_path(GET definition_file FILENAME rendered)
            list(APPEND rendered_c "${rendered}")
        endforeach()
        list(JOIN rendered_c "\", \"" rendered_c)
        message(FATAL_ERROR "ddd_generate: the templates in \"${template_directory}\" render C - \"${rendered_c}\" - "
                            "the definitions of the image's variables, and C is not enabled in "
                            "\"${CMAKE_CURRENT_SOURCE_DIR}\", where ddd_generate() is called. Enable it there, or in "
                            "a directory above it, before that directory is done: project(<name> LANGUAGES C CXX), "
                            "or enable_language(C).")
    endif()
    _ddd_get_property(outputs TARGET ${image} PROPERTY DDD_GENERATION_OUTPUTS)
    _ddd_get_property(command TARGET ${image} PROPERTY DDD_GENERATION_COMMAND)
    _ddd_get_property(touch TARGET ${image} PROPERTY DDD_GENERATION_TOUCH)
    _ddd_get_property(depends TARGET ${image} PROPERTY DDD_GENERATION_DEPENDS)
    _ddd_get_property(component_files TARGET ${image} PROPERTY DDD_COMPONENT_FILES)
    _ddd_get_property(rendered_by_templates TARGET ${image} PROPERTY DDD_TEMPLATE_OUTPUTS)
    _ddd_linked_component_names(names reached "${image}")
    # Kept for _ddd_refuse_late_links, which tells a target reached too late from one reached in time.
    set_property(TARGET ${image} PROPERTY DDD_REACHED_TARGETS "${reached}")
    get_property(listed TARGET ${image} PROPERTY DDD_PROJECT_COMPONENTS SET)
    if(listed)
        _ddd_get_property(names TARGET ${image} PROPERTY DDD_PROJECT_COMPONENTS)
    endif()
    # A name met twice - two files naming one component, which the generation reports - is one file: ninja refuses to
    # load a build that declares an output twice.
    list(REMOVE_DUPLICATES names)
    # Kept for _ddd_refuse_late_links, which walks the graph again once every directory is done.
    set_property(TARGET ${image} PROPERTY DDD_DECLARED_COMPONENTS "${names}")
    set_property(TARGET ${image} PROPERTY DDD_GENERATION_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
    set(byproducts "")
    foreach(component_file IN LISTS component_files)
        cmake_path(GET component_file PARENT_PATH directory)
        cmake_path(GET component_file FILENAME pattern)
        foreach(name IN LISTS names)
            string(REPLACE "{component}" "${name}" rendered "${pattern}")
            if("${directory}/${rendered}" IN_LIST rendered_by_templates)
                message(FATAL_ERROR "ddd_generate: the component \"${name}\" of \"${image}\" would have "
                                    "\"${pattern}.jinja2\" render \"${rendered}\", which \"${rendered}.jinja2\" "
                                    "renders already: the tool refuses to write a file twice, and a build "
                                    "declaring it twice does not load under Ninja, not even to configure again. "
                                    "Rename the component, or one of the templates.")
            endif()
            list(APPEND byproducts "${directory}/${rendered}")
        endforeach()
    endforeach()
    add_custom_command(OUTPUT ${outputs}
                       BYPRODUCTS ${byproducts}
                       COMMAND ${command}
                       ${touch}
                       DEPENDS ${depends}
                       COMMENT "Generating the data dictionary of ${image}"
                       COMMAND_EXPAND_LISTS
                       VERBATIM)
endfunction()

# The components registered on a target whose headers the generation of an image does not declare. With PROJECT the
# components are the project's, and one that it does not name has no header.
function(_ddd_undeclared_components variable image target)
    set(undeclared "")
    get_property(given TARGET ${image} PROPERTY DDD_PROJECT_COMPONENTS SET)
    if(NOT given)
        _ddd_get_property(declared TARGET ${image} PROPERTY DDD_DECLARED_COMPONENTS)
        _ddd_get_property(names TARGET "${target}" PROPERTY DDD_COMPONENT_NAMES)
        foreach(name IN LISTS names)
            if(NOT "${name}" IN_LIST declared)
                list(APPEND undeclared "${name}")
            endif()
        endforeach()
    endif()
    set(${variable} "${undeclared}" PARENT_SCOPE)
endfunction()

# Has each target that an image reaches say something of every property that several images ask their links for, be it
# nothing. CMake asks one that says nothing whether the property may come through it, settles that once for the whole
# build, and takes a target that it meets again on its way for one with nothing behind it. So where two static libraries
# link each other, an image linking the one could find nothing behind it once another image had asked the other: the
# description of a component was missing in its project, with nothing to show for it. A target that says something
# itself is not asked. What is said here comes to nothing, and stands in no export. One image alone finds what it links
# however CMake settled it, and is left as it is.
function(_ddd_open_the_links)
    _ddd_get_property(images GLOBAL PROPERTY DDD_GENERATED_IMAGES)
    list(LENGTH images count)
    if(count EQUAL 1)
        return()
    endif()
    foreach(target IN LISTS ARGV)
        foreach(property IN ITEMS DDD_JSON DDD_HEADERS_USAGE)
            get_property(says TARGET "${target}" PROPERTY INTERFACE_${property} SET)
            if(NOT says)
                set_property(TARGET "${target}" PROPERTY INTERFACE_${property} "$<BUILD_LOCAL_INTERFACE:$<0:>>")
            endif()
        endforeach()
    endforeach()
endfunction()

# Stops the configure, once the top directory is done, at a component the image links that the generation does not
# declare: one reached only through a link made after the directory calling ddd_generate() was done - from a directory
# processed later, by a call that the top directory defers, or through a library defined later - or registered on a
# target it reached in time only once that directory was done, either of which the walk of _ddd_add_generation could not
# see. The generation cannot be told about it any more: its command belongs to that directory, and BYPRODUCTS cannot be
# added to a command once it exists. Left alone, the build after the component's header changed would compile the
# components reading it against the old one, with nothing to show for it.
function(_ddd_refuse_late_links image)
    _ddd_get_property(reached TARGET ${image} PROPERTY DDD_REACHED_TARGETS)
    _ddd_get_property(directory TARGET ${image} PROPERTY DDD_GENERATION_DIRECTORY)
    _ddd_linked_component_names(ignored visited "${image}")
    _ddd_open_the_links(${visited})
    set(linked_late "")
    set(registered_late "")
    foreach(target IN LISTS visited)
        _ddd_undeclared_components(undeclared "${image}" "${target}")
        if("${target}" IN_LIST reached)
            list(APPEND registered_late ${undeclared})
        else()
            list(APPEND linked_late ${undeclared})
        endif()
    endforeach()
    set(refusals "")
    if(NOT "${linked_late}" STREQUAL "")
        list(REMOVE_DUPLICATES linked_late)
        list(SORT linked_late)
        list(JOIN linked_late "\", \"" spelled)
        string(APPEND refusals
               "ddd_generate: \"${image}\" reaches the component(s) \"${spelled}\" through a link made, or a library "
               "defined, after \"${directory}\" - where ddd_generate() is called - was done. Their headers are not "
               "declared as outputs of the generation, so the build after one of them changed would compile the "
               "components reading it against the old one. Link the image's components, and define every library "
               "on the way to them, before that directory is done - or define the image and call ddd_generate() where "
               "they are. A link "
               "behind a generator expression is taken whatever the expression comes to, the names being read when "
               "the build is configured, before CMake evaluates any; one behind $<CONFIG:...> alone is read for the "
               "CMAKE_BUILD_TYPE configured.\n")
    endif()
    if(NOT "${registered_late}" STREQUAL "")
        list(REMOVE_DUPLICATES registered_late)
        list(SORT registered_late)
        list(JOIN registered_late "\", \"" spelled)
        string(APPEND refusals
               "ddd_generate: the component(s) \"${spelled}\" of \"${image}\" were registered after \"${directory}\" "
               "- where ddd_generate() is called - was done, on targets the image links in time. Their headers are "
               "not declared as outputs of the generation, so the build after one of them changed would compile the "
               "components reading it against the old one. Register the image's components before that directory "
               "is done.\n")
    endif()
    if(NOT "${refusals}" STREQUAL "")
        message(FATAL_ERROR "${refusals}")
    endif()
endfunction()

# Which of the include directories that the headers carry are searched after all others: those of a package, as CMake
# has it for whatever links the package.
#
# Where a vendor's package brings a default of a header and the project has a header of that name, a component that
# links the package finds the project's: CMake has it search the directories of a package last, as system ones. The
# headers link none of the targets whose directories they read, and carried them in the order in which the components
# were registered. So the definition file, and each component that does not link the package, found whichever came
# first. A structure sized by a value of that header got less storage than the components write, with nothing to show
# for it.
#
# The headers list these directories last, and that is all they do: nothing is told that one is a system directory. A
# component that is told so searches those of the packages that it links itself before those of the others from then
# on, and two packages may have a header of one name as well. The order among the directories of packages stays what it
# was, and so does the one among all others.
#
# It is all of them or none. Where one target of the build takes a directory for a plain one and another for a system
# one, the sources of the one are compiled with the vendor's header, and those of the other with the project's; and
# with that directory left where it is and the others moved, two of one package would change places. So where the
# module finds such a target, or cannot tell, every directory stays where it was, and the configure says why.

# Has the order settled once the top directory is done, and the packages noted of the directory that is read now and
# of those above it, when each is done: a package that is not GLOBAL is known in the directory that imports it and
# below, and nowhere else. Deferred, and deferred once more: a project may say what a target is after the call that
# uses it, or in a call that it defers. The order is deferred once more than that, for it follows
# _ddd_hand_late_headers, which says what of the components registered late is compiled against the headers.
function(_ddd_await_packages)
    # A component takes CMake 3.30, and so may all that follows: ddd_generate() takes an older one, given a PROJECT.
    if(CMAKE_VERSION VERSION_LESS 3.30)
        return()
    endif()
    get_property(is_awaited GLOBAL PROPERTY DDD_ORDER_AWAITED)
    if(NOT is_awaited)
        set_property(GLOBAL PROPERTY DDD_ORDER_AWAITED TRUE)
        # The packages of the top directory are known when the order is settled.
        set_property(DIRECTORY "${CMAKE_SOURCE_DIR}" PROPERTY DDD_PACKAGES_AWAITED TRUE)
        set_property(GLOBAL APPEND PROPERTY DDD_DIRECTORIES_AWAITED "${CMAKE_BINARY_DIR}")
        define_property(DIRECTORY PROPERTY DDD_IS_ABOVE INHERITED)
        cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL cmake_language DEFER CALL cmake_language DEFER
                       CALL _ddd_settle_the_order)
    endif()
    set(directory "${CMAKE_CURRENT_BINARY_DIR}")
    while(TRUE)
        get_property(is_awaited DIRECTORY "${directory}" PROPERTY DDD_PACKAGES_AWAITED)
        if(is_awaited)
            return()
        endif()
        set_property(DIRECTORY "${directory}" PROPERTY DDD_PACKAGES_AWAITED TRUE)
        set_property(GLOBAL APPEND PROPERTY DDD_DIRECTORIES_AWAITED "${directory}")
        cmake_language(DEFER DIRECTORY "${directory}" CALL cmake_language DEFER CALL _ddd_note_packages)
        # CMake names the one above by its source directory. Where that was added twice, this finds the first of the
        # two, which may be done, and then no call can be deferred there. So it is asked whether it is above this one:
        # what is said of it is inherited here. If it is not, nothing leads to the one that is.
        _ddd_get_property(above DIRECTORY "${directory}" PROPERTY PARENT_DIRECTORY)
        set_property(DIRECTORY "${above}" PROPERTY DDD_IS_ABOVE TRUE)
        get_property(is_above DIRECTORY PROPERTY DDD_IS_ABOVE)
        set_property(DIRECTORY "${above}" PROPERTY DDD_IS_ABOVE)
        if(NOT is_above)
            return()
        endif()
        _ddd_get_property(directory DIRECTORY "${above}" PROPERTY BINARY_DIR)
    endwhile()
endfunction()

# Notes the packages that no directory knows but the one that is done and those below it.
function(_ddd_note_packages)
    _ddd_get_property(packages DIRECTORY PROPERTY IMPORTED_TARGETS)
    foreach(package IN LISTS packages)
        _ddd_get_property(known_everywhere TARGET "${package}" PROPERTY IMPORTED_GLOBAL)
        if(NOT known_everywhere)
            _ddd_note_target("${package}")
        endif()
    endforeach()
endfunction()

# Notes, by its name, what a target says that bears on the order: which targets it links, which directories are plain
# ones by it and which are system ones, and what keeps them all where they are.
function(_ddd_note_target target)
    foreach(property IN ITEMS BINARY_DIR DDD_IMAGE INTERFACE_SYSTEM_INCLUDE_DIRECTORIES)
        get_property(its_${property} TARGET "${target}" PROPERTY ${property})
    endforeach()
    _ddd_read_links(links names interface "${target}")
    if("${its_DDD_IMAGE}" STREQUAL "")
        _ddd_note_directories("${target}" "${links}")
    else()
        # What the headers of an image carry is the question here, and not what they say, but for this: the project may
        # have them make system directories of what they carry.
        _ddd_read_directories(system "${its_INTERFACE_SYSTEM_INCLUDE_DIRECTORIES}")
        set_property(GLOBAL APPEND PROPERTY "DDD_SYSTEM_BY_${target}" ${system})
        if("?" IN_LIST system)
            set_property(GLOBAL APPEND PROPERTY "DDD_HINDRANCES_BY_${target}" "\"${target}\" states its include \
directories or its links in a way that cannot be read here")
        endif()
    endif()

    # The targets that it links, those whose objects are among its sources, and itself: by the name that it gives,
    # where nothing of that name is known yet. Those that it hands on to whatever links it are told apart, which are
    # none that it links for itself alone.
    string(REPLACE "$<LINK_ONLY:" "$<0:" handed "${interface}")
    _ddd_read_names(handed "${handed}")
    set_property(GLOBAL APPEND PROPERTY "DDD_LINKED_BY_${target}" "${target}")

    # In another directory than the one that is read now, a name may be that of a package which that directory alone
    # knows. In this one it is that of nothing if no target has it: an optional package that the build does not have.
    set(known_here FALSE)
    if("${its_BINARY_DIR}" STREQUAL "${CMAKE_CURRENT_BINARY_DIR}" AND NOT "${links}" MATCHES "::@")
        set(known_here TRUE)
    endif()
    get_property(is_out_of_sight GLOBAL PROPERTY DDD_PACKAGES_OUT_OF_SIGHT)
    foreach(name IN LISTS names)
        set(relations LINKED)
        if("${name}" IN_LIST handed)
            list(APPEND relations HANDED)
        endif()
        get_property(is_noted GLOBAL PROPERTY "DDD_LINKED_BY_${name}" SET)
        if(TARGET "${name}" AND (known_here OR NOT "${name}" IN_LIST is_out_of_sight))
            _ddd_get_property(name TARGET "${name}" PROPERTY NAME)
        elseif(NOT known_here AND ("${name}" IN_LIST is_out_of_sight OR ("${name}" MATCHES "::" AND NOT is_noted)))
            set_property(GLOBAL APPEND PROPERTY "DDD_SYSTEM_BY_${name}" "?")
            set_property(GLOBAL APPEND PROPERTY "DDD_HINDRANCES_BY_${target}" "\"${target}\" names \"${name}\" in \
its links, and the top directory does not know it (import it GLOBAL)")
        endif()
        foreach(relation IN LISTS relations)
            set_property(GLOBAL APPEND PROPERTY "DDD_${relation}_BY_${target}" "${name}")
        endforeach()
        set_property(GLOBAL APPEND PROPERTY "DDD_SERVED_BY_${name}" "${target}")
    endforeach()
endfunction()

# What a target links, without the options of the linker, and the names of what that may be, those among them whose
# objects are among its sources. And, as it stands, what of that is for whatever links the target.
function(_ddd_read_links links names interface target)
    foreach(property IN ITEMS TYPE IMPORTED IMPORTED_CONFIGURATIONS ENABLE_EXPORTS LINK_LIBRARIES
                              INTERFACE_LINK_LIBRARIES INTERFACE_LINK_LIBRARIES_DIRECT
                              IMPORTED_LINK_INTERFACE_LIBRARIES SOURCES INTERFACE_SOURCES)
        get_property(its_${property} TARGET "${target}" PROPERTY ${property})
    endforeach()
    set(its_interface "${its_INTERFACE_LINK_LIBRARIES}")
    if(its_IMPORTED AND "${its_interface}" STREQUAL "" AND NOT "${its_TYPE}" STREQUAL "INTERFACE_LIBRARY")
        # CMake goes by an older property then, which has one more for each configuration, and one for a build without a
        # build type. Any of these may stand for the build type.
        set(its_interface "${its_IMPORTED_LINK_INTERFACE_LIBRARIES}")
        get_directory_property(build_type DEFINITION CMAKE_BUILD_TYPE)
        string(TOUPPER "MAP_IMPORTED_CONFIG_${build_type}" property)
        get_property(its_map TARGET "${target}" PROPERTY "${property}")
        foreach(configuration IN LISTS build_type its_map its_IMPORTED_CONFIGURATIONS ITEMS NOCONFIG)
            string(TOUPPER "IMPORTED_LINK_INTERFACE_LIBRARIES_${configuration}" property)
            get_property(its_older TARGET "${target}" PROPERTY "${property}")
            string(APPEND its_interface ";${its_older}")
        endforeach()
    endif()
    set(text ";${its_LINK_LIBRARIES};${its_interface};${its_INTERFACE_LINK_LIBRARIES_DIRECT}")
    # Nothing may link a program that exports none of its symbols, but for one that is imported.
    if("${its_TYPE}" STREQUAL "EXECUTABLE" AND NOT its_IMPORTED AND NOT "${its_ENABLE_EXPORTS}")
        set(its_interface "")
    endif()
    # An option is no target's name, and may hold any expression. It ends where the expression does in which it is: at a
    # ">" that it did not open.
    set(content "[^<>]*(\\$<[^<>]*(\\$<[^<>]*>[^<>]*)*>[^<>]*)*")
    string(REGEX REPLACE "([;:])-([^;<>$]+|\\$<${content}>|\\$)*" "\\1" text "${text}")
    string(REGEX MATCHALL "\\$<TARGET_OBJECTS:[^<>]+>" objects "${its_SOURCES};${its_INTERFACE_SOURCES}")
    _ddd_read_names(named "${text};${objects}")
    set(${links} "${text}" PARENT_SCOPE)
    set(${names} "${named}" PARENT_SCOPE)
    set(${interface} "${its_interface}" PARENT_SCOPE)
endfunction()

# What the text of a link list names that may be a target. The directories in the path of an archive are none.
function(_ddd_read_names variable text)
    _ddd_read_expressions(text "${text}")
    string(REGEX REPLACE "[^;,]*[/\\\\][^;,]*" "" text "${text}")
    string(REGEX MATCHALL "[A-Za-z0-9_.+-]+(::[A-Za-z0-9_.+-]+)*" names "${text}")
    set(${variable} "${names}" PARENT_SCOPE)
endfunction()

# Notes which directories are plain ones by a target and which are system ones, and what keeps them all where they are.
#
# And has the target say it for the headers (_ddd_put_in_order), as INTERFACE_DDD_DIRECTORIES: which directories it
# publishes, in the words in which it does, and once more the system ones, between two characters that are in no path.
# CMake collects that along the links as it collects the directories. Something is said where there is none, too: see
# _ddd_open_the_links.
function(_ddd_note_directories target links)
    foreach(property IN ITEMS TYPE IMPORTED SYSTEM IMPORTED_NO_SYSTEM NO_SYSTEM_FROM_IMPORTED SOURCE_DIR BINARY_DIR
                              INCLUDE_DIRECTORIES INTERFACE_SYSTEM_INCLUDE_DIRECTORIES)
        get_property(its_${property} TARGET "${target}" PROPERTY ${property})
    endforeach()
    if(its_IMPORTED AND "${its_IMPORTED_NO_SYSTEM}")
        set(its_SYSTEM FALSE)
    endif()
    set(hindrances "")

    # To whatever links the target, all that it publishes are system ones, or those that it states with SYSTEM. A
    # library may state all of them so by an expression that names itself: with those of what it links, if it does.
    _ddd_published_directories(its_directories "${target}")
    set(last "${its_INTERFACE_SYSTEM_INCLUDE_DIRECTORIES}")
    if("${links}" MATCHES "^;*$")
        string(REPLACE "$<TARGET_PROPERTY:${target},INTERFACE_INCLUDE_DIRECTORIES>" "${its_directories}"
               last "${last}")
    endif()
    _ddd_read_expressions(published "${its_directories}")
    _ddd_read_expressions(stated "${last}")
    if("${its_SYSTEM}")
        set(last "${its_directories}")
        list(APPEND stated ${published})
    endif()
    list(REMOVE_ITEM published "" ${stated})
    _ddd_read_directories(plain "${published}")
    _ddd_read_directories(system "${stated}")
    set(brought "")
    list(APPEND brought ${plain} ${system})
    set(missing "")
    foreach(directory IN LISTS brought)
        if(NOT "${directory}" MATCHES "^[?]$|[<>]" AND NOT EXISTS "${directory}")
            list(APPEND missing "${directory}")
        endif()
    endforeach()
    set(said "${its_directories}")
    _ddd_say_which_are_system_ones(said "${last}")
    set_property(TARGET "${target}" PROPERTY INTERFACE_DDD_DIRECTORIES "$<BUILD_LOCAL_INTERFACE:${said}>")

    # Its own sources search what it states for them. No property tells what of that is stated with SYSTEM, so what it
    # publishes as system ones may be either to them. That is left alone in a library, a vendor's above all, and not in
    # a component, whose sources read what is generated.
    get_property(component TARGET "${target}" PROPERTY DDD_OWN_JSON SET)
    set_property(GLOBAL PROPERTY "DDD_TYPE_OF_${target}" "${its_TYPE}")
    if(NOT its_IMPORTED AND NOT its_TYPE STREQUAL "INTERFACE_LIBRARY" AND (component OR NOT "${its_SYSTEM}"))
        get_directory_property(adds DIRECTORY "${its_BINARY_DIR}" DEFINITION CMAKE_INCLUDE_CURRENT_DIR)
        if(adds)
            list(APPEND its_INCLUDE_DIRECTORIES "${its_BINARY_DIR}" "${its_SOURCE_DIR}")
        endif()
        _ddd_read_directories(searched "${its_INCLUDE_DIRECTORIES}")
        set(own "${searched}")
        list(REMOVE_ITEM own "" ${system})
        if(component AND NOT "${own}" STREQUAL "${searched}")
            list(APPEND hindrances
                 "\"${target}\" is compiled with an include directory that it publishes as a system one")
        endif()
        list(APPEND plain ${own})
        if("${its_NO_SYSTEM_FROM_IMPORTED}")
            list(APPEND hindrances "\"${target}\" has NO_SYSTEM_FROM_IMPORTED")
        endif()
    endif()

    # What cannot be read is an expression that is not known here, or one that asks which target reads it.
    _ddd_read_expressions(linked "${links}")
    if("?" IN_LIST plain OR "?" IN_LIST system OR "${linked}" MATCHES "\\$<"
       OR "${links};${its_directories}" MATCHES "\\$<TARGET_PROPERTY:[^,<>]*>")
        list(APPEND hindrances
             "\"${target}\" states its include directories or its links in a way that cannot be read here")
    endif()
    list(REMOVE_ITEM plain "?")
    set_property(GLOBAL APPEND PROPERTY "DDD_BROUGHT_BY_${target}" ${brought})
    set_property(GLOBAL APPEND PROPERTY "DDD_PLAIN_BY_${target}" ${plain})
    set_property(GLOBAL APPEND PROPERTY "DDD_SYSTEM_BY_${target}" ${system})
    set_property(GLOBAL APPEND PROPERTY "DDD_MISSING_BY_${target}" ${missing})
    set_property(GLOBAL APPEND PROPERTY "DDD_HINDRANCES_BY_${target}" ${hindrances})
    if(its_IMPORTED)
        set_property(GLOBAL APPEND PROPERTY DDD_IMPORTED "${target}")
    endif()
endfunction()

# Adds to the directories in <variable> those of them that are system ones, between the two characters that say so.
function(_ddd_say_which_are_system_ones variable system)
    if(NOT "${system}" STREQUAL "")
        string(ASCII 28 begin)
        string(ASCII 29 end)
        list(APPEND ${variable} "${begin}" "${system}" "${end}")
        set(${variable} "${${variable}}" PARENT_SCOPE)
    endif()
endfunction()

# The include directories that a target publishes, in the words in which it does, and the two that CMake adds for a
# variable of the target's directory: those show in no property yet. It adds them to no library of objects, to no custom
# target, and to no program that exports none of its symbols.
function(_ddd_published_directories variable target)
    foreach(property IN ITEMS TYPE IMPORTED ENABLE_EXPORTS SOURCE_DIR BINARY_DIR INTERFACE_INCLUDE_DIRECTORIES)
        get_property(its_${property} TARGET "${target}" PROPERTY ${property})
    endforeach()
    if(NOT its_IMPORTED AND NOT its_TYPE MATCHES "^(OBJECT_LIBRARY|UTILITY)$"
       AND ("${its_ENABLE_EXPORTS}" OR NOT its_TYPE STREQUAL "EXECUTABLE"))
        get_directory_property(adds DIRECTORY "${its_BINARY_DIR}" DEFINITION CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE)
        if(adds)
            list(APPEND its_INTERFACE_INCLUDE_DIRECTORIES "${its_BINARY_DIR}" "${its_SOURCE_DIR}")
        endif()
    endif()
    set(${variable} "${its_INTERFACE_INCLUDE_DIRECTORIES}" PARENT_SCOPE)
endfunction()

# The text of a property as CMake reads it, without the expressions that pass on what they hold, and without what a
# condition leaves out that is known by now (_ddd_read_condition). Any other condition counts as met: whatever it comes
# to, each target and each directory that may come out counts. An expression that is left cannot be read before CMake
# evaluates it.
function(_ddd_read_expressions variable text)
    if("${text}" MATCHES "\\$<")
        get_directory_property(build_type DEFINITION CMAKE_BUILD_TYPE)
        string(REPLACE "$<INSTALL_INTERFACE:" "$<0:" text "${text}")
        string(REPLACE "$<CONFIG>" "${build_type}" text "${text}")
        string(REPLACE "$<SEMICOLON>" ";" text "${text}")
        # What an expression holds that itself holds others, of one level.
        set(content "[^<>]*(\\$<[^<>]*>[^<>]*)*")
        # A condition is one by its place, whatever its name: an expression that another begins with, or that one of
        # these is given. The innermost is read first, and nothing is known of one that holds what is none.
        set(place "\\$<((AND|OR):([01?],)*|(NOT|BOOL|IF):)?")
        while("${text}" MATCHES "${place}\\$<${content}>")
            string(REGEX MATCH "(${place})(\\$<[^<>]*>)" expression "${text}")
            if("${expression}" STREQUAL "")
                string(REGEX MATCH "(${place})(\\$<${content}>)" expression "${text}")
            endif()
            set(before "${CMAKE_MATCH_1}")
            _ddd_read_condition(met "${CMAKE_MATCH_6}")
            string(REPLACE "${expression}" "${before}${met}" text "${text}")
        endwhile()
        string(REGEX REPLACE "\\$<0:${content}>" "" text "${text}")
        set(passing "0|1|[?]|IF|BUILD_INTERFACE|BUILD_LOCAL_INTERFACE|LINK_ONLY|COMPILE_ONLY|LINK_LIBRARY|LINK_GROUP")
        string(APPEND passing "|TARGET_NAME|TARGET_NAME_IF_EXISTS|TARGET_OBJECTS|TARGET_FILE|TARGET_LINKER_FILE")
        set(text ";${text};")
        while("${text}" MATCHES "([;:,])\\$<((${passing}):[^<>]*)>([;,>])")
            # To match sets these anew, and leaves one unset that is empty.
            set(expression "${CMAKE_MATCH_0}")
            set(before "${CMAKE_MATCH_1}")
            set(held "${CMAKE_MATCH_2}")
            set(after "${CMAKE_MATCH_4}")
            if("${held}" MATCHES "^IF:[?]")
                string(REPLACE "," ";" held "${held}")
            endif()
            # All of it at once: a "^" may match again behind what was replaced (CMP0186). And each form for itself:
            # before CMake 4.1 it is an error to name a part that a match leaves out.
            if("${held}" MATCHES "^0:")
                set(held "")
            elseif("${held}" MATCHES "^IF:0,")
                string(REGEX REPLACE "^IF:0,[^,]*,(.*)$" "\\1" held "${held}")
            elseif("${held}" MATCHES "^IF:1,")
                string(REGEX REPLACE "^IF:1,([^,]*),.*$" "\\1" held "${held}")
            else()
                string(REGEX REPLACE "^[^:]*:(.*)$" "\\1" held "${held}")
            endif()
            string(REPLACE "${expression}" "${before}${held}${after}" text "${text}")
        endwhile()
    endif()
    set(${variable} "${text}" PARENT_SCOPE)
endfunction()

# What a condition comes to: 0 or 1 where that is known while CMake configures, which are an option of the project, the
# system that the build is for and the compiler, and "?" where it is not. The build type is not known either: each
# directory may set its own, and an imported target may have another stand for it.
function(_ddd_read_condition variable condition)
    set(met "?")
    set(off "0|[Nn][Oo]?|[Oo][Ff][Ff]|[Ff][Aa][Ll][Ss][Ee]|[Ii][Gg][Nn][Oo][Rr][Ee]|(.*-)?NOTFOUND")
    if("${condition}" MATCHES "^\\$<(BOOL:(${off})?|NOT:1|AND:(.*,)?0(,.*)?|OR:0(,0)*)>$")
        set(met 0)
    elseif("${condition}" MATCHES "^\\$<(BOOL:[^?<>]*|NOT:0|AND:1(,1)*|OR:(.*,)?1(,.*)?)>$")
        set(met 1)
    elseif("${condition}" MATCHES "^\\$<(PLATFORM|C_COMPILER|CXX_COMPILER)_ID:[^<>]*>$")
        set(id "CMAKE_${CMAKE_MATCH_1}_ID")
        set(CMAKE_PLATFORM_ID "${CMAKE_SYSTEM_NAME}")
        string(REGEX REPLACE "^[^:]*:|>$" "" any_of "${condition}")
        string(REPLACE "," ";" any_of "${any_of}")
        # Nothing is known of a language that this directory does not enable: another may.
        if(DEFINED "${id}")
            set(met 0)
            if("${${id}}" IN_LIST any_of)
                set(met 1)
            endif()
        endif()
    endif()
    set(${variable} "${met}" PARENT_SCOPE)
endfunction()

# The directories that a text names, each by where it is, in the order of the text, and "?" as well where it cannot be
# read. What the compiler searches in any case is left out, as CMake names it to none.
function(_ddd_read_directories variable text)
    set(directories "")
    _ddd_read_expressions(text "${text}")
    # A ">" that ends no expression would end the one in which the target says it.
    if("${text}" MATCHES "[<>]")
        set(directories "?")
    endif()
    cmake_policy(PUSH)
    # A link before a ".." leads where the link does, as it does for the compiler.
    cmake_policy(SET CMP0152 NEW)
    foreach(directory IN LISTS text)
        if(IS_ABSOLUTE "${directory}")
            # CMake warns of a path that leads nowhere: one that a step of the build creates does until then. On Windows
            # it follows no link before its release 4.0, and in none a drive that stands for a directory.
            if(EXISTS "${directory}")
                file(REAL_PATH "${directory}" directory)
            else()
                get_filename_component(directory "${directory}" ABSOLUTE)
            endif()
            list(APPEND directories "${directory}")
        endif()
    endforeach()
    cmake_policy(POP)
    # Which are none known here where another directory enables C, and this one does not.
    get_directory_property(implicit DEFINITION CMAKE_C_IMPLICIT_INCLUDE_DIRECTORIES)
    list(REMOVE_ITEM directories "" ${implicit})
    set(${variable} "${directories}" PARENT_SCOPE)
endfunction()

# The targets that the given ones reach, themselves among them: along the links of each (LINKED), along those that each
# hands on to whatever links it (HANDED), or against them, to what links it (SERVED). Each is noted first if asked for.
function(_ddd_follow_the_links variable noting relation)
    set(reached "")
    set(pending "${ARGN}")
    while(NOT "${pending}" STREQUAL "")
        set(further "")
        foreach(target IN LISTS pending)
            if(TARGET "${target}")
                _ddd_get_property(target TARGET "${target}" PROPERTY NAME)
            endif()
            if(NOT DEFINED "is_passed_${target}")
                set("is_passed_${target}" TRUE)
                list(APPEND reached "${target}")
                if(noting AND TARGET "${target}")
                    _ddd_note_target("${target}")
                endif()
                get_property(its_links GLOBAL PROPERTY "DDD_${relation}_BY_${target}")
                list(APPEND further ${its_links})
            endif()
        endforeach()
        set(pending "${further}")
    endwhile()
    set(${variable} "${reached}" PARENT_SCOPE)
endfunction()

# Goes through every directory of the build. Notes by each target, and by each package that is known here, which of them
# link it (SERVED), and sets <packages> to these packages. Notes which are out of sight: those that one directory alone
# knows, and that calls nothing of this module, nor does one below it (_ddd_note_packages). Sets <variable> to what is
# said of those that a further copy of a source directory imports.
#
# CMake names the directories below another by their sources, and finds by a source the first directory that it was
# added as. One that calls the module is noted by where it is built, and asked for itself. Any other that is added
# again is taken for the first, but for its packages, which may be others: nothing is known of these, unless the first
# is the top directory, where each of them is known. A directory is gone into once more at most, since one may be added
# below itself, and is among those below it then.
function(_ddd_walk_the_directories variable packages)
    set(hindrances "")
    set(known "")
    set(out_of_sight "")
    set(walked "")
    set(walked_again "")
    _ddd_get_property(awaited GLOBAL PROPERTY DDD_DIRECTORIES_AWAITED)
    foreach(directory IN LISTS awaited)
        _ddd_get_property(source DIRECTORY "${directory}" PROPERTY SOURCE_DIR)
        list(APPEND "awaited_${source}" "${directory}")
    endforeach()
    set(sources "${CMAKE_SOURCE_DIR}")
    while(NOT "${sources}" STREQUAL "")
        list(POP_FRONT sources source)
        list(LENGTH "awaited_${source}" calls)
        if(calls)
            list(POP_FRONT "awaited_${source}" directory)
        else()
            _ddd_get_property(directory DIRECTORY "${source}" PROPERTY BINARY_DIR)
        endif()
        if("${directory}" IN_LIST walked_again)
            continue()
        elseif("${directory}" IN_LIST walked)
            list(APPEND walked_again "${directory}")
        endif()
        _ddd_get_property(below DIRECTORY "${directory}" PROPERTY SUBDIRECTORIES)
        list(APPEND sources ${below})
        _ddd_get_property(targets DIRECTORY "${directory}" PROPERTY BUILDSYSTEM_TARGETS)
        _ddd_get_property(imported DIRECTORY "${directory}" PROPERTY IMPORTED_TARGETS)
        foreach(package IN LISTS imported)
            set(known_everywhere FALSE)
            if(TARGET "${package}")
                list(APPEND known "${package}")
                list(APPEND targets "${package}")
                _ddd_get_property(known_everywhere TARGET "${package}" PROPERTY IMPORTED_GLOBAL)
            endif()
            if(calls OR known_everywhere OR "${source}" STREQUAL "${CMAKE_SOURCE_DIR}")
                continue()
            elseif("${directory}" IN_LIST walked)
                list(APPEND hindrances "\"${source}\" is added more than once, and imports what the top directory does \
not know (import it GLOBAL)")
            else()
                list(APPEND out_of_sight "${package}")
            endif()
        endforeach()
        foreach(target IN LISTS targets)
            _ddd_read_links(links names interface "${target}")
            foreach(name IN LISTS names)
                if(TARGET "${name}")
                    _ddd_get_property(name TARGET "${name}" PROPERTY NAME)
                endif()
                set_property(GLOBAL APPEND PROPERTY "DDD_SERVED_BY_${name}" "${target}")
            endforeach()
        endforeach()
        list(APPEND walked "${directory}")
    endwhile()
    set_property(GLOBAL PROPERTY DDD_PACKAGES_OUT_OF_SIGHT "${out_of_sight}")
    set(${variable} "${hindrances}" PARENT_SCOPE)
    set(${packages} "${known}" PARENT_SCOPE)
endfunction()

# What keeps every directory where it is, as far as the targets say it: see above. Sets <found> to whether any of a
# package is among those that the components bring at all.
function(_ddd_hindrances variable found)
    _ddd_walk_the_directories(hindrances packages)
    _ddd_get_property(images GLOBAL PROPERTY DDD_GENERATED_IMAGES)
    _ddd_get_property(registered GLOBAL PROPERTY DDD_COMPONENT_TARGETS)
    # The programs with what is generated for an image in them have to find what that finds, whatever brings it to them:
    # a unit test with a main() of its own, by a library that it links say.
    set(definitions "")
    set(headers "")
    foreach(image IN LISTS images)
        _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
        list(APPEND definitions ${stem}_ddd_globals)
        list(APPEND headers ${stem}_ddd_headers)
    endforeach()
    _ddd_follow_the_links(programs FALSE SERVED ${definitions})
    _ddd_follow_the_links(all TRUE LINKED ${registered} ${images} ${programs})
    _ddd_follow_the_links(carried FALSE HANDED ${registered})
    foreach(target IN LISTS all)
        get_property(its_own GLOBAL PROPERTY "DDD_HINDRANCES_BY_${target}")
        list(APPEND hindrances ${its_own})
        foreach(kind IN ITEMS PLAIN SYSTEM)
            get_property(its_directories GLOBAL PROPERTY "DDD_${kind}_BY_${target}")
            foreach(directory IN LISTS its_directories)
                string(TOLOWER "${directory}" directory)
                set("${kind}_${directory}" "${target}")
            endforeach()
        endforeach()
    endforeach()
    set(any FALSE)
    set(missing "")
    foreach(target IN LISTS carried)
        get_property(its_missing GLOBAL PROPERTY "DDD_MISSING_BY_${target}")
        list(APPEND missing ${its_missing})
        # A component of headers alone hands on what the project has these say, and that brings no package.
        get_property(its_system GLOBAL PROPERTY "DDD_SYSTEM_BY_${target}")
        if(NOT "${its_system}" STREQUAL "" AND NOT "${target}" IN_LIST headers)
            set(any TRUE)
        endif()
        get_property(its_directories GLOBAL PROPERTY "DDD_BROUGHT_BY_${target}")
        foreach(directory IN LISTS its_directories)
            string(TOLOWER "${directory}" key)
            if(DEFINED "PLAIN_${key}" AND DEFINED "SYSTEM_${key}")
                list(APPEND hindrances "\"${directory}\" is a system include directory by \"${SYSTEM_${key}}\", and \
\"${PLAIN_${key}}\" has it among its own")
            endif()
        endforeach()
    endforeach()

    # What the project has the headers of an image list is a plain directory to whatever reads them, unless they say of
    # it that it is a system one.
    foreach(image IN LISTS images)
        _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
        _ddd_stated_directories(first behind ${image})
        get_property(its_system GLOBAL PROPERTY "DDD_SYSTEM_BY_${stem}_ddd_headers")
        list(REMOVE_ITEM first "" ${its_system})
        list(REMOVE_ITEM behind "" ${its_system})
        foreach(directory IN LISTS first behind)
            string(TOLOWER "${directory}" key)
            if("${directory}" STREQUAL "?")
                list(APPEND hindrances "\"${stem}_ddd_headers\" states its include directories or its links in a way \
that cannot be read here")
            elseif(DEFINED "SYSTEM_${key}")
                list(APPEND hindrances "\"${directory}\" is a system include directory by \"${SYSTEM_${key}}\", and \
\"${stem}_ddd_headers\" has it among its own")
            endif()
        endforeach()
    endforeach()

    # CMake stops where an imported target brings a directory that does not exist, unless what reads it has it by a
    # target that it links before that one. The headers in order name each once more, and an imported target may hand
    # them on, by itself or by a component of headers alone, which hands them on too: it would have CMake stop where it
    # did not, whatever links it.
    if(any AND NOT "${missing}" STREQUAL "")
        _ddd_follow_the_links(ignored TRUE HANDED ${packages})
        _ddd_get_property(imported GLOBAL PROPERTY DDD_IMPORTED)
        list(REMOVE_DUPLICATES imported)
        foreach(target IN LISTS imported)
            get_property(is_linked GLOBAL PROPERTY "DDD_SERVED_BY_${target}" SET)
            _ddd_images_behind(its_images HANDED "${target}")
            if(is_linked AND NOT "${its_images}" STREQUAL "")
                foreach(directory IN LISTS missing)
                    list(APPEND hindrances "\"${directory}\" does not exist, and \"${target}\", which is imported, \
hands the headers on")
                endforeach()
            endif()
        endforeach()
    endif()
    set(${variable} "${hindrances}" PARENT_SCOPE)
    set(${found} "${any}" PARENT_SCOPE)
endfunction()

# The images whose headers the given targets reach, as _ddd_follow_the_links does.
function(_ddd_images_behind variable relation)
    _ddd_follow_the_links(reached FALSE ${relation} ${ARGN})
    set(images "")
    foreach(target IN LISTS reached)
        if(TARGET "${target}")
            get_property(its_image TARGET "${target}" PROPERTY DDD_IMAGE)
            list(APPEND images ${its_image})
        endif()
    endforeach()
    set(${variable} "${images}" PARENT_SCOPE)
endfunction()

# What the headers of an image list up to their own directory, that of the generated headers, or up to the last of it
# where the project states it once more before the module does. It stays there, whatever package has that for one of its
# own, and so does what the project has put before it. That is nothing where the project has taken their directory away.
function(_ddd_list_up_to_the_output variable headers)
    _ddd_get_property(output TARGET ${headers} PROPERTY DDD_OUTPUT)
    get_property(its_directories TARGET ${headers} PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
    _ddd_read_directories(output "${output}")
    set(count 0)
    set(place 0)
    foreach(directory IN LISTS its_directories)
        math(EXPR count "${count} + 1")
        _ddd_read_directories(directory "${directory}")
        if("${directory}" STREQUAL "${output}")
            set(place ${count})
        elseif(place)
            break()
        endif()
    endforeach()
    list(SUBLIST its_directories 0 ${place} listed)
    set(${variable} "${listed}" PARENT_SCOPE)
endfunction()

# The directories that the project has the headers of an image list, by a call of its own or by a variable of the
# directory of the image (_ddd_published_directories): <first> before the generated ones, and <behind> with those that
# the components bring. That of the generated ones is none of them, however often it is listed.
function(_ddd_stated_directories first behind image)
    _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
    _ddd_list_up_to_the_output(before ${stem}_ddd_headers)
    _ddd_published_directories(directories ${stem}_ddd_headers)
    foreach(ignored IN LISTS before)
        list(POP_FRONT directories)
    endforeach()
    # What the module has them list beside these: for the components registered before the call, which the headers of an
    # image that is given a PROJECT do not carry, and for those registered after it (_ddd_ask_the_links).
    get_property(is_given TARGET ${image} PROPERTY DDD_PROJECT_COMPONENTS SET)
    if(NOT is_given)
        get_property(its_components GLOBAL PROPERTY DDD_COMPONENT_TARGETS)
        list(TRANSFORM its_components PREPEND "$<TARGET_PROPERTY:")
        list(TRANSFORM its_components APPEND ",INTERFACE_INCLUDE_DIRECTORIES>")
        list(REMOVE_ITEM directories "" ${its_components})
    endif()
    list(FILTER directories EXCLUDE REGEX "\\$<GENEX_EVAL:\\$<1:\\$><0:")
    _ddd_get_property(output TARGET ${stem}_ddd_headers PROPERTY DDD_OUTPUT)
    _ddd_read_directories(output "${output}")
    _ddd_read_directories(before "${before}")
    _ddd_read_directories(directories "${directories}")
    list(REMOVE_ITEM before "" ${output})
    list(REMOVE_ITEM directories "" ${output})
    set(${first} "${before}" PARENT_SCOPE)
    set(${behind} "${directories}" PARENT_SCOPE)
endfunction()

# Says of each image, as DDD_ORDER_LIKE, by the headers of which image the order of its own goes, and adds to
# <variable> what keeps them all as they are.
#
# What is generated for an image has to find what the components find that it links, and these are compiled once,
# against the headers of one image. Where that is another image, the product of a unit test say, they never searched
# what was registered after its call, the fakes of the test among them. So the headers of the test list what was
# registered before that call first, its packages before the fakes, and then what the test alone brings, packages last
# again. That takes the headers of the product to carry no other directory, and both to list the components in that
# order, as they do unless the project makes another list of either: no order of the one is sure to do then.
#
# An image whose components are all compiled without generated headers has none, and its headers stay as they are:
# those components find what their own links bring, and nothing can be told of that. Nor is there one for an image that
# is given a PROJECT, whose headers carry nothing of a component: what is compiled against them does as well.
function(_ddd_note_whose_order variable)
    _ddd_get_property(generated GLOBAL PROPERTY DDD_GENERATED_IMAGES)
    _ddd_get_property(registered GLOBAL PROPERTY DDD_COMPONENT_TARGETS)
    list(REMOVE_DUPLICATES registered)
    set(reasons "")
    set(read "")
    set(read_for_others "")
    set(images "")
    set(given "")
    foreach(image IN LISTS generated)
        get_property(is_given TARGET ${image} PROPERTY DDD_PROJECT_COMPONENTS SET)
        if(is_given)
            list(APPEND given ${image})
        else()
            list(APPEND images ${image})
        endif()
    endforeach()
    foreach(image IN LISTS images)
        _ddd_get_property(number_${image} TARGET ${image} PROPERTY DDD_REGISTERED_BEFORE)
        _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
        get_property(is_system TARGET ${stem}_ddd_headers PROPERTY SYSTEM)
        if(is_system)
            list(APPEND reasons "\"${stem}_ddd_headers\" has its SYSTEM property set")
        endif()
        get_property(its_links GLOBAL PROPERTY "DDD_LINKED_BY_${image}")
        list(REMOVE_ITEM its_links ${image} ${stem}_ddd_globals)
        _ddd_follow_the_links(linked_${image} FALSE LINKED ${its_links})
        _ddd_images_behind(others_${image} LINKED ${its_links})
        list(REMOVE_ITEM others_${image} "" ${given})
        list(APPEND read ${others_${image}})
        set(compiled FALSE)
        if("${others_${image}}" STREQUAL "")
            foreach(component IN LISTS registered)
                # As it was noted: another directory may have imported it for itself.
                get_property(its_type GLOBAL PROPERTY "DDD_TYPE_OF_${component}")
                if("${component}" IN_LIST linked_${image} AND NOT "${its_type}" STREQUAL "INTERFACE_LIBRARY")
                    set(compiled TRUE)
                endif()
            endforeach()
        endif()
        if(NOT compiled)
            list(APPEND read ${image})
        endif()
        list(REMOVE_ITEM others_${image} ${image})
        list(APPEND read_for_others ${others_${image}})
    endforeach()

    list(REMOVE_DUPLICATES read_for_others)
    foreach(image IN LISTS read_for_others)
        # What its headers carry beside what the components bring that were registered before its call.
        set(more_${image} "")
        foreach(other IN LISTS others_${image})
            list(APPEND more_${image} "\"${image}\" links some that read those of \"${other}\"")
        endforeach()
        list(SUBLIST registered 0 ${number_${image}} carried)
        list(TRANSFORM carried REPLACE "^(.+)$" "$<TARGET_PROPERTY:\\1,INTERFACE_INCLUDE_DIRECTORIES>"
             OUTPUT_VARIABLE called_with_${image})
        _ddd_images_behind(behind HANDED ${carried})
        list(REMOVE_ITEM behind "" ${image} ${given})
        foreach(other IN LISTS behind)
            list(APPEND more_${image} "the headers of \"${image}\" bring those of \"${other}\"")
        endforeach()
        _ddd_stated_directories(ignored stated ${image})
        _ddd_follow_the_links(bringing FALSE HANDED ${carried})
        set(brought "?")
        foreach(target IN LISTS bringing)
            get_property(its_directories GLOBAL PROPERTY "DDD_BROUGHT_BY_${target}")
            list(APPEND brought ${its_directories})
        endforeach()
        list(REMOVE_ITEM stated ${brought})
        if(NOT "${stated}" STREQUAL "")
            list(APPEND more_${image} "the headers of \"${image}\" list a directory that no component brings")
        endif()
        set(registered_after "${registered}")
        list(REMOVE_ITEM registered_after "" ${carried})
        foreach(component IN LISTS registered_after)
            if("${component}" IN_LIST linked_${image})
                list(APPEND more_${image}
                     "\"${image}\" links \"${component}\", which is registered after ddd_generate(${image})")
            endif()
        endforeach()
    endforeach()

    foreach(image IN LISTS images)
        set(like "")
        if("${image}" IN_LIST read)
            set(like ${image})
        endif()
        foreach(other IN LISTS others_${image})
            set(against "${more_${other}}")
            if(number_${image} LESS number_${other})
                list(APPEND against "ddd_generate(${other}) is called after ddd_generate(${image})")
            else()
                foreach(either IN ITEMS ${other} ${image})
                    _ddd_get_property(stem TARGET ${either} PROPERTY DDD_STEM)
                    get_property(its_directories TARGET ${stem}_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
                    _ddd_list_up_to_the_output(as_called ${stem}_ddd_headers)
                    list(APPEND as_called ${called_with_${other}})
                    list(LENGTH as_called count)
                    list(SUBLIST its_directories 0 ${count} listed)
                    if(NOT "${listed}" STREQUAL "${as_called}")
                        list(APPEND against "the headers of \"${either}\" do not list first what is registered \
before ddd_generate(${other})")
                    endif()
                endforeach()
            endif()
            foreach(third IN LISTS others_${image})
                if(NOT "${third}" STREQUAL "${other}")
                    list(APPEND against "some that read those of \"${third}\"")
                endif()
            endforeach()
            foreach(reason IN LISTS against)
                list(APPEND reasons
                     "\"${image}\" links components that read the headers of \"${other}\", and ${reason}")
            endforeach()
            set(like ${other})
        endforeach()
        set_property(TARGET ${image} PROPERTY DDD_ORDER_LIKE "${like}")
    endforeach()
    set(${variable} "${${variable}};${reasons}" PARENT_SCOPE)
endfunction()

# Sets <variable> to what the headers of an image list for the directories that they carry to be searched in order: the
# others, and then those of packages, each in the order in which <carried> brings them to the target that reads the
# headers. <all> is what the targets that <carried> asks say of their directories (_ddd_note_directories).
#
# <all> tells which are a package's. It may bring more than <carried> does, too. A component of headers alone hands the
# generated ones on, so a target that links it comes to them by it. CMake is reading that component then, and the
# headers bring nothing of it. What it links after the headers would come after all that these bring, and be hidden by
# the packages of others. The headers list that before the packages, in the order in which it comes later.
#
# CMake follows a property along the links once for one reader, so each of the two is asked for once here: they become
# one text, and this is taken apart. <all> comes first, for a component may hand on the headers of another image, which
# ask for it within what is carried. Say <carried> brings p, b and a, and <all> brings a, p, b and c, and p is a
# package's.
# With "(" and ")" for the two characters around it in <all>, and "|" and "?" for two more, that is
#   )|a|p|(|p|)|b|c|(|?|p|b|a                     one text, and as three
#   |p|| ; ?|p|b|a|)|a|p|(|p|)|b|c|(| ; (|p|b|a   the packages ; what is carried, and all ; what is carried
#   p ; ? ; b ; a ; ) ; ( ; c ; (|p|b|a           with the first two taken apart, each kept where it comes first
#   b ; a ; c ; p ; b ; a                         and without what comes before the "?".
# The headers list each where it comes first here: b, a, c and p.
function(_ddd_put_in_order variable all carried)
    string(ASCII 28 begin)
    string(ASCII 29 end)
    string(ASCII 30 mark)
    string(ASCII 31 and)
    set(order "$<JOIN:${end};${all};${begin};${mark};${carried},${and}>")
    set(parts "\\1$<SEMICOLON>${mark}\\2${and}\\1$<SEMICOLON>${begin}\\2")
    set(order "$<LIST:TRANSFORM,${order},REPLACE,^(.*)${mark}(.*)$,${parts}>")
    set(order "$<LIST:TRANSFORM,${order},REPLACE,${end}[^${begin}]*${begin},,AT,0>")
    set(order "$<LIST:TRANSFORM,${order},REPLACE,${and},$<SEMICOLON>,AT,0,1>")
    set(order "$<JOIN:$<REMOVE_DUPLICATES:${order}>,${and}>")
    set(order "$<LIST:TRANSFORM,${order},REPLACE,^.*${mark},>")
    set(order "$<LIST:TRANSFORM,${order},REPLACE,${and}[${begin}${end}${and}]*,$<SEMICOLON>>")
    set(${variable} "$<BUILD_LOCAL_INTERFACE:${order}>" PARENT_SCOPE)
endfunction()

# Settles in which order the headers of each image carry the directories.
function(_ddd_settle_the_order)
    # A component registered by a deferred call that is still to come has it settled again.
    set_property(GLOBAL PROPERTY DDD_ORDER_AWAITED FALSE)
    get_property(is_generated GLOBAL PROPERTY DDD_GENERATED_IMAGES SET)
    if(NOT is_generated)
        return()
    endif()
    _ddd_get_property(images GLOBAL PROPERTY DDD_GENERATED_IMAGES)
    foreach(image IN LISTS images)
        # What was said here before is taken back: they may carry more by now.
        _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
        get_property(its_order TARGET ${stem}_ddd_headers PROPERTY DDD_ORDER)
        if(NOT "${its_order}" STREQUAL "")
            _ddd_get_property(directories TARGET ${stem}_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
            get_property(its_directories TARGET ${stem}_ddd_headers PROPERTY DDD_ORDER_OF)
            string(REPLACE "${its_order}" "${its_directories}" directories "${directories}")
            set_property(TARGET ${stem}_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES "${directories}")
        endif()
    endforeach()
    _ddd_hindrances(hindrances any)
    _ddd_note_whose_order(hindrances)
    list(REMOVE_ITEM hindrances "")
    list(REMOVE_DUPLICATES hindrances)
    if(any AND NOT "${hindrances}" STREQUAL "")
        list(LENGTH hindrances count)
        list(SUBLIST hindrances 0 5 shown)
        list(JOIN shown "\n     " shown)
        message(STATUS "ddd_generate: where a package and the project have a header of one name, what is generated may "
                       "find the package's: the include directories of packages are not searched last. ${count} "
                       "reason(s), five at most shown:\n     ${shown}")
    endif()

    foreach(image IN LISTS images)
        _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
        set(headers ${stem}_ddd_headers)
        # They say what they carry as each target does: a component may hand them on to the headers of another image.
        _ddd_published_directories(carried ${headers})
        list(TRANSFORM carried REPLACE "," "$<COMMA>" REGEX "^[^<>]*$")
        string(REPLACE "INTERFACE_INCLUDE_DIRECTORIES" "INTERFACE_DDD_DIRECTORIES" all "${carried}")
        string(REPLACE "DDD_LATE_USAGE_" "DDD_LATE_DIRECTORIES_" all "${all}")
        # The project may have them make system directories of some, which are listed with those of packages.
        get_property(its_system TARGET ${headers} PROPERTY INTERFACE_SYSTEM_INCLUDE_DIRECTORIES)
        list(TRANSFORM its_system REPLACE "," "$<COMMA>" REGEX "^[^<>]*$")
        set(said "${all}")
        _ddd_say_which_are_system_ones(said "${its_system}")
        set_property(TARGET ${headers} PROPERTY INTERFACE_DDD_DIRECTORIES "$<BUILD_LOCAL_INTERFACE:${said}>")

        get_property(its_like TARGET ${image} PROPERTY DDD_ORDER_LIKE)
        if(NOT any OR NOT "${hindrances}" STREQUAL "" OR "${its_like}" STREQUAL "")
            continue()
        endif()
        _ddd_get_property(directories TARGET ${headers} PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
        _ddd_list_up_to_the_output(first ${headers})
        foreach(ignored IN LISTS first)
            list(POP_FRONT directories)
            list(POP_FRONT carried)
            list(POP_FRONT all)
        endforeach()
        _ddd_say_which_are_system_ones(all "${its_system}")
        _ddd_put_in_order(order "${all}" "${carried}")
        if(NOT "${its_like}" STREQUAL "${image}")
            # What was registered before the call of the other image is listed first, and is put in order for itself.
            # CMake may leave out of the rest what it has followed for that, or not: each is listed once in the end.
            _ddd_get_property(count TARGET ${its_like} PROPERTY DDD_REGISTERED_BEFORE)
            list(SUBLIST carried 0 ${count} carried)
            list(SUBLIST all 0 ${count} all)
            _ddd_put_in_order(like "${all}" "${carried}")
            set(order "${like};${order}")
        endif()
        # What was listed follows what is in order: that is all of it in an export, and nothing here. Each is listed
        # once and nothing is empty: a command of the project may put an option before each item.
        set_property(TARGET ${headers} PROPERTY DDD_ORDER_OF "${directories}")
        list(TRANSFORM directories REPLACE "," "$<COMMA>" REGEX "^[^<>]*$")
        set(order "$<FILTER:$<REMOVE_DUPLICATES:${order};${directories}>,INCLUDE,.>")
        set_property(TARGET ${headers} PROPERTY DDD_ORDER "${order}")
        set_property(TARGET ${headers} PROPERTY INTERFACE_INCLUDE_DIRECTORIES ${first} "${order}")
    endforeach()
endfunction()

# Does for a target registered with ddd_add_component() after the call that generates an image what the call did for
# those registered by then: in the collected mode <stem>_ddd_headers carries the compile usage it publishes; and in
# either mode it is handed the headers, unless NO_PROPAGATE_HEADERS was given. The description of such a target travels
# the links into the project all the same, so what is generated from it was compiled without the flags its target
# publishes: a header that changes a type's layout under one of them gave the image less storage than the component
# writes, with nothing to show for it. So the usage is settled here and now, however late the registration comes.
#
# Such a target counts where the image links it, and only there: the double of a unit test written below the product
# gives the product no flag, and is compiled against the headers of the image it belongs to. CMake says which ones the
# image links: what a target says of itself travels its links, as its descriptions do. The names in the link lists do
# not say it, which is all the module can read (_ddd_targets_spelled): an expression may come to nothing, and a path
# spell a target. Nothing of it is said in an export, whose reader has none of the targets it names.
function(_ddd_serve_late_component target)
    _ddd_get_property(images GLOBAL PROPERTY DDD_GENERATED_IMAGES)
    if("${images}" STREQUAL "")
        return()
    endif()
    # What travels is a name to read the usage under, and not the usage: a requirement may ask who reads it, and each
    # reader has its own answer (_ddd_ask_the_links).
    #
    # CMake looks that name up from the directory of the image. An imported target may be known in this directory and
    # below it alone, and one that the image's directory imports may have the name of a target compiled here. So the
    # name is one that no other target has and every directory knows: an alias, or, for an imported target, whose alias
    # would be known no further than itself, a library that links it, imported too so that no project finds it among the
    # targets of this directory. What is no library, the image itself say, is read by its own name.
    _ddd_get_property(registered GLOBAL PROPERTY DDD_COMPONENT_TARGETS)
    list(LENGTH registered count)
    set(read_as ${target}_ddd_usage_${count})
    _ddd_get_property(imported TARGET ${target} PROPERTY IMPORTED)
    _ddd_get_property(type TARGET ${target} PROPERTY TYPE)
    if(imported)
        add_library(${read_as} INTERFACE IMPORTED GLOBAL)
        set_property(TARGET ${read_as} PROPERTY INTERFACE_LINK_LIBRARIES ${target})
    elseif(type MATCHES "_LIBRARY$")
        add_library(${read_as} ALIAS ${target})
    else()
        set(read_as ${target})
    endif()
    # Each image asks its links under a number of its own: a target that is late for one of them may have come in time
    # for another, whose headers carry its usage already.
    foreach(image IN LISTS images)
        _ddd_get_property(number TARGET ${image} PROPERTY DDD_NUMBER)
        # With and without the prefix, the image being a target that may be registered: no link brings it its own.
        # Twice, since CMake follows a property along the links once in what it evaluates for one reader, and the order
        # of the include directories asks for the names as well (_ddd_put_in_order).
        foreach(property IN ITEMS DDD_LATE_USAGE_${number} DDD_LATE_DIRECTORIES_${number})
            set_property(TARGET ${target} PROPERTY ${property} ${read_as})
            set_property(TARGET ${target} PROPERTY INTERFACE_${property} "$<BUILD_LOCAL_INTERFACE:${read_as}>")
        endforeach()
        _ddd_ask_the_links(${image})
    endforeach()
    set_property(GLOBAL PROPERTY DDD_REGISTERED_LATE TRUE)

    # The headers are handed once the links are known. What compiles nothing of its own is handed nothing: an interface
    # library would pass the headers on to whatever links it, the double of a unit test included. Nor is a target whose
    # name may be another's, which an imported one's may.
    _ddd_get_property(propagated_by GLOBAL PROPERTY DDD_HEADERS_PROPAGATED)
    if("${propagated_by}" STREQUAL "" OR imported OR type STREQUAL "INTERFACE_LIBRARY")
        return()
    endif()
    set_property(TARGET ${target} PROPERTY INTERFACE_DDD_LINKED_TARGETS "$<BUILD_LOCAL_INTERFACE:${target}>")
    set_property(TARGET ${target} PROPERTY DDD_AWAITS_HEADERS TRUE)
    # Once for all that are registered by then, and deferred once more when its turn comes: it follows the calls that
    # the project defers itself, which may link the component.
    _ddd_get_property(awaited GLOBAL PROPERTY DDD_HEADERS_AWAITED)
    if(NOT awaited)
        set_property(GLOBAL PROPERTY DDD_HEADERS_AWAITED TRUE)
        cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL cmake_language DEFER CALL _ddd_hand_late_headers)
    endif()
endfunction()

# Has the links of an image bring what the targets registered after its call say of themselves, and its headers carry
# the usage among it. The links are asked only once something was registered so: CMake follows every link of the image
# for each target reading the headers, which a large project waits for at each configure.
#
# What is compiled against these headers is compiled under that usage from then on, and once, whichever images link it,
# and what is generated for each of them has to lay out a type as it does. So the headers say in turn what came to them
# since the call, and the links of another image bring it, one given a PROJECT included, whose headers carry nothing
# else. It brings the flags, and they come after what that image has of its own: of two options that contradict each
# other a compiler takes the last. The include directories stay: a unit test has a fake of a header that the product has
# too, and would find the product's instead of it, with nothing to show for it. Nor is it said what the headers carried
# from the call on: a unit test is not to be compiled under every flag of the product for linking one of its components.
function(_ddd_ask_the_links image)
    _ddd_get_property(asked TARGET ${image} PROPERTY DDD_LINKS_ASKED)
    if(asked)
        return()
    endif()
    set_property(TARGET ${image} PROPERTY DDD_LINKS_ASKED TRUE)
    _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
    get_property(given TARGET ${image} PROPERTY DDD_PROJECT_COMPONENTS SET)
    set(asked_for DDD_LINKED_TARGETS DDD_HEADERS_USAGE)
    set(linked "")
    if(NOT given)
        _ddd_get_property(number TARGET ${image} PROPERTY DDD_NUMBER)
        list(APPEND asked_for DDD_LATE_USAGE_${number} DDD_LATE_DIRECTORIES_${number})
        set(linked "$<TARGET_PROPERTY:${image},DDD_LATE_USAGE_${number}>")
    endif()
    set(since ${linked} "$<TARGET_PROPERTY:${image},DDD_HEADERS_USAGE>")
    # The object library, which the image links, says that these properties travel the links, and not the image: a
    # project may export that one, and CMake writes what an exported target lists into the export.
    set_property(TARGET ${stem}_ddd_globals APPEND PROPERTY TRANSITIVE_LINK_PROPERTIES ${asked_for})
    set_property(TARGET ${stem}_ddd_headers PROPERTY INTERFACE_DDD_HEADERS_USAGE "${since}")
    # The links bring names, and each becomes the expression that reads the usage under it, which $<GENEX_EVAL:...>
    # evaluates for whatever reads the headers. "$<1:$>" is a "$" that begins no expression until then. Before them
    # stands one that names the image and comes to nothing: where a target passes the headers of one image on to
    # another, CMake evaluates what the one carries within what the other does, and takes the same text within itself
    # for a loop. All of it names the image, which an export of the headers may lack, so it is kept out of one.
    set(whose "$<1:$><0:${image}$<ANGLE-R>")
    foreach(usage IN ITEMS INCLUDE_DIRECTORIES COMPILE_DEFINITIONS COMPILE_OPTIONS)
        set(names "${since}")
        if(usage STREQUAL "INCLUDE_DIRECTORIES")
            set(names "${linked}")
        endif()
        set(read "$<1:$><TARGET_PROPERTY:\\1$<COMMA>INTERFACE_${usage}$<ANGLE-R>")
        set_property(TARGET ${stem}_ddd_headers APPEND PROPERTY INTERFACE_${usage}
                     "$<BUILD_LOCAL_INTERFACE:$<GENEX_EVAL:${whose}$<LIST:TRANSFORM,${names},REPLACE,(.+),${read}>>>")
    endforeach()
    # The check of an image in the collected mode opens its links. It refuses nothing of one given a PROJECT, for which
    # it runs for this alone.
    if(given)
        cmake_language(EVAL CODE "cmake_language(DEFER DIRECTORY [==[${CMAKE_SOURCE_DIR}]==] CALL "
                                 "cmake_language DEFER CALL _ddd_refuse_late_links [==[${image}]==])")
    endif()
endfunction()

# Hands the headers of the image that propagates them to the targets registered after its call, once the top directory
# is done and every link known.
#
# They reach these targets through a library of their own, which gives its reader what <stem>_ddd_headers gives where
# the image links the reader, and nothing where it does not. A link cannot depend on that by itself: CMake follows a
# property of the project's along the links for whatever reads them, and not while evaluating them.
#
# The library says as well, as the headers do, what came to them since the call (_ddd_ask_the_links): to another image
# that links one of these targets, and to a target that is an image itself. It does not link the headers for that. What
# the project linked into them by hand would come along, and a component among it wait for itself, or stand beside its
# own double in a unit test.
#
# Whatever links that library waits for the generation, so it is linked into the targets that the links of the image
# name and into no other: the double of a unit test is built without the product's descriptions, and may be part of a
# tool that the generation waits for.
function(_ddd_hand_late_headers)
    set_property(GLOBAL PROPERTY DDD_HEADERS_AWAITED FALSE)
    _ddd_get_property(image GLOBAL PROPERTY DDD_HEADERS_PROPAGATED)
    _ddd_get_property(stem TARGET ${image} PROPERTY DDD_STEM)
    if(NOT TARGET ${stem}_ddd_late_headers)
        add_library(${stem}_ddd_late_headers INTERFACE)
        set_property(TARGET ${stem}_ddd_late_headers PROPERTY DDD_IMAGE ${image})
        add_dependencies(${stem}_ddd_late_headers ${stem}_ddd_generation)
        set(is_linked "$<IN_LIST:$<TARGET_PROPERTY:NAME>,$<TARGET_PROPERTY:${image},DDD_LINKED_TARGETS>>")
        foreach(usage IN ITEMS INCLUDE_DIRECTORIES COMPILE_DEFINITIONS COMPILE_OPTIONS)
            set_property(TARGET ${stem}_ddd_late_headers PROPERTY INTERFACE_${usage}
                         "$<${is_linked}:$<TARGET_PROPERTY:${stem}_ddd_headers,INTERFACE_${usage}>>")
        endforeach()
        _ddd_get_property(since TARGET ${stem}_ddd_headers PROPERTY INTERFACE_DDD_HEADERS_USAGE)
        set_property(TARGET ${stem}_ddd_late_headers PROPERTY INTERFACE_DDD_HEADERS_USAGE "${since}")
    endif()
    # The links are read once more, from whatever the walks before this one read: a target imported in the calling
    # directory is not seen here, and what it links, if defined since, was no target there. Each is taken once: the walk
    # takes them off its list one by one, and CMake copies the list each time.
    _ddd_get_property(links_read TARGET ${image} PROPERTY DDD_LINKS_READ)
    _ddd_targets_spelled(spelled "${links_read}")
    list(REMOVE_DUPLICATES spelled)
    _ddd_linked_component_names(ignored linked "${image}" ${spelled})
    foreach(target IN LISTS linked)
        _ddd_get_property(awaits TARGET "${target}" PROPERTY DDD_AWAITS_HEADERS)
        if(NOT awaits)
            continue()
        endif()
        # A target that links the headers of an image itself has said which it is compiled against.
        _ddd_get_property(links TARGET "${target}" PROPERTY LINK_LIBRARIES)
        _ddd_targets_spelled(spelled "${links}")
        if("${spelled}" MATCHES "_ddd_headers(;|$)")
            continue()
        endif()
        # One whose header the generation does not declare is handed none, since a change of that header would reach it
        # a build late: its build stops at the header. Most such stop the configure (_ddd_refuse_late_links), but not
        # one of a later directory linked through a target imported in the calling one, whose name in that list may be
        # no link, nor one registered and linked by a call that a deferred call defers.
        _ddd_undeclared_components(undeclared "${image}" "${target}")
        if(NOT "${undeclared}" STREQUAL "")
            continue()
        endif()
        # The property, and not target_link_libraries(), which refuses a target whose own calls name no keyword, and
        # one of another directory where the module is included under a policy level below 3.13 (CMP0079), and which
        # puts what it links on the interface of a static library, so that CMake refuses an export of that library.
        set_property(TARGET "${target}" APPEND PROPERTY LINK_LIBRARIES ${stem}_ddd_late_headers)
        # Its interface names the library too, for what that says to another image linking the target, and in this build
        # alone.
        set_property(TARGET "${target}" APPEND PROPERTY INTERFACE_LINK_LIBRARIES
                     "$<BUILD_LOCAL_INTERFACE:$<LINK_ONLY:${stem}_ddd_late_headers>>")
        set_property(TARGET "${target}" PROPERTY DDD_AWAITS_HEADERS FALSE)
    endforeach()
endfunction()

# Generates the data dictionary of an image out of the component descriptions collected from its link closure, and links
# the result into the image. Must be called in the CMakeLists.txt which defines the image target. A component may be
# registered after the call: what the call hands to those registered by then, it is handed where the image links it
# (_ddd_serve_late_component). In the collected mode, the image has to be linked to its components, and they registered,
# by the time that directory is done (_ddd_refuse_late_links).
#
# ddd_generate(<image>
#              [PROJECT <file>]              # use this project description instead of collecting the link closure
#              [NAME <name>]                 # project name in the a2l and the dictionary, defaults to the image name
#              [OUTPUT_DIRECTORY <dir>]      # defaults to ${CMAKE_CURRENT_BINARY_DIR}/ddd/<image>
#              TEMPLATE_DIRECTORY <dir>      # jinja2 templates of the c sources, provided by the project
#              [SCHEMA_DIRECTORY <dir>]      # write the json schemas here, for editor validation
#              [PLUGINS <spec>...]           # the collected project's plugins: a .py path or a module name
#              [ADDRESS_MAP <file>]          # write the a2l after the link, its addresses read out of this map
#              [ADDRESSES_FROM_IMAGE]        # write the a2l after the link, its addresses read out of the image
#              [BYTE_ORDER little|big]       # byte order reported in the a2l
#              [A2L_MODULE_FRAGMENT <file>]  # text pasted verbatim at the head of the a2l's MODULE
#              [SEVERITY <check=level>...]   # severity overrides, like -W on the command line
#              [LINK_LIBRARIES <target>...]  # usage requirements for compiling the generated definition file
#              [DEPENDS <file>...]           # additional dependencies retriggering the generation
#              [NO_A2L]                      # do not generate the a2l file
#              [NO_DICTIONARY]               # do not write the resolved data dictionary
#              [STRICT]                      # treat DDD warnings as errors
#              [NO_PROPAGATE_HEADERS])       # do not hand <stem>_ddd_headers to the registered components
#
# It creates:
#
# * <stem>_ddd_generation  custom target running the generator
# * <stem>_ddd_headers     interface library exposing the generated headers, and in the collected mode the compile
#                          usage - include directories, compile definitions and compile options - of every target
#                          registered by the call and of every one registered later that the image links; in either
#                          mode, what came after their call to the headers of another image that something it links
#                          is compiled against; linked into every target registered by the call, unless
#                          NO_PROPAGATE_HEADERS is given
# * <stem>_ddd_late_headers  where something is registered after the call, interface library handing the same to those
#                          of them that the image links and that compile sources of their own, unless
#                          NO_PROPAGATE_HEADERS is given
# * <stem>_ddd_globals     object library compiling the single definition file, linked into the image; links
#                          <stem>_ddd_headers, which is where its compile usage comes from
# * <stem>_ddd_check       custom target running the consistency check alone, for a ci job that wants the verdict
#                          without the artefacts
# * <stem>_ddd_list        custom target printing the table of the image's variables - producer, consumers,
#                          datatype, unit - for a developer asking who writes what, without generating anything
# * <stem>_ddd_a2l         with ADDRESSES_FROM_IMAGE or ADDRESS_MAP, custom target writing the a2l once the image is
#                          linked, out of the image's debug information or out of the map; built by default
#
# <stem> is the image name without its extension, so an image named firmware.elf yields firmware_ddd_headers. The
# path of the generated a2l is available as the DDD_A2L property of the image, and that of the dictionary written beside
# it as its DDD_DICTIONARY property.
#
# The shared files - the ones the template names give away, the a2l and the dictionary - are the outputs of the
# generator, and the files a {component} template renders, one per component, are its byproducts, named at configure
# time: ddd_add_component() reads the component name of each registered description, and with PROJECT the names are
# read off the files "ddd sources" lists. Under Ninja a header no step declares is looked at once, before the
# generation rewrites it, so the build after a description change compiled the components reading it against the old
# header and linked them with the new globals; declared, each header is looked at again after the generation, and the
# components whose header changed are recompiled, and no others. A component renamed in its description therefore
# needs a reconfigure in the collected mode: until then its header is not declared under the new name, so under Ninja
# the generation runs at every build for the one under the old name, which it no longer writes, and a change of the
# new one reaches the components reading it a build late. <stem>_ddd_headers is what carries the include directory,
# and what orders every consumer after the generation. With ADDRESSES_FROM_IMAGE or ADDRESS_MAP the a2l is the output
# of <stem>_ddd_a2l's step instead, which runs after the link. Under a Makefile generator each of the two steps has a
# stamp for its one output, and each shared file a rule of its own, depending on the step's target
# (_ddd_files_of_a_step); the {component} files stay byproducts, with no rule under make.
function(ddd_generate image)
    # Not a keyword any more, and looked for before the arguments are parsed, so that it is refused in a sentence of its
    # own, the one the tool gives for its option, and not as an unknown argument.
    if("CONST_INPUTS" IN_LIST ARGN)
        message(FATAL_ERROR "ddd_generate: CONST_INPUTS was removed in 0.12.0: the header it wrote declared an input "
                            "const while the input's definition is not const. C leaves such a pair of declarations "
                            "undefined, so an optimising compiler may hand the reader a stale value. Generate the "
                            "headers without it.")
    endif()
    cmake_parse_arguments(PARSE_ARGV 1 arg
                          "NO_A2L;NO_DICTIONARY;STRICT;NO_PROPAGATE_HEADERS;ADDRESSES_FROM_IMAGE"
                          "PROJECT;NAME;OUTPUT_DIRECTORY;TEMPLATE_DIRECTORY;SCHEMA_DIRECTORY;ADDRESS_MAP;BYTE_ORDER;A2L_MODULE_FRAGMENT"
                          "SEVERITY;LINK_LIBRARIES;DEPENDS;PLUGINS")
    if(arg_UNPARSED_ARGUMENTS)
        message(FATAL_ERROR "ddd_generate: unknown argument(s) \"${arg_UNPARSED_ARGUMENTS}\".")
    endif()
    # The three lists of cmake_parse_arguments() above, spelled the same way.
    _ddd_refuse_empty_keywords(
        "ddd_generate" ${ARGC}
        "NO_A2L;NO_DICTIONARY;STRICT;NO_PROPAGATE_HEADERS;ADDRESSES_FROM_IMAGE"
        "PROJECT;NAME;OUTPUT_DIRECTORY;TEMPLATE_DIRECTORY;SCHEMA_DIRECTORY;ADDRESS_MAP;BYTE_ORDER;A2L_MODULE_FRAGMENT"
        "SEVERITY;LINK_LIBRARIES;DEPENDS;PLUGINS")
    # The a2l takes its addresses from one place, and ADDRESSES_FROM_IMAGE is that place being the image: beside a map
    # the call would name two, and beside NO_A2L it would read addresses for a file nobody writes.
    if(arg_ADDRESSES_FROM_IMAGE AND arg_ADDRESS_MAP)
        message(FATAL_ERROR "ddd_generate: ADDRESSES_FROM_IMAGE cannot be given together with ADDRESS_MAP: the a2l "
                            "takes its addresses from one of the two.")
    endif()
    if(arg_ADDRESSES_FROM_IMAGE AND arg_NO_A2L)
        message(FATAL_ERROR "ddd_generate: ADDRESSES_FROM_IMAGE cannot be given together with NO_A2L: the addresses "
                            "it reads out of the image are the a2l's.")
    endif()
    # The fragment is the a2l's, so beside NO_A2L it would be pasted into a file nobody writes.
    if(arg_A2L_MODULE_FRAGMENT AND arg_NO_A2L)
        message(FATAL_ERROR "ddd_generate: A2L_MODULE_FRAGMENT cannot be given together with NO_A2L: the fragment is "
                            "the a2l's.")
    endif()
    # A hand written project names its own plugins, so a second list here would be a second source of truth.
    if(arg_PLUGINS AND arg_PROJECT)
        message(FATAL_ERROR "ddd_generate: PLUGINS cannot be given together with PROJECT: the project description "
                            "names its own plugins.")
    endif()
    # A .py spec is a path, made absolute and required to exist like a description; anything else is a module name
    # the tool imports, passed through as written. The paths are dependencies of the generation, module names cannot be.
    _ddd_plugin_specs(plugin_specs plugin_files "${arg_PLUGINS}" "${CMAKE_CURRENT_SOURCE_DIR}")
    if(NOT TARGET ${image})
        message(FATAL_ERROR "ddd_generate: \"${image}\" is not a target.")
    endif()
    if(NOT DDD_EXECUTABLE)
        message(FATAL_ERROR "ddd_generate: the ddd tool was not found. Install it, or point DDD_EXECUTABLE at it.")
    endif()
    # Multi-config generators are not supported: the project description and the generated sources are written to
    # configuration-agnostic paths, which the configurations would fight over in a cryptic file(GENERATE) error.
    get_property(is_multi_config GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
    if(is_multi_config)
        message(FATAL_ERROR "ddd_generate: multi-config generators are not supported, use a single-config generator "
                            "such as Ninja.")
    endif()

    if(NOT arg_OUTPUT_DIRECTORY)
        set(arg_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/ddd/${image}")
    endif()
    cmake_path(ABSOLUTE_PATH arg_OUTPUT_DIRECTORY BASE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}" NORMALIZE)
    if(NOT arg_TEMPLATE_DIRECTORY)
        message(FATAL_ERROR "ddd_generate: TEMPLATE_DIRECTORY is required. The c sources are rendered from jinja2 "
                            "templates the project provides, so that their house style is the project's own; "
                            "\"ddd templates-dir\" prints a working set to copy from.")
    endif()
    _ddd_absolute_input(arg_TEMPLATE_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" "ddd_generate")
    # Only the a2l reads the map, so a call that subtracts the a2l neither seeds it nor reads it. Otherwise the step
    # writing the a2l after the link reads it (below), and nothing else does: the run before the link leaves the a2l
    # out, and a dependency of that run on the map would re-render every c source after every link for a file it
    # does not read.
    if(arg_ADDRESS_MAP AND NOT arg_NO_A2L)
        _ddd_absolute_input(arg_ADDRESS_MAP "${CMAKE_CURRENT_SOURCE_DIR}" "ddd_generate")
        # The map is typically extracted from the linked image by a step of the project's after the link, so on the
        # very first build it does not exist yet - and ninja refuses to run a step for want of an input no rule
        # produces, before it has run anything. An absent map inside the build tree is therefore seeded empty at
        # configure time; the step reading it runs after the link, by when the project's step has written the real
        # one. A map in the source tree is not touched: there, a missing file is a mistake _ddd_absolute_input has
        # already refused.
        cmake_path(IS_PREFIX CMAKE_BINARY_DIR "${arg_ADDRESS_MAP}" NORMALIZE map_is_generated)
        if(map_is_generated AND NOT EXISTS "${arg_ADDRESS_MAP}")
            file(WRITE "${arg_ADDRESS_MAP}" "{}\n")
        endif()
    endif()
    # Pasted into the a2l by whichever step writes it, and an input of that step: an edit to it writes the a2l again.
    if(arg_A2L_MODULE_FRAGMENT)
        _ddd_absolute_input(arg_A2L_MODULE_FRAGMENT "${CMAKE_CURRENT_SOURCE_DIR}" "ddd_generate")
    endif()
    if(arg_BYTE_ORDER AND NOT arg_BYTE_ORDER MATCHES "^(little|big)$")
        message(FATAL_ERROR "ddd_generate: BYTE_ORDER must be little or big, got \"${arg_BYTE_ORDER}\".")
    endif()

    # The helper targets are named after the image without its file extension: an image is typically named like its
    # artifact (firmware.elf), and firmware_ddd_headers is what a consumer naturally writes.
    cmake_path(GET image STEM LAST_ONLY image_stem)
    if(arg_NAME AND arg_PROJECT)
        message(STATUS "ddd_generate: NAME is ignored with PROJECT - the a2l and the dictionary are named after the "
                       "project name inside \"${arg_PROJECT}\".")
    endif()
    if(NOT arg_NAME)
        # The project name ends up as the a2l project and module name, which DDD requires to be a c identifier.
        string(REGEX REPLACE "[^A-Za-z0-9_]" "_" arg_NAME "${image_stem}")
        string(REGEX REPLACE "^([0-9])" "N\\1" arg_NAME "${arg_NAME}")
    endif()

    # The severity policy applies to every subcommand; everything else only makes sense for "generate", and
    # "check" would reject an unknown option.
    set(common_options "")
    if(arg_STRICT)
        list(APPEND common_options --strict)
    endif()
    foreach(severity IN LISTS arg_SEVERITY)
        list(APPEND common_options -W ${severity})
    endforeach()

    set(descriptions "")
    set(source_list "")
    if(arg_PROJECT)
        # Read now - the files it is made of, its plugins and its name - so it has to exist, parse and name its
        # project now. A file in the build tree that a step would write later, as a description may be, was let
        # through, and so was one that does not parse: each was warned of as a project the generation would depend on
        # alone, and each then stopped the configure on a reading of CMake's own, which names neither cause.
        cmake_path(ABSOLUTE_PATH arg_PROJECT BASE_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" NORMALIZE)
        string(CONCAT read_when_configured
               "The project description is read when the build is configured - the files it is made of, its "
               "plugins and its name - so it has to exist, parse and name its project by then")
        if(NOT EXISTS "${arg_PROJECT}")
            message(FATAL_ERROR "ddd_generate: PROJECT names \"${arg_PROJECT}\", which does not exist. "
                                "${read_when_configured}: a file the build has yet to write is no project "
                                "description.")
        endif()
        file(READ "${arg_PROJECT}" content)
        string(JSON kind ERROR_VARIABLE unparsed TYPE "${content}")
        if(unparsed)
            message(FATAL_ERROR "ddd_generate: PROJECT names \"${arg_PROJECT}\", which does not parse as json. "
                                "${read_when_configured}: ${unparsed}")
        endif()
        # The a2l is named after the name *inside* the description - a project's, or a component's where the file is
        # one - which is not necessarily what NAME says, and the dictionary alike: reading it here keeps the declared
        # outputs and the files the tool writes in agreement, and DDD_A2L from naming a file that never appears. NAME
        # renames neither. Read before the tool is asked, so that a root naming nothing is refused for that, rather
        # than warned of as a project the generation would depend on alone, a fallback it would not have taken.
        string(JSON arg_NAME ERROR_VARIABLE unnamed GET "${content}" "project" "name")
        if(unnamed)
            string(JSON arg_NAME ERROR_VARIABLE unnamed GET "${content}" "component" "name")
        endif()
        if(unnamed OR arg_NAME STREQUAL "")
            message(FATAL_ERROR "ddd_generate: PROJECT names \"${arg_PROJECT}\", which gives its project - or its "
                                "component - no name. ${read_when_configured}: the a2l and the dictionary are named "
                                "after that name.")
        endif()
        set(project_file "${arg_PROJECT}")
        # A hand written project includes its components itself, so the files to watch have to be asked for; its
        # plugins are read off it for the schemas below, and reach the dependencies through the sources as well.
        _ddd_project_sources(descriptions "${project_file}" ${common_options})
        # The list itself is an input of the generation, so that it runs again for a file that left the list.
        set(source_list "${CMAKE_CURRENT_BINARY_DIR}/${image_stem}_ddd_sources.txt")
        _ddd_write_source_list("${source_list}" "${descriptions}")
        _ddd_project_plugins(plugin_specs "${project_file}")
        # Whose per-component files the generation declares: the project's components, which it names itself.
        _ddd_project_component_names(project_components "${descriptions}")
        set_property(TARGET ${image} PROPERTY DDD_PROJECT_COMPONENTS "${project_components}")
    else()
        # The component descriptions travel through the link graph as a transitive property (see
        # ddd_add_component). The property is resolved at generate time, when the link graph is known but nothing is
        # compiled yet - the generation therefore never waits for a single object file.
        _ddd_require_transitive_properties("ddd_generate")
        set_property(TARGET ${image} APPEND PROPERTY TRANSITIVE_LINK_PROPERTIES DDD_JSON)
        set(descriptions "$<REMOVE_DUPLICATES:$<TARGET_PROPERTY:${image},DDD_JSON>>")
        set(project_file "${arg_OUTPUT_DIRECTORY}/${arg_NAME}.ddd.json")
        _ddd_refuse_a_file_in_the_way("${project_file}" "${image}")
        _ddd_write_project_file("${project_file}" "${arg_NAME}"
                                "Collected from the link closure of ${image} by ddd_generate()" "${descriptions}"
                                "${plugin_specs}")
    endif()
    if(arg_SCHEMA_DIRECTORY)
        _ddd_write_schemas("${arg_SCHEMA_DIRECTORY}" "${plugin_specs}")
    endif()

    if(arg_PROJECT)
        set(origin_mode given)
    else()
        set(origin_mode collected)
    endif()
    _ddd_write_build_info("${arg_OUTPUT_DIRECTORY}" "${image}" "${project_file}" "${origin_mode}"
                          "${common_options}")
    # The output directory holds what the configure writes - the record above and, in the collected mode, the project
    # description - which no step of the build writes again: deleted, the build stopped under Ninja on that description,
    # missing and with no rule to make it, and only a configure by hand mended it. Watched, the record's deletion runs
    # the configure, which writes both again, before the build generates the rest.
    _ddd_watch_file("${arg_OUTPUT_DIRECTORY}/ddd-build.json")

    # The run always asks for every artefact the project has, and NO_A2L subtracts the a2l from
    # that rather than selecting the c artefact instead: 'all' is the only run that produces the
    # plugins' artefacts, so selecting c would silently drop them along with the a2l.
    set(artefact all)
    set(generate_options "${common_options}")
    # The image, and a map extracted from it, are there once the image is linked, so with either source the run
    # before the link subtracts the a2l as well, and a step after the link writes it (below). Written before the link
    # out of the map, the a2l was one link behind the image: it held the addresses of the image the build before had
    # linked, and under STRICT an object new to a description stopped every build, the map lacking it being one only
    # a link rewrites.
    set(a2l_after_the_link FALSE)
    if(NOT arg_NO_A2L AND (arg_ADDRESSES_FROM_IMAGE OR arg_ADDRESS_MAP))
        set(a2l_after_the_link TRUE)
    endif()
    if(arg_NO_A2L OR a2l_after_the_link)
        list(APPEND generate_options --without a2l)
    endif()
    # The byte order belongs to the a2l, so a run that subtracts it has no use for it.
    if(arg_BYTE_ORDER AND NOT arg_NO_A2L AND NOT a2l_after_the_link)
        list(APPEND generate_options --byte-order ${arg_BYTE_ORDER})
    endif()
    # Likewise the fragment: a run that subtracts the a2l has no use for it, and the step after the link takes it itself.
    set(fragment_dependency "")
    if(arg_A2L_MODULE_FRAGMENT AND NOT a2l_after_the_link)
        list(APPEND generate_options --a2l-module-fragment "${arg_A2L_MODULE_FRAGMENT}")
        set(fragment_dependency "${arg_A2L_MODULE_FRAGMENT}")
    endif()

    # The templates are collected with a glob which the build system re-evaluates (CONFIGURE_DEPENDS), so that adding or
    # removing a template is noticed without a manual re-configuration. The directory is read as a directory, whatever
    # characters it has: a checkout in "pr[1]" is no character class, which found no template at all.
    _ddd_literal_pattern(template_pattern "${arg_TEMPLATE_DIRECTORY}")
    file(GLOB template_files CONFIGURE_DEPENDS "${template_pattern}/*.jinja2")
    if(NOT template_files)
        message(FATAL_ERROR "ddd_generate: no *.jinja2 template in \"${arg_TEMPLATE_DIRECTORY}\". The c sources are "
                            "rendered from templates the project provides; \"ddd templates-dir\" prints a set to "
                            "copy from.")
    endif()
    # A template in a subdirectory is never rendered, and may be imported or included by one that is, so it is an input
    # of the generation as much as they are: its edit built to "no work to do" over the text it used to have.
    file(GLOB_RECURSE every_template CONFIGURE_DEPENDS "${template_pattern}/*.jinja2")
    # Which templates there are is an input as well. A template removed leaves every other input and the command as
    # they were, and only a run of the generation takes back the file it rendered, which stayed on the include path
    # otherwise. The list is kept in the build tree, rewritten only when it differs, as a project's files are.
    set(template_list "${CMAKE_CURRENT_BINARY_DIR}/${image_stem}_ddd_templates.txt")
    _ddd_write_source_list("${template_list}" "${every_template}")

    # Each template renders to a file named like it without the .jinja2 extension, so the
    # templates are the single source of truth for what is generated. A helper (leading
    # underscore) renders nothing at all, and a {component} template renders once per
    # component, under names only the descriptions give: its file is kept here with the
    # placeholder in it, and becomes a byproduct per component once the components are known
    # (_ddd_add_generation).
    set(generated_outputs "")
    set(definition_files "")
    set(component_files "")
    foreach(template_file IN LISTS template_files)
        cmake_path(GET template_file FILENAME generated_name)
        if(generated_name MATCHES "^_")
            continue()
        endif()
        cmake_path(REMOVE_EXTENSION generated_name LAST_ONLY)
        if(generated_name MATCHES "{component}")
            list(APPEND component_files "${arg_OUTPUT_DIRECTORY}/${generated_name}")
            continue()
        endif()
        list(APPEND generated_outputs "${arg_OUTPUT_DIRECTORY}/${generated_name}")
        if(generated_name MATCHES "\\.c$")
            list(APPEND definition_files "${arg_OUTPUT_DIRECTORY}/${generated_name}")
        endif()
    endforeach()
    if(NOT generated_outputs)
        message(FATAL_ERROR "ddd_generate: every template in \"${arg_TEMPLATE_DIRECTORY}\" is a helper or a "
                            "{component} template, so no file can be declared as an output of the generation.")
    endif()
    if(NOT definition_files)
        message(FATAL_ERROR "ddd_generate: no template in \"${arg_TEMPLATE_DIRECTORY}\" renders a .c file. The "
                            "definitions of the global variables have to be compiled into the image, so one "
                            "template must produce a source file (for example ddd_globals.c.jinja2).")
    endif()
    # Whether C is enabled where they are compiled is read once this directory is done (_ddd_add_generation).
    set_property(TARGET ${image} PROPERTY DDD_DEFINITION_FILES "${definition_files}")
    set_property(TARGET ${image} PROPERTY DDD_TEMPLATE_DIRECTORY "${arg_TEMPLATE_DIRECTORY}")
    # What the templates render under names known now, so that a component whose file would be one of them is
    # refused by name (_ddd_add_generation), rather than by ninja, which only says that a file is declared twice, or by
    # the tool when make runs it, which names the file and not the component.
    set_property(TARGET ${image} PROPERTY DDD_TEMPLATE_OUTPUTS "${generated_outputs}")

    if(NOT arg_NO_A2L)
        set(a2l_file "${arg_OUTPUT_DIRECTORY}/${arg_NAME}.a2l")
        # Written before the link, or after it by the step below; the property names it either way.
        if(NOT a2l_after_the_link)
            list(APPEND generated_outputs "${a2l_file}")
        endif()
        set_property(TARGET ${image} PROPERTY DDD_A2L "${a2l_file}")
    endif()

    # The dictionary every artefact above is generated from, written beside them: what a template author reads to see
    # what the templates receive, and what a delivery archives for a later "ddd compare". "generate" writes it itself,
    # in the same write as the artefacts: one analysis and one report of its findings, and a run failing its checks
    # writes none of them, which leaves the last dictionary describing the artefacts still beside it. A file whose
    # content did not change is left untouched, as the artefacts are, so nothing depending on it runs again for nothing.
    # It is named like the a2l, after NAME or, with PROJECT, after the name inside that file.
    if(NOT arg_NO_DICTIONARY)
        set(dictionary_file "${arg_OUTPUT_DIRECTORY}/${arg_NAME}.dictionary.json")
        list(APPEND generated_outputs "${dictionary_file}")
        list(APPEND generate_options --dictionary "${dictionary_file}")
        set_property(TARGET ${image} PROPERTY DDD_DICTIONARY "${dictionary_file}")
    endif()

    # What a step is declared to produce. Under Ninja the files themselves: ninja looks at each again once the step has
    # run, so a file the run left as it was is no newer than before, and nothing compiled from it is compiled again.
    # A Makefile generator has nothing of the kind. There a run that changed nothing left the first file older than the
    # description that ran it, so every build after ran the generation again, and after each run CMake touched every
    # other file - ddd_types.h among them, which every component header includes, so every component compiled again.
    # So there a stamp in the output directory is the step's one output, touched by each run that succeeds, and each of
    # the files has a rule of its own (_ddd_files_of_a_step); a step that fails leaves the stamp as it was, and runs
    # again at the next build.
    set(stamped FALSE)
    if(NOT CMAKE_GENERATOR MATCHES "^Ninja")
        set(stamped TRUE)
    endif()
    if(stamped)
        set(generation_outputs "${arg_OUTPUT_DIRECTORY}/ddd-generation.stamp")
        set(generation_touch COMMAND "${CMAKE_COMMAND}" -E touch "${generation_outputs}")
    else()
        set(generation_outputs ${generated_outputs})
        set(generation_touch "")
    endif()

    # The command is added once this directory is done, when the components the image links are known by name; what it
    # runs, produces and depends on is settled here.
    set_property(TARGET ${image} PROPERTY DDD_GENERATION_OUTPUTS ${generation_outputs})
    set_property(TARGET ${image} PROPERTY DDD_GENERATION_COMMAND
                 ${DDD_EXECUTABLE} generate ${artefact} "${project_file}"
                 --output-dir "${arg_OUTPUT_DIRECTORY}"
                 --template-dir "${arg_TEMPLATE_DIRECTORY}" ${generate_options})
    set_property(TARGET ${image} PROPERTY DDD_GENERATION_TOUCH ${generation_touch})
    set_property(TARGET ${image} PROPERTY DDD_GENERATION_DEPENDS
                 "${project_file}" ${source_list} ${descriptions} ${plugin_files} ${arg_DEPENDS}
                 ${fragment_dependency} ${every_template} "${template_list}" "${DDD_EXECUTABLE}")
    set_property(TARGET ${image} PROPERTY DDD_COMPONENT_FILES "${component_files}")
    # Deferred, and deferred once more when its turn comes: it follows the calls that the project defers itself, which
    # may register a component or link it.
    cmake_language(EVAL CODE "cmake_language(DEFER CALL cmake_language DEFER CALL "
                             "_ddd_add_generation [==[${image}]==])")
    # And once the top directory is done, every link of the image known, the collected mode checks that the image
    # reaches no component the generation was added without.
    if(NOT arg_PROJECT)
        cmake_language(EVAL CODE "cmake_language(DEFER DIRECTORY [==[${CMAKE_SOURCE_DIR}]==] CALL "
                                 "cmake_language DEFER CALL _ddd_refuse_late_links [==[${image}]==])")
    endif()
    add_custom_target(${image_stem}_ddd_generation DEPENDS ${generation_outputs})
    if(stamped)
        _ddd_files_of_a_step("${generated_outputs}" ${image_stem}_ddd_generation)
        # Cleaned with the target that runs the step: a clean takes the outputs of the rules of the targets that read
        # them, and no target reads these but by the rule above, which a clean passes over.
        set_property(TARGET ${image_stem}_ddd_generation PROPERTY ADDITIONAL_CLEAN_FILES ${generated_outputs})
    endif()

    # ADDRESSES_FROM_IMAGE and ADDRESS_MAP: the a2l is written once the image is linked, by a second run reading every
    # address it carries out of the image's debug information, or out of the map - which a step of the project's
    # extracts from the image after the link, a POST_BUILD command running before anything that depends on the image
    # - so that one build gives the complete a2l of the image it linked, and no second build has to read it. The run
    # depends on the image and on what the project is read from, and on the map as well, which a project may write
    # otherwise - not on the templates or DEPENDS, which are the c's inputs, not the a2l's - so it runs again whenever
    # the image relinks or a description changes, and never otherwise: under a Makefile generator a stamp is its one
    # output, as it is the generation's, and the a2l has a rule of its own. It writes into the directory the run before
    # the link wrote, whose manifest keeps each run from taking back the files of the other. STRICT and SEVERITY apply
    # to it as to that run, so that under STRICT a symbol the image cannot place, or the map leaves out, stops the build
    # rather than shipping an a2l with an address of 0; and BYTE_ORDER is its alone, held to the byte order an image
    # states.
    if(a2l_after_the_link)
        set(a2l_options "${common_options}")
        if(arg_BYTE_ORDER)
            list(APPEND a2l_options --byte-order ${arg_BYTE_ORDER})
        endif()
        if(arg_A2L_MODULE_FRAGMENT)
            list(APPEND a2l_options --a2l-module-fragment "${arg_A2L_MODULE_FRAGMENT}")
        endif()
        if(arg_ADDRESSES_FROM_IMAGE)
            set(address_source --image "$<TARGET_FILE:${image}>")
            set(map_dependency "")
            set(reading "Reading the addresses of the a2l out of ${image}")
        else()
            set(address_source --address-map "${arg_ADDRESS_MAP}")
            set(map_dependency "${arg_ADDRESS_MAP}")
            set(reading "Reading the addresses of the a2l out of the address map of ${image}")
        endif()
        if(stamped)
            set(a2l_outputs "${arg_OUTPUT_DIRECTORY}/ddd-a2l.stamp")
            set(a2l_touch COMMAND "${CMAKE_COMMAND}" -E touch "${a2l_outputs}")
        else()
            set(a2l_outputs "${a2l_file}")
            set(a2l_touch "")
        endif()
        add_custom_command(OUTPUT ${a2l_outputs}
                           COMMAND ${DDD_EXECUTABLE} generate a2l "${project_file}"
                                   --output-dir "${arg_OUTPUT_DIRECTORY}"
                                   ${address_source} ${a2l_options}
                           ${a2l_touch}
                           DEPENDS ${image} ${map_dependency} ${arg_A2L_MODULE_FRAGMENT} "${project_file}"
                                   ${source_list} ${descriptions} ${plugin_files}
                                   "${DDD_EXECUTABLE}"
                           COMMENT "${reading}"
                           COMMAND_EXPAND_LISTS
                           VERBATIM)
        add_custom_target(${image_stem}_ddd_a2l ALL DEPENDS ${a2l_outputs})
        if(stamped)
            _ddd_files_of_a_step("${a2l_file}" ${image_stem}_ddd_a2l)
            set_property(TARGET ${image_stem}_ddd_a2l PROPERTY ADDITIONAL_CLEAN_FILES "${a2l_file}")
        endif()
    endif()

    # The generated headers are exposed through an interface library, so that a component can include its interface
    # header without knowing where the image put it. The custom target bridges the build order across directories: a
    # consumer never compiles before the generation ran. There is no cycle to fear here - unlike a tool reading the
    # compiled objects, DDD only reads the description files, so a component may depend on the generation and still
    # be part of the link closure that produced it.
    add_library(${image_stem}_ddd_headers INTERFACE)
    target_include_directories(${image_stem}_ddd_headers INTERFACE "${arg_OUTPUT_DIRECTORY}")
    add_dependencies(${image_stem}_ddd_headers ${image_stem}_ddd_generation)
    set_property(TARGET ${image_stem}_ddd_headers PROPERTY DDD_IMAGE ${image})
    set_property(TARGET ${image_stem}_ddd_headers PROPERTY DDD_OUTPUT "${arg_OUTPUT_DIRECTORY}")

    # ddd_types.h includes the headers declaring the external types, so the generated headers cannot be compiled by
    # the include directory alone: in the collected mode this target also carries the interface compile usage of
    # every registered component - include directories, compile definitions and compile options, but never link
    # edges - so that a header an external type names is found *and read the way the component reads it* without
    # further wiring. The includes alone would not be safe: a hand written header may change its layout under the
    # component's interface flags, and a file compiled without them finds every header, compiles cleanly, and lays
    # the variables out differently than the image using them - the failure that compiles. Carrying this here rather
    # than on each consumer is what keeps the integration a two-liner: linking <stem>_ddd_headers is enough, and a
    # file including a generated header never has to mirror the flags of a component it does not otherwise know
    # about. Each $<TARGET_PROPERTY:...> resolves transitively over the component's own interface link closure, and
    # a component publishing nothing expands to an empty entry, which every one of these properties drops at
    # generate time. PROPAGATE_HEADERS below links this target back into the components, so the reference runs both
    # ways; that is not a cycle, because the transitive evaluation visits each target once. LINK_LIBRARIES remains
    # for the hand written PROJECT mode and for what no description implies, such as a header the project's own
    # templates include.
    #
    # What is registered after this call is carried as well, where the image links it: _ddd_serve_late_component.
    _ddd_get_property(registered GLOBAL PROPERTY DDD_COMPONENT_TARGETS)
    list(REMOVE_DUPLICATES registered)
    set_property(TARGET ${image} PROPERTY DDD_STEM ${image_stem})
    _ddd_get_property(images GLOBAL PROPERTY DDD_GENERATED_IMAGES)
    list(LENGTH images number)
    set_property(TARGET ${image} PROPERTY DDD_NUMBER ${number})
    set_property(GLOBAL APPEND PROPERTY DDD_GENERATED_IMAGES ${image})
    _ddd_await_packages()
    if(NOT arg_PROJECT)
        list(LENGTH registered count)
        set_property(TARGET ${image} PROPERTY DDD_REGISTERED_BEFORE ${count})
        foreach(component IN LISTS registered)
            target_include_directories(${image_stem}_ddd_headers INTERFACE
                                       "$<TARGET_PROPERTY:${component},INTERFACE_INCLUDE_DIRECTORIES>")
            target_compile_definitions(${image_stem}_ddd_headers INTERFACE
                                       "$<TARGET_PROPERTY:${component},INTERFACE_COMPILE_DEFINITIONS>")
            target_compile_options(${image_stem}_ddd_headers INTERFACE
                                   "$<TARGET_PROPERTY:${component},INTERFACE_COMPILE_OPTIONS>")
        endforeach()
    endif()

    # The single definition file is compiled as an object library, so that every variable really ends up in the
    # image: a static library would drop the members whose symbols nobody references, and a measurement written only
    # by the calibration tool has no referencing code at all. That answers an archive's selective pull and not the
    # linker's --gc-sections, which drops the same objects: the example template's DDD_RETAIN is what a project sets.
    add_library(${image_stem}_ddd_globals OBJECT ${definition_files})
    # The compile usage the definition file needs - the external type headers, read under the flags of the component
    # that declares them - reaches it through <stem>_ddd_headers, which it links below like any other consumer of
    # the generated headers.
    if(arg_LINK_LIBRARIES)
        target_link_libraries(${image_stem}_ddd_globals PRIVATE ${arg_LINK_LIBRARIES})
    endif()
    target_link_libraries(${image_stem}_ddd_globals PUBLIC ${image_stem}_ddd_headers)
    target_link_libraries(${image} PRIVATE ${image_stem}_ddd_globals)

    # What was registered between the call of an earlier image and this one was late for that image alone: the headers
    # generated here carry its usage from now on. With PROJECT they do not, and the links are asked for what the headers
    # of that image say of it, as they are whenever something is registered later.
    _ddd_get_property(registered_late GLOBAL PROPERTY DDD_REGISTERED_LATE)
    if(arg_PROJECT AND registered_late)
        _ddd_ask_the_links(${image})
    endif()

    # Every component registered so far gets the generated headers, and the compile usage they need to be read, which is
    # what makes the integration a two-liner on the component side: add the library, register its description, include
    # "<Component>.h". One registered after this call gets them where the image links it: _ddd_serve_late_component.
    #
    # "Registered so far" is wider than the link closure of this image: a component that this image does not link
    # still receives <stem>_ddd_headers, and with it the compile usage collected above. That is deliberate rather
    # than harmless. ddd_types.h carries the external includes of the whole project and every component header
    # includes it, so a component parses every external type header whether it declares one or not; reading those
    # headers under other flags than the image does would lay the types out differently - the failure that compiles.
    # The price is that a component also compiles under compile definitions and compile options it never asked for,
    # and unlike an unused include path those are not inert. A project whose components disagree about such a flag
    # has to settle it itself, because this call cannot. It is also why a second image has to opt out rather than
    # being silently merged into the first.
    if(NOT arg_NO_PROPAGATE_HEADERS)
        # Two images would hand two different sets of headers to the same components: a component's interface header
        # depends on the link closure it was generated for, so whichever include directory came first would silently
        # win. A project with several images has to say which headers each component is compiled against.
        _ddd_get_property(propagated_by GLOBAL PROPERTY DDD_HEADERS_PROPAGATED)
        if(propagated_by)
            message(FATAL_ERROR
                    "ddd_generate: the components already compile against the headers generated for "
                    "\"${propagated_by}\"; \"${image}\" cannot hand them a second set without making their include "
                    "order ambiguous. Give NO_PROPAGATE_HEADERS to *both* \"${propagated_by}\" and \"${image}\", and "
                    "link the wanted <stem>_ddd_headers into each component explicitly - propagating from only one "
                    "of the two leaves that same ambiguity in place, because the call that propagates hands its "
                    "headers to every component registered before it rather than to the ones its image links.")
        endif()
        set_property(GLOBAL PROPERTY DDD_HEADERS_PROPAGATED "${image}")
        foreach(component IN LISTS registered)
            get_target_property(component_type ${component} TYPE)
            if(component_type STREQUAL "INTERFACE_LIBRARY")
                target_link_libraries(${component} INTERFACE ${image_stem}_ddd_headers)
            else()
                target_link_libraries(${component} PRIVATE ${image_stem}_ddd_headers)
            endif()
        endforeach()
    endif()

    # Checking is part of generating - the generator refuses to write anything when the interfaces disagree - but a
    # separate target lets a ci job run the check without producing artefacts.
    add_custom_target(${image_stem}_ddd_check
                      COMMAND ${DDD_EXECUTABLE} check "${project_file}" ${common_options}
                      DEPENDS "${project_file}" ${descriptions}
                      COMMENT "Checking the data dictionary of ${image}"
                      COMMAND_EXPAND_LISTS
                      VERBATIM)

    # The table of the image's variables, out of the same project description and under the same severity policy as the
    # generation: the project names the plugins its components' blocks belong to and knows every producer and consumer,
    # which a component listed on its own cannot. USES_TERMINAL puts the table straight on the console rather than
    # through the build tool's buffered output.
    add_custom_target(${image_stem}_ddd_list
                      COMMAND ${DDD_EXECUTABLE} list "${project_file}" ${common_options}
                      DEPENDS "${project_file}" ${descriptions}
                      COMMENT "Listing the data dictionary of ${image}"
                      USES_TERMINAL
                      COMMAND_EXPAND_LISTS
                      VERBATIM)
endfunction()
