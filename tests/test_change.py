import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import prstate  # noqa: E402

PR = "https://github.com/o/r.js/pull/12"
COMPARE = "https://github.com/0xjgv/cos/compare/main...feat/direct-land#cos-cos/cos-direct-land"


class ChangeKey(unittest.TestCase):
    """prstate.change_key and change_ref, the one parser of a change's key."""

    def test_a_pr_url_in_each_spelling_a_caller_takes_has_one_key(self):
        for url in (PR, "https://github.com/O/R.js/pull/12", "HTTPS://GITHUB.COM/o/r.js/PULL/12", PR + "/",
                    PR + "?w=1", PR + "#issuecomment-1", PR + "#https://github.com/x/y/pull/3", PR + "/files",
                    PR + "/files#diff-1", PR + "/commits/abc?x=1", "https://github.com/o/r.js/pull/012"):
            with self.subTest(url):
                self.assertEqual(prstate.change_key(url), PR)
                self.assertEqual(prstate.change_ref(url), ("pr", ("o", "r.js", 12)))
        self.assertEqual(prstate.change_key("https://github.com/Some_Org-1/R/pull/9999999999"),
                         "https://github.com/some_org-1/r/pull/9999999999", "an underscore, ten digits")

    def test_a_compare_key_is_its_own_canonical_form_with_its_parts(self):
        self.assertEqual(prstate.change_key(COMPARE), COMPARE)
        self.assertEqual(prstate.change_ref(COMPARE),
                         ("compare", ("0xjgv", "cos", "main", "feat/direct-land", "cos-cos", "cos-direct-land")))
        branchy = "https://github.com/o/r/compare/release/1.2...Feat_X/a.b-c#cos-app.codex/t-1"
        self.assertEqual(prstate.change_ref(branchy),
                         ("compare", ("o", "r", "release/1.2", "Feat_X/a.b-c", "cos-app.codex", "t-1")),
                         "base and branch keep their case; a ledger name may hold a dot")

    def test_what_names_no_change_is_refused(self):
        for url in (None, 12, "", PR.replace("https", "http"), "github.com/o/r.js/pull/12", PR + " ",
                    "https://github.com/o/r/pull/0", "https://github.com/o/r/pull/00000000000",
                    "https://github.com/o/r/pull/12345678901", "https://github.com/o.x/r/pull/1",
                    "https://github.com/o/./pull/1", "https://github.com/o/../pull/1", "https://github.com/../r/pull/1",
                    PR + "/../13", PR + "/./files", PR + "/%2E%2e/13", "https://github.com/o/%2e%2e/pull/1",
                    "https://github.com/o/r/issues/7", "https://github.com/o/r/tree/main",
                    "https://gitlab.com/o/r/pull/1", "https://github.com/o/r/pull/1x",
                    # compare keys: canonical form alone, a fragment naming one ledger's task, refs from the strict set.
                    COMPARE.split("#")[0], COMPARE.replace("0xjgv", "0xJGV"), COMPARE.replace("/cos/", "/COS/"),
                    COMPARE + "/x", COMPARE.replace("#cos-cos/", "#"), COMPARE.replace("cos-direct-land", "Cos-x"),
                    COMPARE.replace("cos-direct-land", "a" * 64), COMPARE.replace("#cos-cos", "#.cos"),
                    COMPARE.replace("main...", "ma..in..."), COMPARE.replace("...feat/", "...feat//"),
                    COMPARE.replace("...feat/direct-land", "...feat/direct-land/"),
                    COMPARE.replace("...feat/direct-land", "....feat"),
                    COMPARE.replace("main...", "/main..."), COMPARE.replace("...feat", "...feat#2"),
                    COMPARE.replace("...feat", "...feat+x"), COMPARE.replace("...feat", "...feat@x"),
                    COMPARE.replace("main...", ""), COMPARE.replace("https://", "http://"),
                    "https://github.com/o/../compare/main...b#l/t", "https://github.com/o.x/r/compare/main...b#l/t"):
            with self.subTest(url):
                self.assertIsNone(prstate.change_ref(url))
                self.assertIsNone(prstate.change_key(url))


if __name__ == "__main__":
    unittest.main()
