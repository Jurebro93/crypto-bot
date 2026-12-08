"""The judges' section of the root README, .env.example and the key instruction (HK-README, 8.12.2026), offline:
README.md starts with the entry's title and has the two headings the Long Tail track asks for; every
`run_longtail.py <command>` it names is a real choice of run_longtail.py's parser; .env.example lists only names the
tracker reads, with empty values; .gitignore ignores .env and the tracker's data folders; the backfill message names
the variable Gecko reads; no key-like string, wallet address or stray environment name in either file."""
import argparse
import inspect
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from longtail import collect, gecko  # noqa: E402

TITLE = "# Long Tail hackathon entry: Graduation Survival Tracker"
SEPARATOR = "MemeSonar (the rest of this repository, not part of the entry)"
LIVE = "https://memesonar.app/graduation-survival"
ALLOWED_ENV = {"LONGTAIL_CG_KEY", "COINGECKO_DEMO", "SOLANA_RPC_URL", "LONGTAIL_DIR"}
TRACKER_SOURCES = ("longtail", "run_longtail.py", os.path.join("ui", "longtailpub.py"))
ENV_NAME = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]*[A-Z0-9]\b")


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def _judges_part(text):
    """The new section on top of README.md: everything above the separator line."""
    i = text.find(SEPARATOR)
    return text if i < 0 else text[:i]


def _tracker_source():
    out = []
    for p in TRACKER_SOURCES:
        full = os.path.join(ROOT, p)
        files = [full] if os.path.isfile(full) else [os.path.join(full, n) for n in sorted(os.listdir(full))
                                                      if n.endswith(".py")]
        for fp in files:
            with open(fp, encoding="utf-8") as f:
                out.append(f.read())
    return "\n".join(out)


def _env_names_read():
    """Every name the tracker reads with os.environ.get("X") / os.environ["X"]."""
    return set(re.findall(r"os\.environ(?:\.get\(|\[)\s*[\"']([A-Z0-9_]+)[\"']", _tracker_source()))


def _parser_choices():
    """The `cmd` choices of run_longtail.main's own parser (not a copy): parse_args is stopped after the parser is
    built, before any command runs."""
    import run_longtail
    seen = {}

    class Stop(Exception):
        pass

    def fake_parse(self, args=None, namespace=None):
        for act in self._actions:
            if act.dest == "cmd":
                seen["choices"] = list(act.choices)
        raise Stop

    env = {k: v for k, v in os.environ.items() if k != "SENTRY_DSN"}
    with mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(argparse.ArgumentParser, "parse_args", fake_parse):
        try:
            run_longtail.main([])
        except Stop:
            pass
    return seen["choices"]


def _strip_urls_and_paths(text):
    text = re.sub(r"https?://\S+", " ", text)
    # repository paths and file names (longtail/gecko.py, tests/test_longtail_offline.py, longtail_data/survival.db)
    text = re.sub(r"[A-Za-z0-9_.\-]*(?:/[A-Za-z0-9_.\-*]+)+/?", " ", text)
    text = re.sub(r"\b[A-Za-z0-9_\-*]+\.(?:py|md|tsv|db|json|html|txt|example)\b", " ", text)
    return text


KEYLIKE = re.compile(r"CG-[A-Za-z0-9]{10,}|[A-Za-z0-9]{32,}")
HEADER_VALUE = re.compile(r"x-cg-(?:pro|demo)-api-key\s*[:=]\s*\S", re.I)


class Readme(unittest.TestCase):
    def setUp(self):
        self.text = _read("README.md")
        self.judges = _judges_part(self.text)

    def test_starts_with_the_entry_and_has_the_track_headings(self):
        self.assertTrue(self.text.startswith(TITLE + "\n"), self.text[:80])
        lines = self.text.splitlines()
        self.assertIn("## How Coingecko API is used", lines)
        self.assertIn("## How Solana is used", lines)
        self.assertIn(LIVE, self.judges)
        for path in ("longtail/", "run_longtail.py", "ui/longtailpub.py"):
            self.assertIn(path, self.judges)

    def test_old_text_kept_below_the_separator(self):
        self.assertIn(SEPARATOR, self.text)
        rest = self.text[self.text.index(SEPARATOR):]
        self.assertIn("# Crypto event kalendar", rest)
        self.assertNotIn("# Crypto event kalendar", self.judges)

    def test_every_command_named_is_a_parser_choice(self):
        choices = _parser_choices()
        self.assertIn("sample", choices)
        named = set(re.findall(r"run_longtail\.py\s+([a-z_]+)", self.judges))
        self.assertTrue({"sample", "serve", "discover", "report"} <= named, named)
        self.assertEqual(set(), named - set(choices), "README names a command run_longtail.py does not have")

    def test_test_command_matches_the_tracker_test_files(self):
        self.assertIn('python3 -m unittest discover -s tests -p "test_longtail*_offline.py"', self.judges)
        import fnmatch
        names = [n for n in os.listdir(os.path.join(ROOT, "tests")) if fnmatch.fnmatch(n, "test_longtail*_offline.py")]
        for must in ("test_longtail_offline.py", "test_longtailui_offline.py", "test_longtail_readme_offline.py"):
            self.assertIn(must, names)

    def test_no_broken_image_and_no_todo(self):
        for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)\)", self.judges):
            target = m.group(1)
            if not target.startswith("http"):
                self.assertTrue(os.path.exists(os.path.join(ROOT, target)), target)
        self.assertNotIn("TODO", self.judges)
        self.assertNotIn("@@", self.judges)
        self.assertNotIn("<!--", self.judges)

    def test_env_names_only_the_allowed_ones_inside_settings(self):
        # The Croatian text below the separator is kept word for word and names other modules' settings; the rule
        # is for the judges' section.
        names = set(ENV_NAME.findall(self.judges))
        self.assertEqual(set(), names - ALLOWED_ENV, "environment names other than the four allowed")
        self.assertTrue(names, "the Settings paragraph names the variables")
        parts = re.split(r"\n(?=## |### )", self.judges)
        for part in parts:
            if ENV_NAME.search(part):
                self.assertTrue(part.startswith("### Settings") or part.startswith("## Settings"), part[:60])
        self.assertNotIn("COINGECKO_API_KEY", self.judges)
        self.assertNotIn("LONGTAIL_USE_MAIN_KEY", self.judges)


class EnvExample(unittest.TestCase):
    def test_names_only_empty_values_all_read_by_the_tracker(self):
        path = os.path.join(ROOT, ".env.example")
        self.assertTrue(os.path.exists(path), ".env.example is missing")
        read = _env_names_read()
        names = []
        for line in _read(".env.example").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            m = re.fullmatch(r"([A-Z][A-Z0-9_]*)=", line)
            self.assertIsNotNone(m, f"not NAME= with an empty value: {line!r}")
            names.append(m.group(1))
        self.assertEqual(set(names), ALLOWED_ENV)
        self.assertEqual(set(), set(names) - read, "a name the tracker does not read")
        self.assertNotIn("COINGECKO_API_KEY", _read(".env.example"))
        self.assertNotIn("LONGTAIL_USE_MAIN_KEY", _read(".env.example"))

    def test_gitignore(self):
        lines = {ln.strip() for ln in _read(".gitignore").splitlines()}
        self.assertIn(".env", lines)
        self.assertIn("longtail_sample/", lines)
        self.assertIn("longtail_data/", lines)
        self.assertNotIn(".env.example", lines)


class KeyInstruction(unittest.TestCase):
    def test_backfill_message_names_the_variable_gecko_reads(self):
        src = inspect.getsource(gecko.Gecko.__init__)
        var = re.search(r"os\.environ\.get\(\"([A-Z0-9_]+)\"\)", src).group(1)
        self.assertEqual(var, "LONGTAIL_CG_KEY")
        with self.assertRaises(SystemExit) as cm:
            collect.backfill(None, gecko.Gecko(key=""), log=lambda *a: None)
        msg = str(cm.exception.code)
        self.assertIn(var, msg)
        self.assertNotIn("COINGECKO_API_KEY", msg)
        self.assertIn("Demo", msg)

    def test_gecko_docstring_names_the_same_variable(self):
        doc = gecko.__doc__
        self.assertIn("LONGTAIL_CG_KEY", doc)
        self.assertNotIn("With COINGECKO_API_KEY the Pro", doc)


class NoKeys(unittest.TestCase):
    def test_no_keylike_string(self):
        for name in ("README.md", ".env.example"):
            path = os.path.join(ROOT, name)
            if not os.path.exists(path):
                self.fail(f"{name} is missing")
            text = _read(name)
            self.assertEqual([], KEYLIKE.findall(_strip_urls_and_paths(text)), name)
            self.assertIsNone(HEADER_VALUE.search(text), name)
        for line in _read(".env.example").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                self.assertEqual("", line.split("=", 1)[1], line)

    def test_rule_catches_keys_and_addresses(self):
        # the rule itself: a made-up key, a made-up base58 address and a header with a value are caught
        for bad in ("CG-abcdefghijKLMNOP", "So1abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNP", "abcd" * 8):
            self.assertTrue(KEYLIKE.findall(_strip_urls_and_paths(f"text {bad} text")), bad)
        self.assertTrue(HEADER_VALUE.search("x-cg-pro-api-key: abc"))
        self.assertFalse(KEYLIKE.findall(_strip_urls_and_paths("tests/test_longtail_readme_offline.py")))


if __name__ == "__main__":
    unittest.main()
