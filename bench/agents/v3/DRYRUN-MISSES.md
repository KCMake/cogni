# Dry run, stale notes that Cogni did not call outdated (the "misses")

Development repositories only (click, requests, jinja; the dry-run sessions are click and
jinja, requests gave none). Nothing here comes from a study repository or any earlier benchmark set. The dry run
is the one in `/home/claude/study/dev` (`G400`, `G150`), made with the tooling of this folder.

## What was missed

In the 400-commit dry run 36 questions have a stale target. Cogni's own label was OUTDATED
(`changed` or `missing`) for 19 of them. The other 17 are the misses: 8 labelled VERIFIED, 9
labelled VERIFIED (the code moved). All 17 are in the `params` family. (The 150-commit dry
run has 9 stale targets and 6 misses, same cause, listed at the end.)

## Classification

Each miss was reproduced by storing the note with the real `cogni add`, citing the lines the
generator gave, at the old commit, and checking at the new commit; then the two parameter
lists and the cited lines were compared by hand-written syntax-tree code (not Cogni's).

| Cause | Meaning | Count (G400 / G150) |
|---|---|---|
| a | the note cites only part of the signature | 0 / 0 |
| b | a parameter added at the end with a default (a sub-case of f, counted below) | 6 of the 17 |
| c | the function was renamed, moved out of its class or deleted | 0 / 0 |
| d | decorator or overload change | 0 / 0 |
| e | generator or rendering problem (the cited lines do not hold the claim) | 0 / 0 |
| **f** | **a real detector gap: one or more parameters were added to a signature that the citation shows whole, and nothing else changed in it** | **17 / 6** |

The 17 misses of the 400-commit run (session, note; "Added" lists the new parameters, `=default`
when they have a default, and where they went; "Cogni at B" is the verdict before the fix, and
its reason is the same in all 17: every anchored fact, `def`, each cited parameter with its
default, and the order of each pair, was still present):

| # | Function (file at A) | Cited at A | Parameters at A | Parameters at B | Added (how) | Cogni at B | Cause |
|---|---|---|---|---|---|---|---|
| S001 click N07 | `_is_incomplete_option` (`src/click/shell_completion.py`) | 461 | args, param | ctx, args, param | `ctx`; front | VERIFIED | f |
| S001 click N11 | `DateTime.get_metavar` (`src/click/types.py`) | 356 | param | param, ctx | `ctx`; end | VERIFIED | f |
| S002 click N02 | `ParamType.get_metavar` (`src/click/types.py`) | 77 | param | param, ctx | `ctx`; end | VERIFIED | f |
| S003 jinja N06 | `Environment.call_test` (`jinja2/environment.py`) | 471 | name, value, args, kwargs | name, value, args, kwargs, context, eval_ctx | `context` =default, `eval_ctx` =default; end | MOVED to `src/jinja2/environment.py` | f |
| S004 click N05 | `Choice.get_missing_message` (`src/click/types.py`) | 257 | param | param, ctx | `ctx`; end | VERIFIED | f |
| S004 click N13 | `ParamType.get_missing_message` (`src/click/types.py`) | 80 | param | param, ctx | `ctx`; end | VERIFIED | f |
| S005 click N03 | `Argument.__init__` (`src/click/core.py`) | 2895-2900 | param_decls, required, attrs | param_decls, required, help, attrs | `help` =default; before **kw | VERIFIED | f |
| S006 click N01 | `Choice.get_metavar` (`src/click/types.py`) | 247 | param | param, ctx | `ctx`; end | VERIFIED | f |
| S006 click N10 | `Result.__init__` (`src/click/testing.py`) | 104-116 | runner, stdout_bytes, stderr_bytes, return_value, exit_code, exception, exc_info | runner, stdout_bytes, stderr_bytes, output_bytes, return_value, exit_code, exception, exc_info | `output_bytes`; before **kw | VERIFIED | f |
| S007 jinja N04 | `urlize` (`jinja2/utils.py`) | 189 | text, trim_url_limit, rel, target | text, trim_url_limit, rel, target, extra_schemes | `extra_schemes` =default; end | MOVED to `src/jinja2/utils.py` | f |
| S007 jinja N11 | `SandboxedFormatter.__init__` (`jinja2/sandbox.py`) | 465 | env | env, kwargs | `kwargs`; end | MOVED to `src/jinja2/sandbox.py` | f |
| S008 jinja N01 | `select_or_reject` (`jinja2/filters.py`) | 1134 | args, kwargs, modfunc, lookup_attr | context, value, args, kwargs, modfunc, lookup_attr | `context`, `value`; front | MOVED to `src/jinja2/filters.py` | f |
| S009 jinja N02 | `do_urlize` (`jinja2/filters.py`) | 499-500 | eval_ctx, value, trim_url_limit, nofollow, target, rel | eval_ctx, value, trim_url_limit, nofollow, target, rel, extra_schemes | `extra_schemes` =default; end | MOVED to `src/jinja2/filters.py` | f |
| S009 jinja N07 | `Parser.parse_tuple` (`jinja2/parser.py`) | 586-587 | simplified, with_condexpr, extra_end_rules, explicit_parentheses | simplified, with_condexpr, extra_end_rules, explicit_parentheses, with_namespace | `with_namespace` =default; end | MOVED to `src/jinja2/parser.py` | f |
| S009 jinja N15 | `prepare_select_or_reject` (`jinja2/filters.py`) | 1109 | args, kwargs, modfunc, lookup_attr | context, args, kwargs, modfunc, lookup_attr | `context`; front | MOVED to `src/jinja2/filters.py` | f |
| S010 jinja N16 | `InternationalizationExtension._install_callables` (`jinja2/ext.py`) | 197 | gettext, ngettext, newstyle | gettext, ngettext, newstyle, pgettext, npgettext | `pgettext` =default, `npgettext` =default; end | MOVED to `src/jinja2/ext.py` | f |
| S012 jinja N14 | `do_trim` (`jinja2/filters.py`) | 694 | value | value, chars | `chars` =default; end | MOVED to `src/jinja2/filters.py` | f |

Checks behind the zeros: in all 17 the cited lines contain `def <name>` and every parameter
of the old signature, the note's names equal the old parameter set, and the function is found
under the same qualified name at the new commit (in the same file or, for the 9 jinja
ones, in `src/jinja2/` where it was in `jinja2/`).

Cause f in detail (G400, 17 misses): 14 add one parameter, 3 add two or more; 12 are appended
after every old parameter, 3 inserted in front, 2 inserted before `**kwargs`; 7 add only
parameters with a default, 10 add a required one (or `**kwargs`); 4 signatures run over
several lines, 13 are one line; 9 are in files that moved from `jinja2/` to `src/jinja2/`
(Cogni correctly says MOVED and then nothing else is checked); 8 are in the same file
(VERIFIED).

Why Cogni said so: it anchors the facts of the cited lines: the `def`, each parameter and
its default, the order of each pair. A new parameter is a new fact; nothing recorded it, so
every recorded fact was still there. Removing, renaming or changing a parameter loses a fact,
which is why the other 19 were caught (10 `changed`, 9 `missing`; 15 of them `params`).

## Decision per cause

| Cause | Verdict | Action |
|---|---|---|
| f (17/17) | Cogni bug in the sense of the claim "`f` takes a, b, c": the citation shows the whole list, the anchor did not cover it | Fixed: a citation that shows the whole list and stays in the header now also anchors the list (`anchor.signatures`) |
| a, c, d, e | none occurred | none |
| a (design limit, not in the data) | A citation of part of a multi-line signature (for example only `def f(`) or one that runs into the body is not a claim about the list; it still anchors only what it shows | Documented in README and HOW_IT_WORKS; `file::f(name)` watches one parameter |

No miss is a tooling artifact of the study. Recommendations for `bench/agents/v3/` (not
edited here):

1. The `params` notes cite the whole header exactly. That is the case the fix covers; a real
   agent that cites only the `def f(` line of a multi-line signature, or the `def` line plus
   the docstring, is not covered. List "cites the whole header exactly" as a threat in the
   pre-registration, or add a labelled second citation style (for example first line only
   for multi-line signatures) so the effect can be reported, and do not call 36/36 a general
   catch rate.
2. 32 of the 36 stale targets are `params`; defaults and constants give 4. Say so when
   reporting per family: H1 is mostly about parameter lists.
3. `cogni_status.private.json` should be recomputed after this change; expect 36 of 36 (G400)
   and 9 of 9 (G150) labelled OUTDATED, and 0 of 36 and 0 of 9 true targets flagged.
4. Nine of the previously "missed" notes were labelled MOVED because jinja's layout changed
   (`jinja2/` to `src/jinja2/`). That is a correct verdict about the file and is now followed
   by the parameter check; no change needed. The 9 caught by `missing` (7 of them `params`) read "the cited code is
   gone" for a function that still exists (moved and its signature changed): the rendered
   text for those is misleading to an agent. This belongs to the move-following work, not
   here.
5. The generator picks "true" candidates by answer key only. With the fix, a true note that
   cites a one-line `def` (a `default` note on a one-line signature) is flagged when an
   unrelated parameter is added to that function. None of the 108 + 31 true notes of the two
   dry runs was flagged this way; the study will see some, which is a cost for H2 and H4 and
   should be reported, not tuned away.

## The fix

A Python citation that shows every parameter (from the first parameter other than
`self`/`cls` to the last parameter or default) and stays inside the header (first decorator to
the line before the body) anchors the parameter list as one key: positional parameters in
order with their kind, keyword-only parameters as a set, `*args` and `**kwargs`. Defaults,
type hints, comments and layout are not part of it (defaults are facts of their own). A
different key makes the memory OUTDATED with "no longer found: parameters (a, b)" and "it is
now: parameters (a, b, c)". `cogni add` says it is watching the list.

Stored in its own anchor field `signatures`, so an older Cogni ignores it and an anchor
written before checks as before; `DETECTOR_LEVEL` is not changed. Not covered: a def with no
parameter besides `self`/`cls`, one-parameter citations, citations that run into the body
(including whole-function citations), TypeScript and Go.

Functions touched: `evidence.py` (`Signature`, `_signature`, `SIGNATURE`, `Parsed.signatures`,
`_Collector.definition`, `_Collector.body`, `parse`, `capture`, `Anchor`, `Anchor.from_dict`,
`_check_types`), `detectors.py` (`_lost_signatures`, `check`, new control
`cogni_no_signatures`), `render.py` (`replacement`, `saved`), `bench/stalebench.py` (new claim
kind `signature`).

## Numbers (development repositories: click, requests, jinja)

Dry run, dev (this folder's `cogni` arm, notes stored at A with `cogni add`, checked at B):

| | before | after |
|---|---|---|
| G400 stale targets labelled OUTDATED | 19 / 36 | 36 / 36 |
| G400 true targets flagged | 0 / 36 | 0 / 36 |
| G400 all notes: stale flagged / true flagged | 53 / 84, 3 / 108 | 84 / 84, 3 / 108 |
| G150 stale targets labelled OUTDATED | 3 / 9 | 9 / 9 |
| G150 true targets flagged | 0 / 9 | 0 / 9 |
| G150 all notes: stale flagged / true flagged | 7 / 17, 0 / 31 | 17 / 17, 0 / 31 |

These were the failures the fix was made for, so 36/36 and 9/9 are not an independent
measurement. The three true notes flagged (G400) are `default` notes that were flagged before.

StaleBench on the same three dev repositories, default settings (8 starting commits,
horizons 25, 100, 400, up to 25 claims per kind, seed 0; 37,494 checks over 3 citation
widths), before = the detector before this change, after = this branch. A new claim kind
`signature` was added to the harness for both (it sorts last, so the sample of the other kinds is
identical to the earlier runs): "`f` takes exactly these parameters", cited as the header up to
the last parameter, true while the kinds and names in call order are unchanged.

Exact citations (the width the dry run uses):

| Kind | Caught before | Caught after | False alarms before | False alarms after |
|---|---|---|---|---|
| signature (new) | 119 / 143 = 83.2% | 143 / 143 = 100% | 3 / 1332 = 0.23% | 3 / 1332 = 0.23% |
| param | 109 / 109 | 109 / 109 | 13 / 1366 = 0.95% | 28 / 1366 = 2.05% |
| default | 83 / 83 | 83 / 83 | 7 / 1392 = 0.50% | 10 / 1392 = 0.72% |
| method | 117 / 117 | 117 / 117 | 4 / 1358 = 0.29% | 12 / 1358 = 0.88% |
| the other 6 kinds | 100% | 100% | unchanged | unchanged |
| all kinds, exact | 1278 / 1302 = 98.2% | 1302 / 1302 = 100% | 404 / 12498 = 3.23% | 430 / 12498 = 3.44% |
| the 9 old kinds, exact | 1159 / 1159 | 1159 / 1159 | 401 / 11166 = 3.59% | 427 / 11166 = 3.82% |

`bench/report.py` (cluster bootstrap over repository and base commit): caught 98.2% [96.3,
99.3] to 100.0% [100.0, 100.0]; false alarms 3.2% [2.3, 4.2] to 3.4% [2.5, 4.4]. Padded and
whole-symbol citations: no row changed (a citation that runs into the body does not claim the
list). The control `cogni-no-signatures` equals the old detector on every row (0 differences).

Cost: 26 more false alarms in 12,498 exact checks, all of one shape: a claim about one
parameter, one default or the existence of a method that cites a one-line `def`, in a function
that later gained a parameter. The citation then shows the whole list. Whether that is material
is a judgement; the rise is small in aggregate, doubles for `param` claims, and is what the
rule "a citation that shows the whole list claims the whole list" costs. `file::f(name)` avoids it.

## Not changed, not measured

* TypeScript and Go: no parameter-list check (Go's README line now says so).
* Partial and body-reaching citations (see above), and zero-parameter functions.
* A rename combined with a parameter change is the move-following work's case; this check
  skips a list whose function is not found by name.
* `missing` for a moved function with a changed signature is not changed.
* The playground page (`docs/playground.html`) embeds `evidence.py` and `detectors.py`; it is
  rebuilt in a separate commit and has to be rebuilt again after merging.
* Real agent-written notes were not measured: only the templated notes of the dry run and
  StaleBench claims.
* Run on a single machine, one heavy job at a time; the harness is deterministic.

## 150-commit dry run (dev): the 6 misses

All six are cause f: click `CliRunner.__init__` (`capture` added), `CliRunner.invoke`
(`context_settings`), `Argument.__init__` (`help`); jinja `sync_do_groupby` (`case_sensitive`),
`Parser.parse_tuple` (`with_namespace`), `InternationalizationExtension._make_node`
(`context`). All have a default except the last; all cite the whole multi-line header.
