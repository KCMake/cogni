"""TypeScript behaves like Python: harmless edits pass, meaningful ones do not."""

import pytest

from cogni.detectors import check
from cogni.evidence import capture, parse_file
from cogni.store import Store

CONFIG = """
export const DEFAULT_TIMEOUT = 30;
export const retryPolicy = { attempts: 3, delay: 100 };
"""

CLIENT = """
import { DEFAULT_TIMEOUT } from './config';

export interface Options {
  baseUrl: string;
  retries?: number;
}

export enum Level {
  Low,
  High,
}

export class Client extends Base {
  limit = 10;

  async get(url: string, timeout = DEFAULT_TIMEOUT): Promise<Response> {
    if (!url) {
      throw new TypeError('url required');
    }
    return fetch(url, { timeout });
  }
}

export const useThing = ({ size = 4, label }: Props) => {
  return label.repeat(size);
};
"""


def line_of(source, needle):
    return next(i for i, line in enumerate(source.split("\n"), 1) if needle in line)


def verdict(make_tree, needle, old, new, path="client.ts"):
    """Cite the line holding `needle`, apply one edit, and check again."""
    files = {"client.ts": CLIENT, "config.ts": CONFIG}
    before = make_tree(files)
    source = before.read(path)
    row = line_of(source, needle)
    anchor = capture(path, source, row, row, tree=before)
    assert anchor.facts, "no facts recorded"
    changed = {name: before.read(name) for name in files}
    assert old in "".join(changed.values())
    changed = {name: text.replace(old, new) for name, text in changed.items()}
    return check(anchor, make_tree(changed)).status


@pytest.mark.parametrize(
    "needle, old, new",
    [
        ("async get", "url: string", "url: string | URL"),  # type annotation
        ("async get", "Promise<Response>", "Promise<unknown>"),
        ("throw new", "'url required'", '"url required"'),  # quote style
        (
            "throw new",
            "throw new TypeError('url required');",
            "throw new TypeError('url required')",
        ),
        ("limit = 10", "limit = 10;", "limit = 10; // per host"),
        ("return fetch", "{ timeout }", "{\n      timeout,\n    }"),  # prettier
        ("limit = 10", "limit = 10;", "limit: number = 10;"),
        ("retries?", "baseUrl: string;", "baseUrl: URL;"),  # a different property
        ("extends Base", "limit = 10", "limit = 99"),
    ],
)
def test_harmless_edits_keep_the_memory(make_tree, needle, old, new):
    assert verdict(make_tree, needle, old, new) in ("verified", "moved")


@pytest.mark.parametrize(
    "needle, old, new",
    [
        ("async get", "timeout = DEFAULT_TIMEOUT", "timeout = 5"),
        ("async get", "DEFAULT_TIMEOUT = 30", "DEFAULT_TIMEOUT = 5"),  # in another file
        ("throw new", "!url", "url === ''"),  # the condition around it
        ("throw new", "TypeError", "RangeError"),
        ("extends Base", "extends Base", "extends Other"),
        ("retries?", "retries?: number", "retries?: string"),  # types are content here
        ("High", "  Low,\n", "  Off,\n  Low,\n"),  # implicit enum value shifts
        ("({ size = 4", "size = 4", "size = 8"),
        ("return label", "label.repeat(size)", "label.padEnd(size)"),
        ("async get", "async get", "get"),
    ],
)
def test_meaningful_edits_flag_the_memory(make_tree, needle, old, new):
    assert verdict(make_tree, needle, old, new) in ("changed", "missing")


def test_moved_class_is_followed(make_tree):
    before = make_tree({"client.ts": CLIENT, "config.ts": CONFIG})
    source = before.read("client.ts")
    row = line_of(source, "return fetch")
    anchor = capture("client.ts", source, row, row, tree=before)
    after = make_tree(
        {"http/client.ts": source.replace("'./config'", "'../config'"), "config.ts": CONFIG}
    )
    assert check(anchor, after).status == "moved"


def test_a_file_the_grammar_cannot_read_falls_back_to_text(make_tree):
    before = make_tree({"a.ts": "export const SIZE = 4;\n"})
    anchor = capture("a.ts", before.read("a.ts"), 1, 1, tree=before)
    assert (
        check(anchor, make_tree({"a.ts": "export const SIZE = 4;\n@@ ??\n"})).status == "verified"
    )
    assert check(anchor, make_tree({"a.ts": "export const SIZE = 5;\n@@ ??\n"})).status == "changed"


@pytest.mark.parametrize(
    "source",
    [
        "export type * from './types'\nexport const A = 1\n",
        "export interface Box<in out T> {\n  value: T\n}\n",
        "interface Get {\n  <K extends string>(key: K): K\n  <V>(key: V): V\n}\n",
        "export interface S<\n  /** note */\n  out Shape extends object = object,\n> {\n  s: Shape\n}\n",
    ],
)
def test_known_grammar_gaps(source):
    assert parse_file("a.ts", source) is not None


@pytest.mark.parametrize(
    "citation, first",
    [
        ("client.ts::Client.get", "async get"),
        ("client.ts::get(timeout)", "async get"),
        ("client.ts::Client.limit", "limit = 10"),
        ("client.ts::useThing(size)", "size = 4"),
        ("client.ts::Options", "interface Options"),
        ("config.ts::retryPolicy.attempts", "retryPolicy"),
        ("config.ts::DEFAULT_TIMEOUT", "DEFAULT_TIMEOUT"),
    ],
)
def test_citing_by_name(tmp_path, monkeypatch, citation, first):
    (tmp_path / ".git").mkdir()
    (tmp_path / "client.ts").write_text(CLIENT)
    (tmp_path / "config.ts").write_text(CONFIG)
    monkeypatch.chdir(tmp_path)
    store = Store()
    memory = store.remember("a fact", [citation])
    assert first in memory.anchors[0].text
    assert store.verify(memory).status == "verified"


def test_outdated_output_shows_the_new_value(tmp_path, monkeypatch):
    from cogni import render

    (tmp_path / ".git").mkdir()
    (tmp_path / "client.ts").write_text(CLIENT)
    (tmp_path / "config.ts").write_text(CONFIG)
    monkeypatch.chdir(tmp_path)
    store = Store()
    store.remember("requests time out after 30s", ["client.ts::get(timeout)"])
    (tmp_path / "config.ts").write_text(CONFIG.replace("= 30", "= 5"))
    shown = render.checked(store.verify_all()[0], store.tree())
    assert "OUTDATED" in shown and "it is now: DEFAULT_TIMEOUT = 5" in shown


def test_a_whole_object_citation_notices_additions(make_tree):
    old = "export const CODES = {\n  missing: 404,\n  broken: 500,\n};\n"
    new = old.replace("broken: 500,", "broken: 500,\n  teapot: 418,")
    before = make_tree({"a.ts": old})
    everything = capture("a.ts", old, 1, 4, tree=before)
    one_line = capture("a.ts", old, 2, 2, tree=before)
    after = make_tree({"a.ts": new})
    assert check(everything, after).status == "changed"
    assert check(one_line, after).status == "verified"


HANDLER = """
export function setup(app) {
  app.get('/users', async (c) => {
    const page = 1;
    if (!c.user) {
      throw new Error('login first');
    }
    return c.json(page);
  });
}
"""


@pytest.mark.parametrize(
    "old, new, expected",
    [
        ("const page = 1", "const page = 2", "verified"),  # elsewhere in the callback
        ("return c.json(page)", "return c.text(page)", "verified"),
        ("'/users'", "'/people'", "changed"),  # the call it sits in
        ("!c.user", "!c.admin", "changed"),
        ("'login first'", "'sign in'", "changed"),
    ],
)
def test_a_line_inside_a_callback_ignores_its_neighbours(make_tree, old, new, expected):
    before = make_tree({"a.ts": HANDLER})
    source = before.read("a.ts")
    row = line_of(source, "throw new")
    anchor = capture("a.ts", source, row, row, tree=before)
    assert check(anchor, make_tree({"a.ts": source.replace(old, new)})).status == expected


def test_deferring_a_line_into_a_getter_is_a_change(make_tree):
    old = """
export function omit(shape, mask) {
  for (const key in mask) {
    if (!(key in shape)) throw new Error('unknown key');
  }
  return build({ shape });
}
"""
    new = """
export function omit(shape, mask) {
  return build({
    get shape() {
      for (const key in mask) {
        if (!(key in shape)) throw new Error('unknown key');
      }
      return shape;
    },
  });
}
"""
    before = make_tree({"a.ts": old})
    source = before.read("a.ts")
    row = line_of(source, "throw new")
    anchor = capture("a.ts", source, row, row, tree=before)
    assert check(anchor, make_tree({"a.ts": new})).status == "changed"
