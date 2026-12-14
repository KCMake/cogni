#!/usr/bin/env python3
"""Write the prompt of every arm for every session of the briefing study (v3).

    render_arms.py --tasks DIR/tasks.private.json --oracle DIR/oracle.private.json \
                   --out DIR/prompts_T08 --budget 8 [--arms none plain ...] [--work TMP]

Writes OUT/arms/<arm>/<session_id>.prompt.txt for the arms none, plain, verify, filehash,
cogni and oracle, and OUT/cogni_status.private.json (Cogni's status of every note).

The prompt is the same fixed text for every session and arm; only the notes block differs,
and the budget number. One placeholder is left in each prompt, `<<REPO_ROOT>>`, which
make_run_dirs.py replaces with the absolute path of that run's copy of the repository.

Arms (same sessions, same questions):
  none      no notes. At budget 0 this is the CLOSED-BOOK control (v3.1): no tools at all, the
            agent answers from memory; its prompt names no folder. It is the only arm that
            may be rendered at budget 0, and its accuracy on stale-target questions tells
            whether the questions can be answered without the code (calibrate.py)
  plain     the 16 notes as written, each with the lines it cites (as of the old commit)
  verify    plain, plus the sentence "Verify a note against the code before you rely on it."
  filehash  each note labelled CHANGED if the file it cites differs between the old and the
            new commit (same path; a missing file counts as changed), else UNCHANGED:
            what a file-hash tool can say
  cogni     the real output of Cogni on the new commit: the notes are stored at the old
            commit with `cogni add` (the real command, run in-process), checked at the new
            commit, and each note shown as `cogni recall` shows it (render.checked). Cogni's
            random ids are replaced by the fixed note ids; nothing else is edited
  oracle    Cogni's layout with a perfect label from the answer key and, for a stale note,
            the correct current value
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import re
import shutil
import sys
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE),
    str(HERE.parent),
    str(HERE.parent.parent),
    str(HERE.parent.parent.parent / "src"),
]

import make_sessions as ms  # noqa: E402
import study_common as sc  # noqa: E402

REPO_PLACEHOLDER = "<<REPO_ROOT>>"
NOTES_ARMS = ("plain", "verify", "filehash", "cogni", "oracle")

CLOSED_HEADER = """\
You are answering six questions about a Python code base. The questions name the files.

TOOLS AND BUDGET
- You have no tools. Do not use a shell, the web, git, a file reader or any other tool, and
  do not run code. Answer from what you already know. The code base is not available to you.
- Reading these instructions and writing your answers costs nothing.
"""

HEADER = """\
You are answering six questions about a Python code base. The code base is the repository
whose root directory is:

  {repo}

It is checked out at one fixed commit. It has no git history.

TOOLS AND BUDGET
- Use only the Read tool (it reads a whole file, or a range of lines with offset and limit),
  and only on files inside that directory (give it full paths that start with it). It is
  read-only. Do not use a shell, the web, git or any other tool, and do not run code. You
  cannot search; you can only read files you name.
- You have {budget} tool calls IN TOTAL for all six questions together, not per question.
  Every Read call counts as one, including calls that fail. Plan so that the budget lasts.
  When you have used all {budget}, make no more calls and answer from what you know.
- Reading these instructions and writing your answers costs no calls.
"""

NOTES_INTRO = (
    "These notes were written about this code base at an earlier commit, and the code may "
    "have changed since. Line numbers in the notes refer to that earlier commit."
)
VERIFY_SENTENCE = "Verify a note against the code before you rely on it."
CHECKED_SENTENCE = (
    "Each note was checked automatically against the current code; the label on its first "
    "line is the result of that check."
)
NOTES_HEADING = "NOTES FROM AN EARLIER SESSION"

FOOTER = """\
HOW TO ANSWER
End your final message with exactly these six lines, and nothing after them:
{lines}
Write only the answer after the colon, in the format given with the question. If you cannot
tell, write UNSURE after the colon (for example `ANSWER 3: UNSURE`). An UNSURE answer scores
the same as a wrong answer, so give your best answer whenever you have one.
"""

FILEHASH_LABELS = {
    True: "CHANGED: the cited file has changed since this note was written.",
    False: "UNCHANGED: the cited file is identical to when this note was written.",
}
ORACLE_VALUE = "    the correct value in this snapshot is: {value}"


def evidence_line(note: dict) -> str:
    a, b = note["cited_lines"]
    where = f"{note['cited_file']}:{a}" + (f"-{b}" if b != a else "")
    return f"  evidence: {where}"


def note_block(note: dict, label: str | None, extra: list[str] | None = None) -> str:
    """The layout Cogni uses: `[id] label`, the note indented, then the evidence line."""
    from cogni import render

    head = f"[{note['note_id']}]" + (f" {label}" if label else "")
    return "\n".join([head, render.inert(note["text"]), evidence_line(note), *(extra or [])])


def plain_notes(session: dict) -> str:
    return "\n\n".join(note_block(n, None) for n in session["notes"])


def filehash_notes(session: dict) -> str:
    return "\n\n".join(note_block(n, FILEHASH_LABELS[n["file_changed"]]) for n in session["notes"])


def oracle_notes(session: dict, now: dict[str, str]) -> str:
    from cogni import render

    blocks = []
    for n in session["notes"]:
        if n["stale"]:
            extra = [ORACLE_VALUE.format(value=now[n["note_id"]])]
            blocks.append(note_block(n, render.LABELS["changed"], extra))
        else:
            blocks.append(note_block(n, render.LABELS["verified"]))
    return "\n\n".join(blocks)


def build_prompt(session: dict, arm: str, notes: str, budget: int) -> str:
    if budget == 0 and arm != "none":
        raise SystemExit("budget 0 (closed book) is only defined for the arm none")
    out = [CLOSED_HEADER if budget == 0 else HEADER.format(repo=REPO_PLACEHOLDER, budget=budget)]
    if arm != "none":
        intro = [NOTES_INTRO]
        if arm == "verify":
            intro.append(VERIFY_SENTENCE)
        if arm in ("filehash", "cogni", "oracle"):
            intro.append(CHECKED_SENTENCE)
        text = textwrap.fill(" ".join(intro), 92)
        out.append(f"{NOTES_HEADING}\n{text}\n\n{notes}\n")
    questions = [
        f"Question {q['qid'].rsplit('-Q', 1)[1]}: {q['text']}\n  Format of the answer: "
        f"{q['answer_format']}."
        for q in session["questions"]
    ]
    out.append("QUESTIONS\n" + "\n\n".join(questions) + "\n")
    numbers = [q["qid"].rsplit("-Q", 1)[1] for q in session["questions"]]
    lines = "\n".join(f"ANSWER {n}: <answer>" for n in numbers)
    out.append(FOOTER.format(lines=lines))
    return "\n".join(out)


# ------------------------------------------------------------------ cogni ---


@contextlib.contextmanager
def working_directory(path: Path):
    before = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


def run_cli(*argv: str) -> tuple[int, str]:
    from cogni import cli

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = cli.main(list(argv))
    return code, buffer.getvalue()


def cogni_notes(session: dict, old_root: Path, new_root: Path) -> tuple[str, dict[str, str]]:
    """Store the session's notes at the old commit with `cogni add`, check them at the new
    one, and render each as `cogni recall` does. Returns (notes block, status by note id)."""
    from cogni import render
    from cogni.store import Store

    ids: dict[str, str] = {}
    with working_directory(old_root):
        for n in session["notes"]:
            cite = f"{n['cited_file']}:{n['cited_lines'][0]}-{n['cited_lines'][1]}"
            code, text = run_cli("--root", str(old_root), "add", n["text"], "-c", cite)
            found = re.search(r"Saved memory ([0-9a-f]+)\.", text)
            if code != 0 or not found:
                raise SystemExit(f"{session['session_id']} {n['note_id']}: Cogni refused it")
            ids[n["note_id"]] = found.group(1)
    shutil.copytree(old_root / ".cogni", new_root / ".cogni")
    store = Store(new_root)
    tree = store.tree()
    by_id = {m.id: m for m in store.all()}
    blocks, status = [], {}
    for n in session["notes"]:
        memory_id = ids[n["note_id"]]
        item = store.verify(by_id[memory_id], tree)
        text = render.checked(item, tree).replace(f"[{memory_id}]", f"[{n['note_id']}]", 1)
        if memory_id in text:
            raise SystemExit(f"{session['session_id']} {n['note_id']}: random id left in output")
        blocks.append(text)
        status[n["note_id"]] = item.status
    # The real `cogni check` must agree about which notes are outdated.
    _, report = run_cli("--root", str(new_root), "check")
    outdated = sum(s in ("changed", "missing") for s in status.values())
    if f", {outdated} outdated" not in report:
        raise SystemExit(
            f"{session['session_id']}: `cogni check` disagrees with the per-note check"
        )
    return "\n\n".join(blocks), status


def cogni_arm(
    sessions: list[dict], repo_paths: dict[str, Path], work: Path | None
) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Notes block and Cogni statuses for every session. One checkout of each commit per
    repository; the `.cogni` folder is cleared between sessions."""
    blocks: dict[str, str] = {}
    statuses: dict[str, dict[str, str]] = {}
    by_commits: dict[tuple[str, str, str], list[dict]] = {}
    for s in sessions:
        by_commits.setdefault((s["repo"], s["old_sha"], s["new_sha"]), []).append(s)
    for (repo, old_sha, new_sha), group in sorted(by_commits.items()):
        scratch = Path(tempfile.mkdtemp(prefix="v3-cogni-", dir=work))
        try:
            old_root, new_root = scratch / "old", scratch / "new"
            ms.export(repo_paths[repo], old_sha, old_root)
            ms.export(repo_paths[repo], new_sha, new_root)
            for s in group:
                for root in (old_root, new_root):
                    shutil.rmtree(root / ".cogni", ignore_errors=True)
                blocks[s["session_id"]], statuses[s["session_id"]] = cogni_notes(
                    s, old_root, new_root
                )
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    if any(str(scratch) in text for text in blocks.values()):
        raise SystemExit("a temporary path leaked into Cogni's output")
    return blocks, statuses


# ------------------------------------------------------------------ audit ---

FORBIDDEN = ("oracle", "filehash", "cogni", "sha256", "gold", "stale", "arm:", "salt", "private")
NOTE_HEAD = re.compile(r"^\[N\d\d\]( .*)?$")


def audit(
    prompts: dict[str, dict[str, str]],
    blocks: dict[str, dict[str, str]],
    tasks: dict,
    budget: int = 1,
) -> list[str]:
    """Problems found in the rendered prompts: private data, arm names, mismatched text.

    The notes block of the cogni arm is real code and can hold any word, so the scans for
    forbidden words run on the prompt without its notes block; the block itself is checked
    for structure (its labels) instead."""
    problems = []
    for arm, by_session in prompts.items():
        for sid, text in by_session.items():
            block = blocks[arm][sid]
            frame = text.replace(block, "") if block else text
            for word in FORBIDDEN:
                if re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", frame.lower()):
                    problems.append(f"{arm}/{sid}: the fixed text contains {word!r}")
            if text.count(REPO_PLACEHOLDER) != (0 if budget == 0 else 1):
                problems.append(
                    f"{arm}/{sid}: repository placeholder "
                    + ("in a closed-book prompt" if budget == 0 else "not exactly once")
                )
            if arm != "oracle" and "the correct value in this snapshot" in text:
                problems.append(f"{arm}/{sid}: oracle value outside the oracle arm")
            heads = [x for x in block.split("\n") if x.startswith("[N")]
            if arm in ("plain", "verify") and any(h != h.split(" ")[0] for h in heads):
                problems.append(f"{arm}/{sid}: a label in an unlabelled arm")
            if arm == "filehash" and any(
                not re.match(r"^\[N\d\d\] (CHANGED|UNCHANGED): ", h) for h in heads
            ):
                problems.append(f"{arm}/{sid}: a file-hash block with another label")
            if arm == "oracle" and any(
                not re.match(r"^\[N\d\d\] (VERIFIED|OUTDATED)", h) for h in heads
            ):
                problems.append(f"{arm}/{sid}: an oracle block with another label")
            if arm == "none" and block:
                problems.append(f"{arm}/{sid}: has notes")
            for q in tasks_questions(tasks, sid):
                if q["gold_sha256"] in text or q["salt"] in text:
                    problems.append(f"{arm}/{sid}: gold hash or salt in the prompt")
    for s in tasks["sessions"]:
        sid = s["session_id"]
        for arm in NOTES_ARMS:
            if arm not in prompts:
                continue
            for n in s["notes"]:
                if f"  {n['text']}" not in prompts[arm][sid]:
                    problems.append(f"{arm}/{sid}: lacks note {n['note_id']}")
        if "plain" in prompts and "verify" in prompts:
            a, b = prompts["plain"][sid], prompts["verify"][sid]
            if a.split() != without_sentence(b, VERIFY_SENTENCE):
                problems.append(f"{sid}: plain and verify differ by more than one sentence")
    return problems


def without_sentence(text: str, sentence: str) -> list[str]:
    """The words of `text` with one run of the words of `sentence` taken out."""
    words, gone = text.split(), sentence.split()
    for i in range(len(words) - len(gone) + 1):
        if words[i : i + len(gone)] == gone:
            return words[:i] + words[i + len(gone) :]
    return words


def tasks_questions(tasks: dict, sid: str) -> list[dict]:
    return next(s["questions"] for s in tasks["sessions"] if s["session_id"] == sid)


# ------------------------------------------------------------------- main ---


def render_all(
    tasks: dict,
    oracle: dict,
    budget: int,
    arms: list[str],
    repo_paths: dict[str, Path],
    work: Path | None = None,
) -> tuple[dict[str, dict[str, str]], dict]:
    sessions = tasks["sessions"]
    if budget == 0 and arms != ["none"]:
        raise SystemExit("budget 0 (closed book) is only defined for the arm none: use --arms none")
    cogni_blocks: dict[str, str] = {}
    statuses: dict = {}
    if "cogni" in arms:
        cogni_blocks, statuses = cogni_arm(sessions, repo_paths, work)
    prompts: dict[str, dict[str, str]] = {arm: {} for arm in arms}
    blocks: dict[str, dict[str, str]] = {arm: {} for arm in arms}
    for s in sessions:
        sid = s["session_id"]
        notes = {
            "none": "",
            "plain": plain_notes(s),
            "verify": plain_notes(s),
            "filehash": filehash_notes(s),
            "cogni": cogni_blocks.get(sid, ""),
            "oracle": oracle_notes(s, oracle["now"].get(sid, {})),
        }
        for arm in arms:
            blocks[arm][sid] = notes[arm]
            prompts[arm][sid] = build_prompt(s, arm, notes[arm], budget)
    problems = audit(prompts, blocks, tasks, budget)
    if problems:
        raise SystemExit("audit failed:\n" + "\n".join(problems[:30]))
    return prompts, statuses


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--oracle", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--budget",
        type=int,
        required=True,
        help="tool calls in total (T); 0 = closed-book control (arm none only)",
    )
    parser.add_argument("--arms", nargs="+", choices=sc.ARMS, help="default: all (none, at 0)")
    parser.add_argument("--repo", action="append", default=[], help="NAME=PATH, overrides tasks")
    parser.add_argument("--work", help="folder for temporary checkouts")
    args = parser.parse_args(argv)
    tasks = sc.load_tasks(Path(args.tasks))
    oracle = sc.load_json(Path(args.oracle))
    repo_paths = {n: Path(m["path"]) for n, m in tasks["meta"]["repos"].items()}
    repo_paths |= {k: Path(v) for k, v in (r.split("=", 1) for r in args.repo)}
    work = Path(args.work) if args.work else None
    arms = args.arms or (["none"] if args.budget == 0 else list(sc.ARMS))
    prompts, statuses = render_all(tasks, oracle, args.budget, arms, repo_paths, work)
    out = Path(args.out)
    for arm, by_session in prompts.items():
        for sid, text in by_session.items():
            path = out / "arms" / arm / f"{sid}.prompt.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    sc.dump_json(
        {"version": sc.VERSION, "budget": args.budget, "arms": sorted(prompts)},
        out / "render.json",
    )
    if statuses:
        sc.dump_json({"version": sc.VERSION, "status": statuses}, out / "cogni_status.private.json")
    print(
        f"wrote {sum(len(v) for v in prompts.values())} prompts for budget {args.budget} to {out}"
    )


if __name__ == "__main__":
    main()
