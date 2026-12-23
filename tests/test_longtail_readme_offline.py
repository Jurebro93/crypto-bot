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


# Graduation Survival 2 (9.12.2026): the judges' part also names what the other lanes of that work add. While one of
# those files is not in this tree the test that needs it is skipped (never passed silently); after the merges none of
# them may be skipped.
LT2_FILES = {"longtail/lt2.py", "longtail/life.py", "longtail/crash.py", "longtail/creators.py", "longtail/capture.py",
             "longtail/kohorta.py"}
COUNTS_LINE = "python3 -m longtail.lt2 --counts --db longtail_sample/survival.db"


class Lt2(unittest.TestCase):
    def setUp(self):
        self.judges = _judges_part(_read("README.md"))
        self.flat = re.sub(r"\s+", " ", self.judges)

    def part(self, start, end):
        return self.judges[self.judges.index("\n" + start + "\n"):self.judges.index("\n" + end + "\n")]

    def test_data_files_counts_command_and_what_was_kept(self):
        for url in (LIVE + "/data.json", LIVE + "/survival.csv", "https://memesonar.app/hackathon"):
            self.assertIn(url, self.judges)
        self.assertIn("served with a noindex header", self.flat)
        self.assertIn("\n```\n" + COUNTS_LINE + "\n```\n", self.judges)
        self.assertIn("It only reads the database of step 2", self.flat)
        self.assertIn("so these are the counts of your sample day, not the site's", self.flat)
        self.assertIn(LIVE + "/sample.tsv", self.judges)                     # hk/q's sample list
        self.assertIn("python3 -m longtail.check <token address>", self.judges)   # hk/ulazi's check lines
        self.assertIn(LIVE + "/check", self.judges)

    def test_what_it_is_names_the_page_horizon(self):
        # 9.12.: the opening paragraph said the tracker follows graduations "to day 7"; the page measures up to 90 days
        what = self.flat[self.flat.index("**What it is.**"):self.flat.index("It measures and does not trade.")]
        self.assertNotIn("day 7", what)
        self.assertIn("up to 90 days from day candles", what)

    def test_long_ages_are_said_to_be_still_collected(self):
        # 14.12. (clean-clone check): the README promised survival after 30, 60 and 90 days "each number with its
        # likely range and its n" while the live pages say "being filled" (first value about 5 January 2027)
        self.assertNotIn("(each number with its likely range and its n)", self.flat)
        self.assertNotIn("and how similar tokens did after 30, 60 and 90 days.", self.flat)
        self.assertIn("Survival after 30, 60 and 90 days from day candles is being collected", self.flat)
        self.assertIn('the pages say "being filled" for these three ages', self.flat)
        self.assertIn("once enough similar tokens are old enough", self.flat)
        limits = re.sub(r"\s+", " ", self.judges[self.judges.index("\n## Limits\n"):])
        self.assertIn("none of the three has a value yet", limits)

    def test_the_endpoint_table_names_the_stored_reads(self):
        """14.12. (judge check): the judges' page and the API usage page list the holder counts over time, the
        trending list and the second candles; the README's endpoint table named none of them."""
        part = self.part("## How Coingecko API is used", "## How Solana is used")
        for row in ('| `/networks/solana/tokens/{token}/holders_chart` | holder counts over time: the holder-growth row '
                    'among the conditions on "What to do now" |',
                    '| `/networks/solana/trending_pools` (read from 2 to 8 December 2026) | the trending row among the '
                    'conditions on "What to do now" |',
                    '| `/networks/solana/pools/{pool}/ohlcv/second` (read until 8 December 2026) | second candles of '
                    'the first 15 minutes: stored, not shown on any page |'):
            self.assertIn(row, part)

    def test_the_judge_path_says_what_to_expect(self):
        # 14.12. (clean-clone check): what a judge sees in steps 2, 3 and 5 is said before it happens
        from longtail import sample
        flat = lambda a, b: re.sub(r"\s+", " ", self.judges[self.judges.index(a):self.judges.index(b)])  # noqa: E731
        step2 = flat("**2. See the tracker pages", "**3. One live collection pass")
        self.assertIn('the tiles at the top and the main chart say "being filled"', step2)
        self.assertIn('"How complete each month is"', step2)
        self.assertIn(f"one progress line for every {sample.PROGRESS_EVERY} pools read", step2)
        self.assertIn("Ctrl+C stops the load with one line", step2)
        step3 = flat("**3. One live collection pass", "**4. Static report")
        self.assertIn('"too many requests"', step3)
        self.assertIn("says so in one line and stops with exit code 1; wait a minute and run it again", step3)
        step5 = self.judges[self.judges.index("**5. Check one token"):self.judges.index("**6. Reproduce the counts")]
        runs = [ln for ln in step5.splitlines() if ln.startswith("python3 -m longtail.check ") and "<" not in ln]
        self.assertEqual(len(runs), 1, runs)               # one line that runs as pasted, with no address in it
        self.assertIn("longtail/sample_pools.tsv", runs[0])
        self.assertIn("https://memesonar.app/coin/mihao#bondanje", self.judges)   # the section sits in a closed block

    def test_the_method_in_plain_words(self):
        method = re.sub(r"\s+", " ", self.part("## The method in plain words", "## How Coingecko API is used"))
        for must in ("**Dead.**", "at or below a tenth of the graduation price", "Dead is final",
                     "**Rug in the first 6 hours.**", "80% or more within 5 minutes",
                     "half of the level before the fall", "**Creator, by source.**",
                     "the creator wallet written in the token's pump.fun curve account",
                     "**Each graduation counts from when we first saw it.**",
                     '**Why "as found" numbers are too high.**', "mostly survivors were left to find",
                     "`longtail/lt2.py`"):
            self.assertIn(must, method)
        limits = re.sub(r"\s+", " ", self.judges[self.judges.index("\n## Limits\n"):])
        self.assertIn("pump.fun is 99.5% of the sample", limits)
        self.assertIn("a gap in our discovery, not a finding about those launchpads", limits)

    def test_new_endpoints_and_solana_reads_are_named(self):
        cg = self.part("## How Coingecko API is used", "## How Solana is used")
        for ep in ("/ohlcv/day`", "/ohlcv/minute`", "/tokens/{token}/info`", "`/onchain/pools/megafilter` again"):
            self.assertIn(ep, cg)
        for f in ("longtail/gecko.py", "longtail/check.py", "longtail/life.py", "longtail/crash.py",
                  "longtail/creators.py", "longtail/capture.py", "longtail/kohorta.py"):
            self.assertIn("`" + f + "`", cg)
        sol = self.part("## How Solana is used", "## Limits")
        for m in ("`getMultipleAccounts`", "`getSignaturesForAddress`", "`getTransaction`"):
            self.assertIn(m, sol)
        self.assertIn("no extra call", sol)                                  # the check's creator read

    def test_every_rug_names_the_first_six_hours_and_nobody_is_labelled(self):
        for piece in re.split(r"\n\s*\n|\n(?=- |\| )", self.judges):
            flat = re.sub(r"\s+", " ", piece)
            if re.search(r"\brug", flat, re.I):
                self.assertIn("first 6 hours", flat, flat[:90])
        for bad in ("scammer", "rugger", "serial", "—"):
            self.assertNotIn(bad, self.judges.lower(), bad)

    def test_modules_named_are_in_the_tree(self):
        named = set(re.findall(r"`((?:longtail|ui)/[a-z_0-9]+\.py)`", self.judges))
        self.assertEqual(set(), LT2_FILES - named, "the judges' part no longer names these")
        missing = sorted(n for n in named if not os.path.isfile(os.path.join(ROOT, n)))
        if missing and set(missing) <= LT2_FILES:
            self.skipTest("not merged into this tree yet: " + ", ".join(missing))
        self.assertEqual([], missing)

    def test_the_counts_command_is_one_lt2_takes(self):
        try:
            from longtail import lt2
        except ImportError:
            self.skipTest("longtail/lt2.py is not merged into this tree yet")
        import contextlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            gone = os.path.join(tmp, "longtail_sample", "survival.db")
            code = lt2.main(["--counts", "--db", gone])                      # the README's line, on a missing file
            self.assertFalse(os.path.exists(gone), "the command only reads: it never creates the database")
        self.assertEqual(code, 1)
        self.assertIn("no readable database", out.getvalue())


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
        names = [n for n in names if n != "ASISTENT_KEY_SHA256"]   # 22.12.: the app's own (ui/asistent), not the tracker's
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

    def test_gitignore_has_the_sample_list_step_2_downloads(self):
        """14.12. (clean-clone run): after README step 2 `git status` showed the downloaded list as untracked."""
        import run_longtail
        lines = {ln.strip() for ln in _read(".gitignore").splitlines()}
        self.assertIn(run_longtail.SAMPLE_LIST.replace(os.sep, "/"), lines)
        self.assertIn("sample --fetch-list", _judges_part(_read("README.md")))   # the step that writes the file


class KeyInstruction(unittest.TestCase):
    def test_backfill_message_names_the_variable_gecko_reads(self):
        from longtail import kljuc     # 22.12.: the client asks kljuc.pick() for its key
        self.assertIn("kljuc.pick", inspect.getsource(gecko))
        var = re.search(r"os\.environ\.get\(\"([A-Z0-9_]+)\"\)", inspect.getsource(kljuc._hack)).group(1)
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
