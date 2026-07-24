# README Go v0 Test Matrix

This matrix is an initial executable-specification index. Later development will
write each test before the corresponding target/production behavior.

Legend:

- **U**: unit test
- **I**: integration test
- **S**: checked-in snapshot or fixture comparison
- **P**: deterministic seeded/property-style test
- **M**: manual GitHub/browser validation

## Coordinates and model — Phase 2

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| COORD-001 | U | Parse and format every 9×9 point | Exact round-trip |
| COORD-002 | U | Parse `A9`, `A1`, and `J1` | `(0,0)`, `(8,0)`, and `(8,8)` |
| COORD-003 | U | Parse a coordinate containing column `I` | Rejected |
| COORD-004 | U | Parse row zero, row ten, and out-of-board columns | Rejected |
| COORD-005 | U | Local CLI receives lowercase and outer whitespace | Normalized to canonical uppercase |
| COORD-006 | U | Public issue parser receives non-canonical coordinate | `malformed_command` or `invalid_coordinate`, as applicable |
| COORD-007 | U | Round-trip boundaries on 13×13 and 19×19 | Exact, with `I` skipped |
| MODEL-001 | U | Construct a board of the wrong cell count | Rejected |
| MODEL-002 | U | Attempt to mutate board or position values | Immutable |
| MODEL-003 | U | Build accepted histories of lengths 0, 1, and 3 | Revisions 0, 1, and 3 |
| MODEL-004 | U | Unsupported live public board size | Application rejection before rendering |
| MODEL-005 | U | Komi `7`, `7.5`, `7.0`, `07.5`, negative | First two accepted; remaining forms rejected |
| CONFIG-001 | U | Load exact sandbox `[tool.readme-go]` fields | Typed trusted configuration |
| CONFIG-002 | U | Missing/unknown field, invalid repository/profile URL/asset version | Configuration rejected |
| SOURCE-001 | U | Issue-sourced move/pass with stable actor and issue IDs | Accepted metadata shape |
| SOURCE-002 | U | Owner-sourced resignation by configured owner | Accepted metadata shape |
| SOURCE-003 | U | Issue resignation, owner move/pass, wrong owner, or forbidden IDs | `invalid_state` |

Phase 2 local execution status: all `COORD-*`, `MODEL-*`, `CONFIG-*`, and
`SOURCE-*` cases pass across 22 unit tests. The package contains coordinate,
immutable model, and trusted-configuration foundations only; capture and
other move-transition behavior remain reserved for Phase 3.

## Groups, liberties, capture, and suicide — Phase 3

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| GROUP-001 | U | Single center stone | Four liberties |
| GROUP-002 | U | Single edge stone | Three liberties |
| GROUP-003 | U | Single corner stone | Two liberties |
| GROUP-004 | U | Orthogonally connected chain | One group |
| GROUP-005 | U | Diagonally adjacent stones | Separate groups |
| GROUP-006 | U | Group with shared empty neighbors | Shared liberties counted once |
| GROUP-007 | U | Neighboring play changes liberties | Updated exact set |
| CAPTURE-001 | U | Capture one center stone | Stone removed; capture delta one |
| CAPTURE-002 | U | Capture a multi-stone chain | Whole chain removed |
| CAPTURE-003 | U | One move captures two opponent groups | Both removed and counted once |
| CAPTURE-004 | U | Edge and corner captures | Correct removal |
| CAPTURE-005 | U | Adjacent opponent group retains a liberty | Group remains |
| SUICIDE-001 | U | Play into surrounded empty point without capture | `suicide` |
| SUICIDE-002 | U | Same apparent shape captures opponents first | Accepted |
| SUICIDE-003 | U | Connect to own multi-stone group with no liberties | `suicide` |
| TRANSITION-001 | U | Play occupied point | `occupied` |
| TRANSITION-002 | U | Accepted play | Turn alternates |
| TRANSITION-003 | U | Rejected play | Turn and every position field unchanged |

Phase 3 local execution status: all `GROUP-*`, `CAPTURE-*`, `SUICIDE-*`,
and `TRANSITION-*` cases pass across 22 rule tests. Additional symmetry and
deduplication checks verify White capture totals and ensure a captured group
adjacent on two sides is counted once. The full suite passes all 59 tests.

## Positional superko and replay — Phase 4

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| KO-001 | U | Immediate capture and ko recapture | Recapture rejected as `superko` |
| KO-002 | U | Ko threat and reply elsewhere, then recapture | Accepted only when complete board is new |
| KO-003 | U | Candidate equals a position older than previous board | `superko` |
| KO-004 | U | Synthetic longer-cycle fixture | Final repeating placement rejected |
| KO-005 | U | Rejected repetition | Original position and history unchanged |
| KO-006 | U | Pass with an existing ko history | Pass accepted; history retained |
| KO-007 | U | Position keys for equal boards in separate processes | Equal deterministic strings |
| KO-008 | U | Change player, pass count, captures, or revision only | Position key unchanged |
| KO-009 | U | Change board size or one cell | Position key changed |
| STATE-001 | U/S | Load and serialize state example | Canonical byte round-trip |
| STATE-002 | I | Replay legal history | Expected board, turn, captures, and revision |
| STATE-003 | U | Unknown schema, rules, top-level field, or move field | `invalid_state` |
| STATE-004 | U | Duplicate accepted issue ID | `invalid_state` |
| STATE-005 | U | Illegal move embedded in history | `invalid_state` |
| STATE-006 | U | Non-canonical game ID, komi, or coordinate | `invalid_state` |

Phase 4 local execution status: all `KO-*` and `STATE-*` cases pass across
17 tests. The deterministic key is based only on board size and row-major
cells; accepted placements extend immutable positional history, while passes
retain it. Strict JSON loading, byte-canonical serialization, and replay of
the checked-in example are covered. The full standard-library suite passes
all 76 tests.

## Completion, scoring, archive, and SGF — Phase 5

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| PASS-001 | U | First pass | Active, one pass, opponent to play |
| PASS-002 | U | Placement after first pass | Active, zero passes |
| PASS-003 | U | Second pass by a different GitHub account | Finished and scored |
| PASS-004 | U | Second pass by the first passer | `finish_requires_second_actor`; state unchanged |
| PASS-005 | U | Two immediate passes by different authors on empty board | Deterministic White win by komi |
| PASS-006 | U | First passer changes login but retains actor ID | Second pass still rejected |
| OWNER-RESIGN-001 | U/I | Owner-local command while Black to play | White wins by resignation |
| OWNER-RESIGN-002 | U/I | Owner-local command while White to play | Black wins by resignation |
| OWNER-RESIGN-003 | I | Wrong confirmed game/color or issue-routed resign | Rejected with no state change |
| TERMINAL-001 | U | Move, pass, or resign after finish | `game_over` |
| TERMINAL-002 | U | Move, pass, or resign after resignation | `game_over` |
| TERMINAL-003 | U | Historical command follows terminal command | `invalid_state` on replay |
| SCORE-001 | U | Empty board | No territory; White receives komi |
| SCORE-002 | U | Region bordered only by Black | Black owns every point in region |
| SCORE-003 | U | Region bordered only by White | White owns every point in region |
| SCORE-004 | U | Region touches both colors | Neutral |
| SCORE-005 | U | Region touches no stones | Neutral |
| SCORE-006 | U | Territory bounded partly by board edge | Edge does not neutralize ownership |
| SCORE-007 | U | Remaining Black and White stones | Each stone counts for its color |
| SCORE-008 | U | Apparently dead but uncaptured stone | Stone remains and affects ownership |
| SCORE-009 | U | Integer komi produces equal totals | `jigo` |
| SCORE-010 | U/S | Stable score serialization | Exact integer/half-point text |
| ARCHIVE-001 | I | Second pass finishes game | Current and archive JSON are byte-identical |
| ARCHIVE-002 | I | Owner-local resignation finishes game | JSON and SGF written in same plan |
| ARCHIVE-003 | I | Start new game while active | Rejected |
| ARCHIVE-004 | I | Start new game with reused ID | Rejected |
| ARCHIVE-005 | I | Start after verified archive | Fresh revision-zero current state |
| SGF-001 | U/S | Normal moves and pass | Correct colors, coordinates, and empty pass node |
| SGF-002 | U/S | Scored finish | Correct `RE` value |
| SGF-003 | U/S | Owner-local resignation | Correct `RE` and explanatory comment |
| SGF-004 | U | Login/comment contains SGF metacharacters | Correct escaping |
| SGF-005 | M | Open representative archive in OGS, Sabaki, or KifuPad | Valid sequence and result |

Phase 5 execution status: `PASS-*`, `OWNER-RESIGN-*`,
`TERMINAL-*`, `SCORE-*`, `ARCHIVE-*`, and `SGF-001` through `SGF-004`
pass across 33 new tests. Terminal status and results are derived by replay,
area totals use exact half-points, archive JSON matches terminal current JSON
byte-for-byte, and new-game rollover requires a verified prior archive.
The full automated standard-library suite passes all 109 tests. The
representative scored SGF also opened with the expected sequence and result
in KifuPad, satisfying `SGF-005`.

## Rendering — Phases 1 and 6

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| SPIKE-001 | U/S | Generate empty prototype twice | Byte-identical assets and Markdown |
| SPIKE-002 | U | Empty 9×9 prototype | 81 independent move URLs |
| SPIKE-003 | U | Midgame prototype | Occupied and unavailable points have no anchor |
| SPIKE-004 | U | Inspect generated URLs | Correct command, game, and revision |
| SPIKE-005 | M | Selected mosaic on GitHub | Evaluate every documented rendering gate |
| SPIKE-006 | U/M | Top-aligned HTML images | No inline-image baseline gap between rows |
| SPIKE-007 | M | Selected mosaic fails | Stop for owner review |
| ASSET-001 | U/S | Generate all v1 tile variants | Fixed filenames and hashes |
| ASSET-002 | U | Inspect corners, edges, interiors, and stars | Correct grid geometry |
| ASSET-003 | U | Inspect Black/White/last variants | Correct high-contrast pixels and marker |
| RENDER-001 | U | Empty active position | Every legal point linked |
| RENDER-002 | U | Occupied, suicide, and superko points | No links |
| RENDER-003 | U | Every active link | Current game ID and revision included |
| RENDER-004 | U/S | Active position | Correct player, turn, captures, last action |
| RENDER-005 | U/S | One-pass position | First passer named; prominent warning and confirm-finish label |
| RENDER-006 | U/S | Finished scored position | Result/archive links; no controls |
| RENDER-007 | U/S | Owner-locally resigned position | Resignation result; no controls |
| RENDER-008 | U | Linked/unlinked image alt text | Functional action/state descriptions |
| MARKER-001 | I | One valid marker pair | Outside bytes preserved exactly |
| MARKER-002 | I | Missing, duplicate, nested, or reversed markers | `invalid_readme_markers`; no write |
| MARKER-003 | I | Marker text appears mid-line | Not treated as a valid marker |
| RENDER-009 | I | `render --check` on current outputs | Exit 0 with no writes |
| RENDER-010 | I | Modify generated output | Check fails and reports stale path |
| RENDER-011 | U/S | Active position | No public resignation link |
| SCALE-001 | U | Enumerate 9×9, 13×13, and 19×19 prototype points | 81, 169, and 361 canonical coordinates with `I` skipped |
| SCALE-002 | U/S | Render stone-bearing fixtures at all three sizes | Correct dimensions, size-specific stars, stones, and last markers |
| SCALE-003 | U/M | Inspect static scale comparison on GitHub | 270 px, 390 px, and 570 px boards remain coherent without unexpected desktop wrapping |

Phase 1 execution status: `SPIKE-001` through `SPIKE-006` and `ASSET-001`
through `ASSET-003` pass. The published compact mosaic, independent links,
top-aligned rows, and assembled midgame board passed owner inspection.
`SPIKE-007` is not applicable because the selected mosaic passed.

Phase 6 execution status: `RENDER-001` through `RENDER-011` and
`MARKER-001` through `MARKER-003` pass across 17 new tests. Canonical replay
now drives every linked, occupied, suicidal, superko, pass-pending, paused,
finished, and resigned rendering state. Active, one-pass, scored, and
resigned sections have deterministic SHA-256 snapshots. The approved 50 PNG
tiles are present at the production asset path and match their original
hashes. The full automated standard-library suite passes all 126 tests.

Scale-comparison extension status: `SCALE-001` and `SCALE-002` pass locally.
The deterministic rendering-prototype page now includes static,
stone-bearing 9×9, 13×13, and 19×19 mosaics using the same 30 px tiles,
alongside the original interactive 9×9 fixtures. `SCALE-003` remains a
manual GitHub rendering check before the initial prototype artifacts are
removed.

## Issue parsing and application — Phase 7

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| ISSUE-001 | U | Valid move issue | Parsed canonical command |
| ISSUE-002 | U | Valid pass issue | Parsed pass |
| ISSUE-003 | U | Marked resign issue | `operator_only_command`; never routed to rules |
| ISSUE-004 | U | No command marker | `ignored`, exit 0, untouched |
| ISSUE-005 | U | Incorrect title for marked command | `malformed_command` |
| ISSUE-006 | U | Missing, duplicate, reversed, or unknown-version markers | Stable malformed/version rejection |
| ISSUE-007 | U | Unknown command/key, duplicate key, or extra block line | `malformed_command` |
| ISSUE-008 | U | Lowercase issue coordinate | Rejected as non-canonical |
| ISSUE-009 | U | CRLF generated body | Parsed after CRLF normalization |
| ISSUE-010 | U | Control characters or malicious markup | Rejected; never echoed |
| ISSUE-011 | U | Oversized marked title/body | `oversized_input` |
| ISSUE-012 | U | Missing event issue ID, actor ID/login, or repository | `malformed_event` |
| ISSUE-013 | U | Event repository differs from configuration | `repository_mismatch` |
| ISSUE-014 | U | Actor login contains controls or exceeds 100 characters | `malformed_event` |
| APP-001 | I | Valid synthetic move event | State and README advance together |
| APP-002 | I | Stale game ID | `stale_game`; no tracked byte changes |
| APP-003 | I | Stale revision | `stale_revision`; no tracked byte changes |
| APP-004 | I | Illegal current move | Exact rule rejection; no tracked byte changes |
| APP-005 | I | Accepted issue replayed | `duplicate`; no second move or write |
| APP-006 | I | Accepted archived issue replayed after new game | `duplicate` found before stale check |
| APP-007 | I | Checked-in play pause | `paused`; no tracked byte changes |
| APP-008 | I | Renderer raises during accepted plan | `render_failed`; all tracked bytes unchanged |
| APP-009 | I | Staged state fails replay validation | Error; all tracked bytes unchanged |
| APP-010 | I | Planned path escapes allowlist/root | Error; no write |
| APP-011 | I | Second pass from a different actor | State, README, JSON archive, and SGF updated together |
| APP-012 | I | Local and workflow-style CLI entry | Same application result and output bytes |
| APP-013 | I | Second pass from the first passer | `finish_requires_second_actor`; no tracked byte changes |
| EXIT-001 | I | Accepted, duplicate, ignored, rejected, internal error | Exit 0, 0, 0, 2, and 1 |

Phase 7 execution status: `ISSUE-001` through `ISSUE-014`, `APP-001`
through `APP-013`, and `EXIT-001` pass across 27 new tests. Strict parsing
accepts only the canonical v1 issue block, while application validation
performs duplicate lookup before pause and stale checks. Accepted commands
stage and replay-verify state, README, and any terminal archive outputs
before allowlisted replacement. The workflow-event and local-simulation
entry points return identical canonical results and output bytes. The full
automated standard-library suite passes all 153 tests.

## Seeded, corruption, and reference checks — Phase 8

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| PROP-001 | P | 64 fixed 5×5 seeds | Deterministic finite games |
| PROP-002 | P | 16 fixed 9×9 seeds | Deterministic finite games |
| PROP-003 | P | Every accepted placement | No surviving zero-liberty group |
| PROP-004 | P | Every accepted placement | No repeated board key |
| PROP-005 | P | Every transition | Correct turn and capture removal |
| PROP-006 | P | Replay after every action | Equal current position |
| PROP-007 | P | Random rejected commands | Input position unchanged |
| PROP-008 | P | Near move cap | Two forced passes by different synthetic actors finish within cap |
| CORRUPT-001 | P | Deterministic mutations of JSON fields/types | Clean `invalid_state`, never partial output |
| CORRUPT-002 | P | Deterministic mutations of event/body | Ignored/rejected/error as specified, never execution |
| PERF-001 | M | Representative 19×19 replay and legal enumeration | Record timing; investigate roughly >2 seconds |
| DIFF-001 | U | Optional ordinary placement comparison | Same legality and resulting board |
| DIFF-002 | U | Optional capture/suicide comparison | Same compatible result |
| DIFF-003 | U | Optional immediate-ko comparison | Same compatible rejection |
| DIFF-004 | U | Superko, pass-after-ko, score, owner resignation, terminal cases | Explicitly skipped as incompatible |
| DIFF-005 | U | No owner-supplied pinned checkout | Differential tests skipped, normal suite passes |

Phase 8 execution status: `PROP-001` through `PROP-008`,
`CORRUPT-001`, `CORRUPT-002`, `PERF-001`, and the `DIFF-*` policy pass
across 11 new test methods. Seven deterministic tests execute normally and
four reference-engine cases are explicitly skipped: no owner-supplied pinned
checkout exists, and project-specific superko, completion, scoring,
resignation, and terminal behavior are intentionally outside a compatible
comparison.

The seeded corpus runs 64 fixed 5×5 rules simulations and 16 fixed 9×9
canonical-history simulations. It checks finite completion, replay and
serialization equality, surviving liberties, positional uniqueness, turn
changes, capture removal, and rejection immutability after every applicable
action. Fixed corruption corpora cover 25 state mutations and 14 event
mutations without partial output or input echoing. A local 120-action 19×19
probe measured approximately 0.0043 seconds for replay and 0.0122 seconds
for full legal-point enumeration, below the 2-second investigation guide.
The full automated standard-library suite passes all 164 tests with four
documented skips.

## Workflow and live sandbox — Phase 9

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| WF-001 | U | Inspect workflow trigger | Only opened issues mutate game |
| WF-002 | U | Inspect permissions | Exactly contents write and issues write |
| WF-003 | U | Inspect action references | Verified full commit SHAs |
| WF-004 | U | Inspect shell steps | No issue title/body expression interpolation |
| WF-005 | U | Inspect concurrency | Static group, `queue: max`, no cancellation |
| WF-006 | U | Inspect checkout | Current event default-branch name |
| WF-007 | U | Inspect push | Normal push only; no force |
| WF-008 | U | Inspect lifecycle order | Accepted comment/close occurs after push |
| WF-009 | U | Inspect changed-path guard | Only allowlisted paths may be committed |
| WF-010 | U/M | Run `actionlint` | No syntax or semantic findings |
| WF-011 | U | Ordinary move attempts to alter shared assets | Internal failure; no push |
| LIVE-001 | M | Submit unrelated sandbox issue | No comment, close, or commit |
| LIVE-002 | M | Submit valid sandbox move | One commit, thank-you comment, close |
| LIVE-003 | M | Submit stale and malformed issues | Friendly rejection, no commit, close |
| LIVE-004 | M | Submit same revision twice | One accepted; one stale |
| LIVE-005 | M | Rerun accepted workflow | No second move or duplicate comment |
| LIVE-006 | M | Interrupt after push before comment | Rerun comments and closes once |
| LIVE-007 | M | Cause non-fast-forward push | One full fresh retry or safe open failure |
| LIVE-008 | M | Same account submits both passes | First accepted; second rejected without commit |
| LIVE-009 | M | Different account confirms second pass | Terminal archive and correct result |
| LIVE-010 | M | Test branch rules and token policy | Works without PAT or launch remains blocked |
| LIVE-011 | M | Submit hand-crafted resign issue | Operator-only rejection; no commit |

## Profile migration and operations — Phase 10

| ID | Level | Scenario | Expected result |
| --- | --- | --- | --- |
| MIGRATE-001 | I | Render into profile fixture | Every byte outside markers preserved |
| MIGRATE-002 | I | Configure final repository slug | All issue/archive links target `cnr-cbr/cnr-cbr` |
| MIGRATE-003 | I | Initialize profile game | Fresh ID, empty history, revision zero |
| MIGRATE-004 | I | Scan migrated tree | No sandbox IDs, events, or repository URLs remain |
| MIGRATE-005 | I | Pause and render | Controls removed and maintenance message shown |
| OPS-001 | M | Restore known-good canonical state | Replay, render, and checks succeed through new commit |
| OPS-002 | M | Regenerate archive SGF from JSON | Byte-identical expected SGF |
| OPS-003 | M | Start new game after terminal archive | Prior archive unchanged |
| OPS-004 | M | Disable workflow immediately | No live command is processed |
| A11Y-001 | M | Light/dark, 320/375 px, desktop | Board remains clear and usable |
| A11Y-002 | M | Firefox, Chrome, Safari | Assets and links work |
| A11Y-003 | M | Keyboard and screen reader | Legal actions and state are understandable |

## Traceability summary

| Approved concern | Covered by |
| --- | --- |
| Attractive clickable board | `SPIKE-*`, `ASSET-*`, `RENDER-*`, `A11Y-*` |
| Coordinates and future board sizes | `COORD-*`, `MODEL-*` |
| Captures and suicide | `GROUP-*`, `CAPTURE-*`, `SUICIDE-*` |
| Positional superko | `KO-*`, `PROP-004` |
| Pass, owner resignation, deterministic finish | `PASS-*`, `OWNER-RESIGN-*`, `TERMINAL-*` |
| Anti-spoiler terminal confirmation | `PASS-004`, `APP-013`, `LIVE-008`, `LIVE-009` |
| Area scoring and all-stones-alive rule | `SCORE-*` |
| Canonical replay and persistence | `STATE-*`, `ARCHIVE-*`, `PROP-006` |
| SGF archive | `SGF-*` |
| Strict issue protocol | `ISSUE-*` |
| Transactional application | `APP-*`, `EXIT-*` |
| Local-first confidence | All U/I/S/P suites |
| Reference comparison | `DIFF-*` |
| Security and concurrency | `WF-*`, `LIVE-*` |
| Recovery and migration | `MIGRATE-*`, `OPS-*` |
