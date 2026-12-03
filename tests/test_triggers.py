"""起動関係の図（ops/triggers.yml と tools/triggers.py）。

見本のリポジトリ（tests/fixtures/triggers/repo）と見本の正本で各規則が落ちる・通ることを確かめ、本物の
observatory-data でも照合が通ること、生成物が正本と合うことを確かめる。PyYAML が無ければ skip（test.yml の
OBS_REQUIRE_SAT_DEPS=1 の段では必須）。毎日書き換わる docs/data は読まない。
"""
import copy
import importlib.util
import os
import re
import shutil
import tempfile
import unittest
from datetime import date

from tools import triggers as T

HAVE_YAML = importlib.util.find_spec("yaml") is not None
HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "triggers")
TODAY = date(2026, 12, 3)


@unittest.skipUnless(os.environ.get("OBS_REQUIRE_SAT_DEPS") == "1", "only enforced in the Tests workflow")
class TriggersDepsTest(unittest.TestCase):
    def test_pyyaml_is_installed(self):
        self.assertTrue(HAVE_YAML, "PyYAML is required in the Tests workflow (tools/triggers.py)")


class ExprAndCronTest(unittest.TestCase):
    """式と cron の読み（PyYAML は要らない）。"""

    def test_concurrency_group_on_main(self):
        self.assertEqual(T.eval_template("${{ github.ref == 'refs/heads/main' && 'collect' || format('collect-jso-{0}', github.ref) }}"),
                         "collect")
        self.assertEqual(T.eval_template("${{ github.event_name == 'push' && format('probe-{0}', github.ref_name) || 'exercises' }}"),
                         "exercises")
        self.assertEqual(T.eval_template("confirm-daily${{ github.event_name == 'push' && format('-probe-{0}', github.ref_name) || '' }}"),
                         "confirm-daily")
        self.assertEqual(T.eval_template("pr-${{ github.event.pull_request.number }}"), "pr-*")

    def test_cron_times(self):
        self.assertEqual(T.cron_times("13 1-23/2 * * *")[:2], [73, 193])
        self.assertEqual(len(T.cron_times("7,27,47 * * * *")), 72)
        self.assertEqual(T.cron_times("11 0,4,8,12,16,20 * * *")[1], 251)

    def test_git_add_paths(self):
        self.assertEqual(T.git_add_paths("git add docs/data/ew/indicators.json docs/data/ew/backtest.json"),
                         ["docs/data/ew/indicators.json", "docs/data/ew/backtest.json"])
        self.assertEqual(T.git_add_paths('[ -d x ] && git add -A -- docs/data/ocean/gfw'), ["docs/data/ocean/gfw"])
        self.assertEqual(T.git_add_paths('git add "$dest"'), [])
        self.assertEqual(T.git_add_paths('cd "$work"\ngit add -A'), [])  # 一時の作業場
        self.assertEqual(T.git_add_paths("git add -A"), ["."])

    def test_gate_tokens(self):
        self.assertEqual(T.gate_tokens("python -m unittest discover -s tests -t ."), ["unittest discover"])
        self.assertEqual(T.gate_tokens("python -m unittest discover -s tests -t . -p 'test_briefing_*.py'"),
                         ["unittest discover -p test_briefing_*.py"])
        self.assertEqual(T.gate_tokens("python -m unittest tests.test_ew tests.test_ew2"), ["tests.test_ew", "tests.test_ew2"])
        self.assertEqual(T.gate_tokens("npm test"), ["npm test"])


@unittest.skipUnless(HAVE_YAML, "PyYAML is not installed")
class FixtureRulesTest(unittest.TestCase):
    """見本のリポジトリで E1〜E8・W1〜W5 が落ちる・通る。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "repo")
        shutil.copytree(os.path.join(FIX, "repo"), self.root)
        self.spec = T.load_spec(os.path.join(FIX, "spec.yml"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_check(self, spec=None):
        found, _ = T.check(spec or self.spec, {"fixture": self.root}, TODAY)
        return [f for f in found if f.known is None]

    def rules(self, found, errors_only=True):
        return sorted({(f.rule, f.node) for f in found if not errors_only or f.rule in T.ERROR_RULES})

    def edit(self, rel, old, new):
        p = os.path.join(self.root, rel)
        with open(p, encoding="utf-8") as f:
            s = f.read()
        self.assertIn(old, s)
        with open(p, "w", encoding="utf-8") as f:
            f.write(s.replace(old, new))

    def write(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def test_fixture_passes(self):
        self.assertEqual(self.rules(self.run_check()), [])

    def test_e1_workflow_not_in_map(self):
        self.write(".github/workflows/extra.yml", "name: Extra\non:\n  workflow_dispatch:\njobs:\n  a:\n    runs-on: x\n"
                                                  "    timeout-minutes: 5\n    steps:\n      - run: echo\n")
        self.assertIn(("E1", "fixture:extra.yml"), self.rules(self.run_check()))

    def test_e1_e2_changed_cron(self):
        self.edit(".github/workflows/up.yml", "'17 3 * * *'", "'17 4 * * *'")
        self.assertEqual(self.rules(self.run_check()), [("E1", "fx/up"), ("E2", "fx/up")])

    def test_e1_undeclared_dispatch_and_url(self):
        self.edit("tools/clock.sh", "dispatch up.yml", "dispatch down.yml '{}'\ndispatch up.yml")
        self.assertIn(("E1", "fixture:tools/clock.sh"), self.rules(self.run_check()))
        self.edit("tools/clock.sh", 'curl -sS "$SITE/api/status"', "curl -sS https://notam-watch.pages.dev/data/manifest.json")
        msgs = [str(f) for f in self.run_check() if f.rule == "E1"]
        self.assertTrue(any("notam-watch.pages.dev" in m for m in msgs), msgs)

    def test_e1_dispatch_token(self):
        self.spec["nodes"]["fx/up"]["dispatches"][0]["token"] = "owner"
        self.assertIn(("E1", "fx/up"), self.rules(self.run_check()))

    def test_e2_missing_and_planned(self):
        self.spec["nodes"]["fx/new"] = {"repo": "fixture", "file": "new.yml", "name": "New", "concurrency": None,
                                        "timeout_min": 5, "starts": [{"dispatch": True}]}
        self.assertIn(("E2", "fx/new"), self.rules(self.run_check()))
        self.spec["nodes"]["fx/new"].update(state="planned", until="2026-12-20")
        self.assertEqual(self.rules(self.run_check()), [])
        self.spec["nodes"]["fx/new"]["until"] = "2026-12-01"
        self.assertIn(("E2", "fx/new"), self.rules(self.run_check()))

    def test_e3_unknown_workflow_run_name(self):
        self.edit(".github/workflows/down.yml", "workflows: [Up]", "workflows: [Upp]")
        self.spec["nodes"]["fx/down"]["starts"][0]["workflow_run"] = ["Upp"]
        self.assertEqual(self.rules(self.run_check()), [("E3", "fx/down")])

    def test_e4_1201_missing_dispatch(self):
        """12-01 の再現：bot が起こす上流（clock の dispatch）が下流を dispatch しないと、workflow_run は起きない。"""
        self.edit(".github/workflows/up.yml", 'run: gh api -X POST "repos/$GITHUB_REPOSITORY/actions/workflows/down.yml/dispatches" -f ref=main',
                  "run: echo no dispatch")
        del self.spec["nodes"]["fx/up"]["dispatches"]
        self.assertEqual(self.rules(self.run_check()), [("E4", "fx/down")])

    def test_e4_needs_fires_for(self):
        del self.spec["nodes"]["fx/down"]["starts"][0]["fires_for"]
        self.assertEqual(self.rules(self.run_check()), [("E4", "fx/down")])

    def test_e4_push_paths(self):
        self.spec["nodes"]["fx/down"]["starts"].append({"push": {"branches": ["main"], "paths": ["docs/data/up/**"]}})
        self.edit(".github/workflows/down.yml", "  workflow_dispatch:", "  workflow_dispatch:\n  push:\n    branches: [main]\n"
                                                                     "    paths: ['docs/data/up/**']")
        self.assertEqual(self.rules(self.run_check()), [("E4", "fx/down")])
        self.spec["nodes"]["fx/down"]["starts"][-1]["fires_for"] = "human_only"
        self.assertEqual(self.rules(self.run_check()), [])  # up は down を dispatch している

    def test_e5_fourth_level(self):
        spec = copy.deepcopy(self.spec)
        prev = "Up"
        for i in range(1, 5):
            spec["nodes"][f"fx/w{i}"] = {"repo": "fixture", "file": f"w{i}.yml", "name": f"W{i}", "timeout_min": 5,
                                         "starts": [{"workflow_run": [prev], "branches": ["main"]}], "monitor": {"none": "x"}}
            prev = f"W{i}"
        found = T.graph_rules(spec, TODAY)
        self.assertIn(("E5", "fx/w4"), self.rules(found))
        self.assertNotIn(("E5", "fx/w3"), self.rules(found))

    def test_e6_long_job_in_notam_auto_update(self):
        spec = copy.deepcopy(self.spec)
        spec["repos"]["notam-auto-update"] = {"short": "nw"}
        spec["nodes"]["nw/x"] = {"repo": "notam-auto-update", "file": "x.yml", "name": "X", "timeout_min": 17,
                                 "starts": [{"dispatch": True}]}
        self.assertIn(("E6", "nw/x"), self.rules(T.graph_rules(spec, TODAY)))
        spec["nodes"]["nw/x"]["timeout_exception"] = "定時の公開"
        self.assertNotIn(("E6", "nw/x"), self.rules(T.graph_rules(spec, TODAY)))

    def test_e7_monitor_required(self):
        del self.spec["nodes"]["fx/up"]["monitor"]
        self.assertEqual(self.rules(self.run_check()), [("E7", "fx/up")])

    def test_e8_timing(self):
        spec = copy.deepcopy(self.spec)
        spec["nodes"]["fx/late"] = {"repo": "fixture", "file": "late.yml", "name": "Late", "timeout_min": 5,
                                    "starts": [{"schedule": "27 3 * * *"}], "monitor": {"none": "x"}}
        spec["timing"] = [{"after": "fx/up", "node": "fx/late", "min_gap_min": 30}]
        self.assertIn(("E8", "fx/late"), self.rules(T.graph_rules(spec, TODAY)))
        spec["nodes"]["fx/late"]["starts"] = [{"schedule": "50 3 * * *"}]
        self.assertNotIn(("E8", "fx/late"), self.rules(T.graph_rules(spec, TODAY)))

    def test_w1_1127_new_collector_with_all_tests(self):
        """11-27 の再現：新しい収集が全試験を前に置くと落ちる。"""
        self.write(".github/workflows/grab.yml", "name: Grab\non:\n  schedule:\n    - cron: '5 6 * * *'\n"
                                                 "concurrency: grab\njobs:\n  a:\n    runs-on: x\n    timeout-minutes: 15\n"
                                                 "    steps:\n      - run: python -m unittest discover -s tests -t .\n"
                                                 "      - run: git add docs/data/grab\n")
        self.spec["nodes"]["fx/grab"] = {"repo": "fixture", "file": "grab.yml", "name": "Grab", "concurrency": "grab",
                                         "timeout_min": 15, "starts": [{"schedule": "5 6 * * *"}],
                                         "writes": ["docs/data/grab/"], "gate": ["unittest discover"],
                                         "monitor": {"none": "x"}}
        self.assertEqual(self.rules(self.run_check()), [("W1", "fx/grab")])
        # W2（schedule だけ）は警告で、落とさない
        self.assertIn(("W2", "fx/grab"), self.rules(self.run_check(), errors_only=False))

    def test_w3_shared_concurrency(self):
        self.edit(".github/workflows/down.yml", "group: down", "group: up")
        self.spec["nodes"]["fx/down"]["concurrency"] = "up"
        self.assertEqual(self.rules(self.run_check()), [("W3", "fx/down")])
        self.spec["shared_concurrency"] = {"fixture:up": ["fx/up", "fx/down"]}
        self.assertEqual(self.rules(self.run_check()), [])

    def test_w4_workflow_run_without_branches(self):
        self.edit(".github/workflows/down.yml", "    branches: [main]\n", "")
        del self.spec["nodes"]["fx/down"]["starts"][0]["branches"]
        found = self.run_check()
        self.assertEqual(self.rules(found), [])
        self.assertIn(("W4", "fx/down"), self.rules(found, errors_only=False))

    def test_w5_parent_directory(self):
        self.edit(".github/workflows/up.yml", "git add docs/data/up", "git add docs/data")
        self.assertEqual(self.rules(self.run_check()), [("W5", "fx/up")])

    def test_known(self):
        del self.spec["nodes"]["fx/up"]["monitor"]
        self.spec["known"] = [{"rule": "E7", "node": "fx/up", "reason": "見本", "until": "2026-12-31"}]
        self.assertEqual(self.rules(self.run_check()), [])
        self.spec["known"][0]["until"] = "2026-11-30"  # 期限切れから 3 日：猶予中は警告だけ
        found = self.run_check()
        self.assertEqual(self.rules(found), [])
        self.assertIn(("KW", "fx/up"), self.rules(found, errors_only=False))
        self.assertEqual(T.report(found, out=open(os.devnull, "w")), 0)
        self.spec["known"][0]["until"] = "2026-11-25"  # 8 日：誤り
        self.assertIn(("E7", "fx/up"), self.rules(self.run_check()))
        self.spec["nodes"]["fx/up"]["monitor"] = {"data": "見本"}
        self.spec["known"][0]["until"] = "2026-12-31"  # 直したのに known に残っている
        self.assertEqual(self.rules(self.run_check()), [("S", "fx/up")])

    def test_private_repo_uses_local_map(self):
        """非公開リポジトリ：公開の正本は別名だけ。対応表（ops/triggers-local.yml）がある時だけ照合する。"""
        import yaml
        self.spec["repos"]["fixture"]["visibility"] = "private"
        local = {"version": 1, "repo": "fixture", "nodes": {}}
        for n, nd in self.spec["nodes"].items():
            ld = local["nodes"][n] = {k: nd.pop(k) for k in ("file", "name", "concurrency", "gate", "code") if k in nd}
            ld["dispatches"] = [dict(d) for d in nd.get("dispatches") or []]
            for d in nd.get("dispatches") or []:
                d.pop("via", None)
        found, skipped = T.check(self.spec, {"fixture": self.root}, TODAY)
        self.assertEqual(skipped, ["fixture"])  # 対応表が無ければ照合しない
        os.makedirs(os.path.join(self.root, "ops"))
        with open(os.path.join(self.root, "ops", "triggers-local.yml"), "w", encoding="utf-8") as f:
            yaml.safe_dump(local, f, allow_unicode=True)
        self.assertEqual(self.rules(self.run_check()), [])
        # 公開の正本に実名を書くと落ちる
        self.spec["nodes"]["fx/up"]["file"] = "up.yml"
        self.assertEqual(self.rules(self.run_check()), [("S", "fx/up")])

    def test_schema(self):
        self.spec["nodes"]["fx/up"]["dispach"] = []
        self.assertEqual(self.rules(self.run_check()), [("S", "fx/up")])


# 本物の照合は known・planned の期限（今日の日付）で結果が変わるので、test.yml（OBS_REQUIRE_SAT_DEPS=1）だけで回す。
# 収集のワークフローの前段の全試験には入れない（期限切れ 1 つで収集が止まる 11-27 の形を作らない）。
@unittest.skipUnless(HAVE_YAML and os.environ.get("OBS_REQUIRE_SAT_DEPS") == "1",
                     "only in the Tests workflow (OBS_REQUIRE_SAT_DEPS=1); locally: python -m tools.triggers check")
class RealMapTest(unittest.TestCase):
    """本物の ops/triggers.yml と observatory-data。"""

    @classmethod
    def setUpClass(cls):
        cls.spec = T.load_spec()

    def test_check_passes(self):
        found, _ = T.check(self.spec, {"observatory-data": T.ROOT}, date.today())
        errors = [str(f) for f in found if f.known is None and f.rule in T.ERROR_RULES]
        self.assertEqual(errors, [], "python -m tools.triggers check")

    def test_generated_files_are_current(self):
        md, js = T.render(self.spec, write=False)
        self.assertEqual(T.read_text(T.OUT_MD), md, "python -m tools.triggers render で作り直す")
        self.assertEqual(T.read_text(T.OUT_JSON), js, "python -m tools.triggers render で作り直す")

    def test_1201_proto_dispatch_removed(self):
        """12-01：jso-update が proto を dispatch しないと E4（#216 の直しを外したもの）。"""
        spec = copy.deepcopy(self.spec)
        spec["nodes"]["od/jso-update"]["dispatches"] = []
        e4 = [f for f in T.graph_rules(spec, TODAY) if f.rule == "E4" and f.node == "od/proto"]
        self.assertTrue(any("od/jso-update" in f.msg for f in e4), [str(f) for f in e4])

    def test_no_private_names_in_public_files(self):
        """非公開リポジトリのノードは別名だけ：正本と生成物に、公開側にあるもの以外のワークフローのファイル名が出ない。"""
        for n, nd in self.spec["nodes"].items():
            if T.is_private_repo(self.spec, nd.get("repo")):
                self.assertFalse(T.PRIVATE_FORBIDDEN & set(nd), n)
                self.assertFalse(any(d.get("via") for d in nd.get("dispatches") or []), n)
        allowed = {"triggers.yml", "triggers-local.yml"}
        allowed |= set(os.listdir(os.path.join(T.ROOT, ".github", "workflows")))
        allowed |= {nd["file"] for nd in self.spec["nodes"].values()
                    if nd.get("file") and not T.is_private_repo(self.spec, nd.get("repo"))}
        md, js = T.render(self.spec, write=False)
        for label, text in (("triggers.yml", T.read_text(T.SPEC)), ("TRIGGERS.md", md), ("triggers.json", js)):
            names = set(re.findall(r"[\w.-]+\.ya?ml\b", text))
            self.assertEqual(sorted(names - allowed), [], label)

    def test_map_itself_is_not_scanned(self):
        """正本・生成物・照合器・試験の見本は、他サイトの URL・dispatch・git add の走査に入れない（#224 の初回の E1）。"""
        ex = T.extract_repo("observatory-data", T.ROOT, {})
        for item in ex["urls"] + [{"file": d["via"]} for d in ex["dispatches"]]:
            self.assertFalse(item["file"].startswith(("ops/", "tests/")) or item["file"] == "tools/triggers.py", item)
        self.assertFalse([f for f in ex["script_adds"] if f.startswith(("ops/", "tests/"))])

    def test_health_table_matches_health_py(self):
        real = T.read_health_table(T.ROOT)
        self.assertEqual(T.canon(T.health_table(self.spec)), T.canon(real))


if __name__ == "__main__":
    unittest.main()
