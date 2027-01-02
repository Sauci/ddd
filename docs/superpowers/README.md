# Designs and plans

A design says what a change to DDD is to do, and why. A plan says in which steps it is to be
built. Each records what was decided when it was written, and neither is kept up with the code.

What holds today is written elsewhere:

- [`SPEC.md`](../../SPEC.md) says what DDD does.
- [The documentation](https://sauci.github.io/ddd/latest/) says how to use it, and how to change
  it.
- [`CHANGELOG.md`](../../CHANGELOG.md) says what each release changed.

This page is the one place that says whether a record was carried out, so every design points
here and states no status of its own. A new record adds its row at the end of its table. The cell
of its pull request is filled when that pull request is merged: an empty cell says that the work
is not on `master` yet. A directory beside a record, named after it, holds its pictures and
mockups.

## Designs, each with its plan

| Date | Design | Plan | Pull request |
| --- | --- | --- | --- |
| 2026-09-02 | [XCP measurement rasters](specs/2026-09-02-xcp-measurement-rasters-design.md) | [plan](plans/2026-09-02-xcp-measurement-rasters.md) | none: commits `0a3519a2` to `a86b0116` on `master`, 2026-09-02 to 2026-09-03 |
| 2026-09-03 | [Object identity across deliveries](specs/2026-09-03-object-identity-design.md) | [plan](plans/2026-09-03-object-identity.md) | none: commits `8acd4b4c` to `c2ae0221` on `master`, 2026-09-03 to 2026-09-04 |
| 2026-09-04 | [Plugins](specs/2026-09-04-plugins-design.md) | [plan](plans/2026-09-04-plugins.md) | [#5](https://github.com/Sauci/ddd/pull/5), merged 2026-09-04 |
| 2026-09-05 | [Plugins in the build](specs/2026-09-05-plugins-in-the-build-design.md) | [plan](plans/2026-09-05-plugins-in-the-build.md) | [#11](https://github.com/Sauci/ddd/pull/11), merged 2026-09-05 |
| 2026-09-10 | [String conversion](specs/2026-09-10-string-conversion-design.md) | [plan](plans/2026-09-10-string-conversion.md) | [#29](https://github.com/Sauci/ddd/pull/29), merged 2026-09-10 |
| 2026-09-17 | [Web GUI](specs/2026-09-17-web-gui-design.md) | [plan](plans/2026-09-17-web-gui-skeleton.md) | [#45](https://github.com/Sauci/ddd/pull/45), merged 2026-09-18. This plan and pull request are its first milestone; the GUI's designs after it carry the later ones |
| 2026-09-18 | [The module graph](specs/2026-09-18-module-graph-design.md) | [plan](plans/2026-09-18-module-graph.md) | [#47](https://github.com/Sauci/ddd/pull/47) into another branch, then [#50](https://github.com/Sauci/ddd/pull/50) into `master`, merged 2026-09-18 |
| 2026-09-18 | [Units in the GUI](specs/2026-09-18-gui-units-design.md) | [plan](plans/2026-09-18-gui-units.md) | [#49](https://github.com/Sauci/ddd/pull/49), merged 2026-09-19 |
| 2026-09-19 | [The project's units in the GUI](specs/2026-09-19-gui-units-project-design.md) | [plan](plans/2026-09-19-gui-units-project.md) | [#51](https://github.com/Sauci/ddd/pull/51), merged 2026-09-20 |
| 2026-09-20 | [The other keys in the GUI](specs/2026-09-20-gui-other-keys-design.md) | [plan](plans/2026-09-20-gui-other-keys.md) | [#52](https://github.com/Sauci/ddd/pull/52), merged 2026-09-22 |
| 2026-09-22 | [Findings you can act on](specs/2026-09-22-gui-findings-design.md) | [plan](plans/2026-09-22-gui-findings.md) | [#53](https://github.com/Sauci/ddd/pull/53), merged 2026-09-22 |
| 2026-09-22 | [Undo in the GUI](specs/2026-09-22-gui-undo-design.md) | [plan](plans/2026-09-22-gui-undo.md) | [#55](https://github.com/Sauci/ddd/pull/55), merged 2026-09-22 |
| 2026-09-22 | [Types in the GUI](specs/2026-09-22-gui-types-design.md) | [plan](plans/2026-09-22-gui-types.md) | [#56](https://github.com/Sauci/ddd/pull/56), merged 2026-09-23 |
| 2026-09-23 | [Adding and removing declarations](specs/2026-09-23-gui-declarations-design.md) | [plan](plans/2026-09-23-gui-declarations.md) | [#57](https://github.com/Sauci/ddd/pull/57), merged 2026-09-23 |
| 2026-09-23 | [A curve's numbers](specs/2026-09-23-gui-values-design.md) | [plan](plans/2026-09-23-gui-values.md) | [#58](https://github.com/Sauci/ddd/pull/58), merged 2026-09-24 |
| 2026-09-23 | [Point counts stored ahead of a table](specs/2026-09-23-record-layouts-design.md) | [plan](plans/2026-09-23-record-layouts.md) | [#59](https://github.com/Sauci/ddd/pull/59), merged 2026-09-24 |
| 2026-09-24 | [Pasting a table into the values grid](specs/2026-09-24-gui-paste-design.md) | [plan](plans/2026-09-24-gui-paste.md) | [#61](https://github.com/Sauci/ddd/pull/61), merged 2026-09-24 |
| 2026-09-25 | [Plotting an object's values](specs/2026-09-25-gui-plots-design.md) | [plan](plans/2026-09-25-gui-plots.md) | [#63](https://github.com/Sauci/ddd/pull/63), merged 2026-09-25 |
| 2026-09-25 | [Fixing a disagreement from its finding](specs/2026-09-25-gui-mismatch-fix-design.md) | [plan](plans/2026-09-25-gui-mismatch-fix.md) | [#64](https://github.com/Sauci/ddd/pull/64), merged 2026-09-26 |
| 2026-09-26 | [Comparing a delivery in the browser](specs/2026-09-26-gui-compare-design.md) | [plan](plans/2026-09-26-gui-compare.md) | [#65](https://github.com/Sauci/ddd/pull/65), merged 2026-09-27 |
| 2026-09-27 | [Constants in the GUI](specs/2026-09-27-gui-constants-design.md) | [plan](plans/2026-09-27-gui-constants.md) | [#67](https://github.com/Sauci/ddd/pull/67), merged 2026-09-27 |
| 2026-09-27 | [Sections in the GUI](specs/2026-09-27-gui-sections-design.md) | [plan](plans/2026-09-27-gui-sections.md) | [#69](https://github.com/Sauci/ddd/pull/69), merged 2026-09-28 |
| 2026-09-28 | [Rasters in the GUI](specs/2026-09-28-gui-rasters-design.md) | [plan](plans/2026-09-28-gui-rasters.md) | [#71](https://github.com/Sauci/ddd/pull/71), merged 2026-09-29 |
| 2026-09-29 | [The project's files in the GUI](specs/2026-09-29-gui-files-design.md) | [plan](plans/2026-09-29-gui-files.md) | [#73](https://github.com/Sauci/ddd/pull/73), merged 2026-09-30 |
| 2026-09-30 | [Toolbox: from ELF](specs/2026-09-30-toolbox-from-elf-design.md) | [plan](plans/2026-09-30-toolbox-from-elf.md) | [#74](https://github.com/Sauci/ddd/pull/74), merged 2026-10-01 |
| 2026-09-30 | [Large projects in the GUI](specs/2026-09-30-gui-large-projects-design.md) | [plan](plans/2026-09-30-gui-large-projects.md) | [#77](https://github.com/Sauci/ddd/pull/77), merged 2026-10-05 |
| 2026-10-02 | [`ddd generate a2l --image`: addresses straight out of the linked image](specs/2026-10-02-addresses-from-image-design.md) | [plan](plans/2026-10-02-addresses-from-image.md) | [#78](https://github.com/Sauci/ddd/pull/78), merged 2026-10-06 |
| 2026-10-05 | [The security review of the GUI](specs/2026-10-05-gui-security-design.md) | [plan](plans/2026-10-05-gui-security.md) | [#79](https://github.com/Sauci/ddd/pull/79), merged 2026-10-07 |
| 2026-10-07 | [The GUI's token out of the cookie](specs/2026-10-07-gui-token-out-of-cookie-design.md) | [plan](plans/2026-10-07-gui-token-out-of-cookie.md) | [#80](https://github.com/Sauci/ddd/pull/80), merged 2026-10-07 |
| 2026-10-07 | [The GUI's journeys on every platform](specs/2026-10-07-gui-journeys-every-platform-design.md) | [plan](plans/2026-10-07-gui-journeys-every-platform.md) | [#81](https://github.com/Sauci/ddd/pull/81), merged 2026-10-08 |
| 2026-10-08 | [The GUI's journeys for every reader action](specs/2026-10-08-gui-journeys-every-action-design.md) | [plan](plans/2026-10-08-gui-journeys-every-action.md) | [#82](https://github.com/Sauci/ddd/pull/82), merged 2026-10-13 |
| 2026-10-21 | [The GUI's journeys for the remaining reader actions](specs/2026-10-21-gui-journeys-remaining-design.md) | [plan](plans/2026-10-21-gui-journeys-remaining.md), and its [pre-flight](plans/2026-10-21-gui-journeys-remaining-preflight.md) | [#83](https://github.com/Sauci/ddd/pull/83), merged 2026-10-23 |
| 2026-12-23 | [Bitfield members in the a2l](specs/2026-12-23-a2l-bitfields-design.md) | [plan](plans/2026-12-23-a2l-bitfields.md) | [#107](https://github.com/Sauci/ddd/pull/107), merged 2026-12-24 |
| 2026-12-24 | [Table conversions](specs/2026-12-24-table-conversion-design.md) | [plan](plans/2026-12-24-table-conversion.md) | [#109](https://github.com/Sauci/ddd/pull/109), merged 2026-12-24 |

## Plans with no design

Each answers a review, named here by its date.

| Date | Answers the review of | Plan | Pull request |
| --- | --- | --- | --- |
| 2026-09-08 | 2026-09-08 | [Language server: Windows URIs, buffer-based edits, trust boundary - Implementation Plan](plans/2026-09-08-lsp-windows-uris-buffers-trust.md) | [#18](https://github.com/Sauci/ddd/pull/18), merged 2026-09-09 |
| 2026-09-08 | 2026-09-08 | [Specification catch-up - Implementation Plan](plans/2026-09-08-spec-catch-up.md) | [#19](https://github.com/Sauci/ddd/pull/19), merged 2026-09-09 |
| 2026-09-08 | 2026-09-08 | [Dropped declarations are marked, not erased - Implementation Plan](plans/2026-09-08-dropped-declarations-are-marked.md) | [#20](https://github.com/Sauci/ddd/pull/20), merged 2026-09-09 |
| 2026-09-08 | 2026-09-08 | [The command line reports its findings before any step that can fail - Implementation Plan](plans/2026-09-08-cli-reports-before-writing.md) | [#21](https://github.com/Sauci/ddd/pull/21), merged 2026-09-09 |
| 2026-09-08 | 2026-09-08 | [A dangling reference drops the referring object - Implementation Plan](plans/2026-09-08-dangling-references-are-dropped.md) | [#22](https://github.com/Sauci/ddd/pull/22), merged 2026-09-09 |
| 2026-09-09 | 2026-09-08 | [A reference into another component's local object is a use - Implementation Plan](plans/2026-09-09-local-reference-is-a-use.md) | [#23](https://github.com/Sauci/ddd/pull/23), merged 2026-09-09 |
| 2026-09-09 | 2026-09-08 | [Core robustness - Implementation Plan](plans/2026-09-09-core-robustness.md) | [#24](https://github.com/Sauci/ddd/pull/24), merged 2026-09-09 |
| 2026-09-09 | 2026-09-08 | [Plugin boundary - Implementation Plan](plans/2026-09-09-plugin-boundary.md) | [#25](https://github.com/Sauci/ddd/pull/25), merged 2026-09-10 |
| 2026-09-09 | 2026-09-08 | [Documentation corrections - Implementation Plan](plans/2026-09-09-docs-corrections.md) | [#26](https://github.com/Sauci/ddd/pull/26), merged 2026-09-10 |
| 2026-09-09 | 2026-09-08 | [Listing commands and the enum double report - Implementation Plan](plans/2026-09-09-listing-commands.md) | [#27](https://github.com/Sauci/ddd/pull/27), merged 2026-09-10 |
| 2026-09-16 | 2026-09-15 | [Fixing the complete review of 2026-09-15](plans/2026-09-16-review-fixes.md) | [#34](https://github.com/Sauci/ddd/pull/34) to [#42](https://github.com/Sauci/ddd/pull/42), merged 2026-09-17 |
| 2026-11-10 | 2026-11-03 | [Fixing the complete review of 2026-11-03](plans/2026-11-10-review-fixes.md) | [#84](https://github.com/Sauci/ddd/pull/84) to [#106](https://github.com/Sauci/ddd/pull/106), merged from 2026-11-15 on |
| 2026-12-25 | 2026-12-24 | [Correcting the specification after its review of 2026-12-24](plans/2026-12-25-spec-review-fixes.md) | [#110](https://github.com/Sauci/ddd/pull/110), merged 2026-12-25 |
| 2026-12-25 | 2026-12-25 | [Pairing the variables of two deliveries](plans/2026-12-25-compare-pairs-variables.md) | [#111](https://github.com/Sauci/ddd/pull/111), merged 2026-12-25 |
| 2026-12-25 | 2026-12-25 | [One enum, one list of enumerators](plans/2026-12-25-one-enum-one-list.md) | [#112](https://github.com/Sauci/ddd/pull/112), merged 2026-12-26 |
| 2026-12-26 | 2026-12-25 | [Reading the images clang writes](plans/2026-12-26-clang-images.md) | [#113](https://github.com/Sauci/ddd/pull/113), merged 2026-12-26 |
| 2026-12-26 | 2026-12-25 | [Warning of an `extern` of another type](plans/2026-12-26-externs-of-another-type.md) | [#114](https://github.com/Sauci/ddd/pull/114), merged 2026-12-26 into the branch of [#113](https://github.com/Sauci/ddd/pull/113); on `master` with the plan below |
| 2026-12-26 | 2026-12-25 | [Giving no address of another variable](plans/2026-12-26-address-of-another.md) | [#115](https://github.com/Sauci/ddd/pull/115), merged 2026-12-27 |
| 2026-12-27 | 2026-12-25 | [Writing over no file a run read](plans/2026-12-27-files-a-run-reads.md) | [#116](https://github.com/Sauci/ddd/pull/116), merged 2026-12-27 |
| 2026-12-27 | 2026-12-25 | [Two faults of the CMake module](plans/2026-12-27-cmake-late-components-and-own-files.md) | [#117](https://github.com/Sauci/ddd/pull/117), merged 2026-12-28 |
| 2026-12-28 | 2026-12-27 | [A vendor's default header found before the project's own](plans/2026-12-28-cmake-system-include-directories.md) | [#118](https://github.com/Sauci/ddd/pull/118), merged 2026-12-29 |
| 2026-12-29 | 2026-12-25 | [The Compare tab says what the commands say](plans/2026-12-29-compare-tab-verdict.md) | [#119](https://github.com/Sauci/ddd/pull/119), merged 2026-12-30 |
| 2026-12-30 | 2026-12-28 | [The module tested with the oldest CMake it takes](plans/2026-12-30-oldest-cmake.md) | [#120](https://github.com/Sauci/ddd/pull/120), merged 2026-12-30 |
| 2026-12-30 | 2026-12-25 | [A constant's rename that reads a condition as a preprocessor does](plans/2026-12-30-rename-in-conditions.md) | [#121](https://github.com/Sauci/ddd/pull/121), merged 2026-12-30 |
| 2026-12-30 | 2026-12-25 | [A condition that holds a character C does not take](plans/2026-12-30-characters-in-conditions.md) | [#122](https://github.com/Sauci/ddd/pull/122), merged 2026-12-30 |
| 2026-12-30 | 2026-12-25 | [A key written `null` is a key left out](plans/2026-12-30-null-beside-a-typename.md) | [#123](https://github.com/Sauci/ddd/pull/123), merged 2026-12-31 |
| 2026-12-31 | 2026-12-25 | [A leftover key named like its object's kind hides nothing](plans/2026-12-31-keys-named-like-a-kind.md) | [#124](https://github.com/Sauci/ddd/pull/124), merged 2026-12-31 |
| 2026-12-31 | 2026-12-25 | [What a rule refuses is told at the key it is about](plans/2026-12-31-findings-at-their-key.md) | [#125](https://github.com/Sauci/ddd/pull/125), merged 2026-12-31 |
| 2026-12-31 | 2026-12-25 | [One warning for a variable the image holds otherwise](plans/2026-12-31-one-mismatch-per-variable.md) | [#126](https://github.com/Sauci/ddd/pull/126), merged 2026-12-31 |
| 2026-12-31 | 2026-12-25 | [A component compared alone says what it was not shown](plans/2026-12-31-a-component-compared-alone.md) | [#127](https://github.com/Sauci/ddd/pull/127), merged 2026-12-31 |
| 2026-12-31 | 2026-12-25 | [What a plugin refuses of an object of a kind is told at the key the file has](plans/2026-12-31-a-plugins-own-kinds.md) | [#129](https://github.com/Sauci/ddd/pull/129), merged 2027-01-01 |
| 2027-01-01 | 2026-12-25 | [Each value that a plugin reads in one text is told](plans/2027-01-01-several-values-of-one-text.md) | [#130](https://github.com/Sauci/ddd/pull/130), merged 2027-01-01 |
| 2027-01-01 | 2027-01-01 | [Two faults of the CMake module](plans/2027-01-01-two-faults-of-the-cmake-module.md) | [#131](https://github.com/Sauci/ddd/pull/131), merged 2027-01-01 |
| 2027-01-01 | 2027-01-01 | [Seven small faults of the second review](plans/2027-01-01-seven-small-faults.md) | [#132](https://github.com/Sauci/ddd/pull/132), merged 2027-01-02 |
| 2027-01-02 | 2027-01-01 | [No outdated finding in the editor](plans/2027-01-02-no-outdated-finding-in-the-editor.md) |  |
