#!/usr/bin/env python3
"""clip — pin references and notes to a session, stored in session-meta.

A clip is a fact the user asked to keep in the closing summary of every reply:
either a reference (a link with a title) or a note (a sentence folded into the
summary text). Clips live under the session-meta key `clips`, so they survive
compaction and can be cleared one by one, by kind, or all at once. What is not
a clip (the summary sentences, links the agent picks on its own) stays
on-the-fly and is out of this tool's reach.

    clip.py --session SID add-ref <url> --title TITLE
    clip.py --session SID add-note <text>
    clip.py --session SID list
    clip.py --session SID clear <id>|refs|notes|all
    clip.py help

Standard library only; the store is session-meta's (same --harness/--db rules).
Output is JSON on stdout, except `help`; errors go to stderr, exit 2.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

CLIPS_KEY = "clips"
SEQ_KEY = "clip_seq"
URL_SCHEMES = ("http://", "https://", "file://")

HELP = """\
/clip — pin references and notes to the closing summary of this session

  /clip <url> [title]        pin a reference; without a title one is guessed
  /clip <text>               pin a note; it is folded into the summary sentences
  /clip ref <url> [title]    same as a bare url, explicit
  /clip note <text>          same as a bare text, explicit (use it when the
                             text starts with a word such as help or list)
  /clip list                 show what is pinned, with ids
  /clip clear <id>           remove one clip, e.g. /clip clear c2
  /clip clear refs           remove every pinned reference
  /clip clear notes          remove every pinned note
  /clip clear all            remove every clip
  /clip help                 this text

Pinned clips are mandatory in every summary until cleared. Links the agent
adds by itself, and the summary sentences, are not clips: /clip clear does not
touch them.
"""


def load_session_meta():
    path = Path(__file__).resolve().parent / "session-meta.py"
    spec = importlib.util.spec_from_file_location("session_meta", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def fail(message: str) -> "None":
    print(f"clip: {message}", file=sys.stderr)
    raise SystemExit(2)


def mutate(sm, conn, harness, sid, fn):
    """Read-modify-write `clips` under the write lock; return fn's result."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        clips = sm.read(conn, harness, sid, CLIPS_KEY) or []
        if not isinstance(clips, list):
            clips = []
        result, clips = fn(clips)
        sm.write(conn, harness, sid, CLIPS_KEY, clips)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return result


def next_id(sm, conn, harness, sid) -> str:
    current = sm.read(conn, harness, sid, SEQ_KEY)
    seq = (current if isinstance(current, int) else 0) + 1
    sm.write(conn, harness, sid, SEQ_KEY, seq)
    return f"c{seq}"


def cmd_add_ref(sm, conn, a) -> None:
    url = a.url.strip()
    if not url.startswith(URL_SCHEMES):
        fail(f"a reference must start with one of {', '.join(URL_SCHEMES)}: {url!r}")
    title = a.title.strip()
    if not title:
        fail("a reference needs a title (guess one when the user gave none)")

    def fn(clips):
        for clip in clips:
            if clip.get("kind") == "ref" and clip.get("url") == url:
                clip["title"] = title  # same URL: retitle, keep id and place
                return clip, clips
        clip = {"id": next_id(sm, conn, a.harness, a.session), "kind": "ref", "title": title, "url": url}
        clips.append(clip)
        return clip, clips

    emit(mutate(sm, conn, a.harness, a.session, fn))


def cmd_add_note(sm, conn, a) -> None:
    text = " ".join(a.text.split())
    if not text:
        fail("a note cannot be empty")

    def fn(clips):
        clip = {"id": next_id(sm, conn, a.harness, a.session), "kind": "note", "text": text}
        clips.append(clip)
        return clip, clips

    emit(mutate(sm, conn, a.harness, a.session, fn))


def cmd_list(sm, conn, a) -> None:
    clips = sm.read(conn, a.harness, a.session, CLIPS_KEY) or []
    emit(clips)


def cmd_clear(sm, conn, a) -> None:
    target = a.target.strip()
    kinds = {"refs": "ref", "notes": "note"}

    def fn(clips):
        if target == "all":
            kept = []
        elif target in kinds:
            kept = [c for c in clips if c.get("kind") != kinds[target]]
        else:
            if not any(c.get("id") == target for c in clips):
                fail(f"no clip with id {target!r} (try: list)")
            kept = [c for c in clips if c.get("id") != target]
        return [c for c in clips if c not in kept], kept

    emit({"removed": mutate(sm, conn, a.harness, a.session, fn)})


def cmd_help(sm, conn, a) -> None:
    print(HELP, end="")


def build_parser(sm) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="clip", description=__doc__.split("\n\n")[0])
    p.add_argument("--session", help="session id (quoted by the conversation-focus hook)")
    p.add_argument("--harness", default=sm.default_harness())
    p.add_argument("--db", type=Path, default=sm.default_db())
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("add-ref")
    r.add_argument("url")
    r.add_argument("--title", required=True)
    r.set_defaults(fn=cmd_add_ref, needs_store=True)

    n = sub.add_parser("add-note")
    n.add_argument("text")
    n.set_defaults(fn=cmd_add_note, needs_store=True)

    sub.add_parser("list").set_defaults(fn=cmd_list, needs_store=True)

    c = sub.add_parser("clear")
    c.add_argument("target", help="a clip id, or refs | notes | all")
    c.set_defaults(fn=cmd_clear, needs_store=True)

    sub.add_parser("help").set_defaults(fn=cmd_help, needs_store=False)
    return p


def main(argv=None) -> int:
    sm = load_session_meta()
    a = build_parser(sm).parse_args(argv)
    if a.needs_store:
        if not a.session:
            fail("--session is required for this command")
        try:
            conn = sm.connect(a.db)
        except Exception as exc:  # sqlite3.Error and OS errors alike
            fail(str(exc))
    else:
        conn = None
    a.fn(sm, conn, a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
