"""起動関係の図（ops/triggers.yml）を実物と突き合わせる。

4 つのリポジトリ（observatory-data・notam-collector・notam-auto-update・observatory-watch）の定期実行・起動の辺・
読み書きを 1 つの正本に書き、各リポジトリの CI がその正本と実物（ワークフローの YAML・dispatch の呼び出し・
他サイトの URL・git add・health.py の監視表）を突き合わせる。設計：2部「起動関係の図（2026-12-03）」。

  python -m tools.triggers check [--repo NAME=ROOT ...] [--today YYYY-MM-DD]
      正本と実物の食い違い（E1・E2）と、正本の上の危ない形（E3〜E8・W1〜W5）を出す。新しい違反があれば終了コード 1。
      --repo を省くと observatory-data（このリポジトリ）だけを照合する。他のリポジトリの CI は
      `python3 <observatory-data>/tools/triggers.py check --repo notam-collector=.` のように回す。
  python -m tools.triggers render [--check]
      生成物 ops/TRIGGERS.md（図と表）と ops/triggers.json（機械が読む形）を書く。--check は書かずに、ずれていれば 1。
  python -m tools.triggers health-table [--out PATH]
      正本の monitor: {health: ...} から analysis/health.py の監視表（WORKFLOWS）を作る。
  python -m tools.triggers extract --repo NAME=ROOT
      実物から読んだもの（ワークフロー・dispatch・URL・git add）をそのまま出す（正本を書くときの下書き用）。

非公開リポジトリ（notam-auto-update・observatory-watch）のノードは、公開の正本では役目の別名だけで書く（所有者の決定、
2026-12-03）。別名と実物（ファイル名・name・concurrency・パス・試験の門）の対応は、非公開側の ops/triggers-local.yml に
書く。照合器はそれがある時だけ非公開側を照合する（公開側の CI では飛ばす）。

規則（設計 §5.1）
  E1 実物にあって図に無い  E2 図にあって実物に無い（state: planned は until まで許す）
  E3 workflow_run の宛先の名前がどのワークフローの name とも一致しない
  E4 bot（GITHUB_TOKEN）の起動に頼る辺  E5 workflow_run の 4 段目  E6 notam-auto-update の 15 分を超えるジョブ
  E7 定期・workflow_run・main への書き込みを持つのに monitor が無い  E8 時刻の約束（timing）を cron が破る
  W1 全試験を前に置く収集  W2 schedule だけの日次以上（警告）  W3 書いていない concurrency group の共有
  W4 workflow_run に branches が無い（警告）  W5 他のノードの出力を含む親ディレクトリを git add する
今ある違反は正本の known: に理由と期限を書く。新しい違反・期限切れ・「known に書いたが違反していない」で落ちる。

標準ライブラリと PyYAML（6.0.3）だけを使う。鍵は読まない（ネットワークにも出ない）。
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone

try:  # PyYAML は test.yml の numpy と同じ段で入れる。無ければ check などは止まる（試験は skip）
    import yaml
except ImportError:  # pragma: no cover - 環境次第
    yaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "ops", "triggers.yml")
OUT_MD = os.path.join(ROOT, "ops", "TRIGGERS.md")
OUT_JSON = os.path.join(ROOT, "ops", "triggers.json")
OUT_HEALTH = os.path.join(ROOT, "analysis", "health_workflows.json")  # health.py の監視表（WORKFLOWS）
THIS_REPO = "observatory-data"

ERROR_RULES = {"E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "W1", "W3", "W5", "S"}
WARN_RULES = {"W2", "W4", "E5w", "KW"}
# known の期限を過ぎても、この日数の間は警告にとどめる（関係の無い PR の CI が一斉に赤にならないように）。過ぎたら誤り
KNOWN_GRACE_DAYS = 7
RULE_TEXT = {
    "E1": "実物にあって図に無い", "E2": "図にあって実物に無い", "E3": "workflow_run の宛先の名前が無い",
    "E4": "bot の起動に頼る辺", "E5": "workflow_run の 4 段目", "E5w": "workflow_run の 4 段目（他の道あり）",
    "E6": "notam-auto-update の 15 分超のジョブ", "E7": "監視が無い", "E8": "時刻の約束を破る",
    "W1": "全試験を前に置く収集", "W2": "schedule だけの日次以上", "W3": "書いていない concurrency の共有",
    "W4": "workflow_run に branches が無い", "KW": "known の期限切れ（猶予中）", "W5": "他のノードの出力を含む git add", "S": "正本の書き方",
}

NODE_KEYS = {"repo", "kind", "file", "name", "concurrency", "timeout_min", "timeout_exception", "starts", "dispatches",
             "calls", "reads", "writes", "code", "gate", "monitor", "state", "until", "note", "slot_cron", "at_jst",
             "waits_for"}
START_EXTRA = {"role", "fires_for", "note", "state", "until"}
START_KINDS = {"schedule", "dispatch", "workflow_run", "push", "pull_request"}
DISPATCH_KEYS = {"to", "via", "token", "state", "until", "note"}
MONITOR_KEYS = {"health", "data", "by", "none"}
TOKENS = {"GITHUB_TOKEN", "owner", "worker-key", "secret"}
TOP_KEYS = {"version", "repos", "nodes", "screens", "timing", "shared_concurrency", "known", "expect"}
# 非公開リポジトリ（visibility: private）のノードは、公開の正本では役目の別名だけで書く。実物を特定できるもの（ファイル名・
# name・concurrency group・パス）は、非公開側の ops/triggers-local.yml（対応表）に書き、照合器はそれがある時だけ合わせる。
PRIVATE_FORBIDDEN = {"file", "name", "concurrency", "gate", "code"}
LOCAL_NAME = os.path.join("ops", "triggers-local.yml")
LOCAL_TOP = {"version", "repo", "url_scan", "scan_exclude", "nodes", "shared_concurrency"}
LOCAL_NODE_KEYS = {"file", "name", "concurrency", "timeout_min", "starts", "gate", "code", "dispatches", "note"}
WORKFLOW_KIND = "workflow"

# 他サイトの URL（X5）。末尾の区切り（引用符・括弧・カンマ・シェルの } など）は含めない
SITE_URL_RE = re.compile(
    r"https?://(?:notam-watch\.pages\.dev|observatory-watch\.pages\.dev|2wrr6c7mmj-jpg\.github\.io/observatory-data"
    r"|raw\.githubusercontent\.com/2wrr6c7mmj-jpg/)[^\s\"'`<>(){}\[\],;\\]*")
# dispatch の呼び出し（X2）
DISPATCH_RES = [
    re.compile(r"actions/workflows/([\w.-]+\.ya?ml)/dispatches"),
    re.compile(r"\bgh\s+workflow\s+run\s+([\w.-]+\.ya?ml)"),
    re.compile(r"\bdispatch\(\s*['\"]([\w.-]+\.ya?ml)['\"]"),
    re.compile(r"(?:^|[\s($])dispatch\s+([\w.-]+\.ya?ml)\b"),
    re.compile(r"\bworkflow\s*:\s*['\"]([\w.-]+\.ya?ml)['\"]"),  # 宛先を定数に持つもの
]
GIT_ADD_RE = re.compile(r"\bgit\s+add\b([^\n;&|]*)")
TEXT_EXT = (".yml", ".yaml", ".sh", ".py", ".mjs", ".js", ".ts", ".tsx", ".cjs", ".jsonc")
DEFAULT_SCAN_EXCLUDE = ["tests/**", "**/tests/**", "**/test/**", "**/*.test.mjs", "**/*.test.js", "**/*.test.ts",
                        "**/fixtures/**", "docs/**", "**/node_modules/**", "**/*.md", "**/__pycache__/**",
                        "probe-raw/**", "**/vendor/**", "ops/**"]  # ops/ は正本と生成物（URL を書いている）


# ------------------------------------------------------------------ 道具

def glob_re(pattern: str) -> re.Pattern:
    """`**` を使える glob を正規表現に。`a/**` は a の下の全部、`**/x` はどの深さの x にも当たる。"""
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?"); i += 3; continue
        if pattern.startswith("**", i):
            out.append(".*"); i += 2; continue
        out.append("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c)); i += 1
    return re.compile("^" + "".join(out) + "$")


def matches(path: str, patterns) -> bool:
    return any(glob_re(p).match(path) for p in patterns or [])


def path_parts(p: str):
    return [x for x in p.strip().strip("/").split("/") if x and x != "."]


def is_ancestor(a: str, b: str, proper=False) -> bool:
    """a が b の親（または同じ）か。パスの区切りで比べる。"""
    pa, pb = path_parts(a), path_parts(b)
    if len(pa) > len(pb) or (proper and len(pa) == len(pb)):
        return False
    return pb[:len(pa)] == pa


def url_compatible(a: str, b: str) -> bool:
    a, b = a.rstrip("/"), b.rstrip("/")
    return a.startswith(b) or b.startswith(a)


def parse_day(s) -> date | None:
    if isinstance(s, date):
        return s
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def canon(v):
    """比べるための正規形（dict は鍵順、list は並べ替え）。"""
    if isinstance(v, dict):
        return {k: canon(v[k]) for k in sorted(v)}
    if isinstance(v, (list, tuple)):
        items = [canon(x) for x in v]
        return sorted(items, key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True))
    return v


def ckey(v) -> str:
    return json.dumps(canon(v), ensure_ascii=False, sort_keys=True)


# ------------------------------------------------------------------ GitHub の式（concurrency.group の評価）

_TOK = re.compile(r"\s*(?:('(?:[^']|'')*')|(==|!=|&&|\|\||!|\(|\)|,)|([A-Za-z_][\w.\-]*)|(\d+))")


def eval_expr(expr: str, ctx: dict):
    """`${{ }}` の中身を評価する（文字列・識別子・== != && || ! ( ) format()）。知らない識別子は '*'。"""
    toks, pos = [], 0
    while pos < len(expr):
        m = _TOK.match(expr, pos)
        if not m or m.end() == pos:
            if expr[pos:].strip() == "":
                break
            raise ValueError(f"式を読めない: {expr!r}")
        pos = m.end()
        if m.group(1) is not None:
            toks.append(("s", m.group(1)[1:-1].replace("''", "'")))
        elif m.group(2):
            toks.append(("o", m.group(2)))
        elif m.group(3):
            toks.append(("i", m.group(3)))
        elif m.group(4):
            toks.append(("s", m.group(4)))
    i = 0

    def peek():
        return toks[i] if i < len(toks) else (None, None)

    def take():
        nonlocal i
        i += 1
        return toks[i - 1]

    def truthy(v):
        return bool(v) and v != "false"

    def p_or():
        v = p_and()
        while peek() == ("o", "||"):
            take(); r = p_and(); v = v if truthy(v) else r
        return v

    def p_and():
        v = p_eq()
        while peek() == ("o", "&&"):
            take(); r = p_eq(); v = r if truthy(v) else v
        return v

    def p_eq():
        v = p_un()
        while peek() in (("o", "=="), ("o", "!=")):
            op = take()[1]; r = p_un()
            same = str(v).lower() == str(r).lower()
            v = same if op == "==" else not same
        return v

    def p_un():
        if peek() == ("o", "!"):
            take(); return not truthy(p_un())
        return p_prim()

    def p_prim():
        t = take()
        if t[0] == "s":
            return t[1]
        if t == ("o", "("):
            v = p_or(); take(); return v
        if t[0] == "i":
            if peek() == ("o", "("):
                take(); args = []
                while peek() != ("o", ")"):
                    args.append(p_or())
                    if peek() == ("o", ","):
                        take()
                take()
                if t[1] == "format":
                    s = str(args[0])
                    for k, a in enumerate(args[1:]):
                        s = s.replace("{%d}" % k, str(a))
                    return s
                return "*"
            if t[1] in ("true", "false"):
                return t[1] == "true"
            return ctx.get(t[1], "*")
        raise ValueError(f"式を読めない: {expr!r}")

    return p_or()


MAIN_CTX = {"github.event_name": "workflow_dispatch", "github.ref": "refs/heads/main", "github.ref_name": "main",
            "github.head_ref": "", "github.base_ref": ""}


def eval_template(s, ctx=MAIN_CTX):
    if s is None:
        return None
    s = str(s)

    def rep(m):
        v = eval_expr(m.group(1), ctx)
        return "" if v is False else str(v)
    return re.sub(r"\$\{\{(.*?)\}\}", rep, s)


# ------------------------------------------------------------------ 抽出（X1〜X8）

def list_files(root: str):
    """リポジトリのファイル（git が追跡しているもの。git でなければ全部）。root からの相対パス。"""
    try:
        out = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True)
        names = [n for n in out.stdout.decode("utf-8", "replace").split("\0") if n]
        if names:
            return sorted(n for n in names if os.path.isfile(os.path.join(root, n)))
    except (OSError, subprocess.CalledProcessError):
        pass
    found = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules", "__pycache__")]
        for f in files:
            found.append(os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/"))
    return sorted(found)


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def norm_on(on) -> list:
    """ワークフローの on: を starts の形（[{schedule: cron}, {dispatch: true}, ...]）に。"""
    if isinstance(on, str):
        on = {on: None}
    elif isinstance(on, list):
        on = {k: None for k in on}
    out = []
    for kind, v in (on or {}).items():
        if kind == "schedule":
            out += [{"schedule": str(c.get("cron"))} for c in (v or [])]
        elif kind == "workflow_dispatch":
            out.append({"dispatch": True})
        elif kind == "workflow_run":
            v = v or {}
            s = {"workflow_run": list(v.get("workflows") or [])}
            if v.get("branches"):
                s["branches"] = list(v["branches"])
            if v.get("types") and list(v["types"]) != ["completed"]:
                s["types"] = list(v["types"])
            out.append(s)
        elif kind in ("push", "pull_request"):
            v = v or {}
            out.append({kind: {k: list(v[k]) for k in ("branches", "paths", "paths-ignore", "tags") if v.get(k)}})
        else:
            out.append({kind: True})
    return out


def norm_start(s: dict) -> dict:
    """正本の starts の 1 行から注釈（role・fires_for など）を除き、実物と同じ形に。"""
    s = {k: v for k, v in s.items() if k not in START_EXTRA}
    for kind in ("push", "pull_request"):
        if kind in s and (s[kind] is True or s[kind] is None):
            s[kind] = {}
    if "schedule" in s:
        s["schedule"] = str(s["schedule"])
    return s


def step_token(env: dict, text: str = "") -> str | None:
    vals = " ".join(str(v) for v in (env or {}).values())
    names = set((env or {}).keys())
    if "github.token" in vals or "secrets.GITHUB_TOKEN" in vals or "PUSH_TOKEN_FILE" in names:
        return "GITHUB_TOKEN"
    if "secrets." in vals:
        return "secret"
    return None


def gate_tokens(text: str) -> list:
    out = []
    for m in re.finditer(r"unittest\s+discover\b([^\n;&|]*)", text):
        pat = re.search(r"-p\s+['\"]?([^'\"\s]+)", m.group(1))
        out.append(f"unittest discover -p {pat.group(1)}" if pat else "unittest discover")
    if re.search(r"\bnpm\s+(?:run\s+)?test\b", text):
        out.append("npm test")
    for m in re.finditer(r"python3?\s+-m\s+unittest\s+((?:[\w.]+\s*)+)", text):
        out += [t for t in m.group(1).split() if t.startswith("tests.")]
    for m in re.finditer(r"node\s+--test\s+([^\n;&|]+)", text):
        out += [t for t in m.group(1).split() if not t.startswith("-")]
    return out


def git_add_paths(text: str) -> list:
    """run ブロックの git add の引数（変数を含むものは除く）。一時の作業場（cd・git init の後）の add -A は数えない。"""
    out = []
    temp = bool(re.search(r"\bgit\s+init\b|(?:^|\n)\s*cd\s", text))
    for m in GIT_ADD_RE.finditer(text):
        args = m.group(1).split("2>")[0].split()
        paths, whole = [], False
        for a in args:
            a = a.strip("'\"")
            if a in ("-A", "--all", "."):
                whole = True
            elif a.startswith("-") or not a or "$" in a or "*" in a:
                continue
            else:
                paths.append(a.rstrip("/"))
        if paths:
            out += paths
        elif whole and not temp:
            out.append(".")
    return out


def load_workflow(path: str):
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    on = d.get("on", d.get(True))
    conc = d.get("concurrency")
    group = conc.get("group") if isinstance(conc, dict) else conc
    jobs = d.get("jobs") or {}
    if group is None:
        for j in jobs.values():
            c = j.get("concurrency")
            if c:
                group = c.get("group") if isinstance(c, dict) else c
                break
    timeouts = [int(j.get("timeout-minutes", 360)) for j in jobs.values() if isinstance(j, dict)]
    steps = []
    for j in jobs.values():
        jenv = j.get("env") or {}
        for s in j.get("steps") or []:
            if isinstance(s, dict) and s.get("run"):
                steps.append({"run": str(s["run"]), "env": {**jenv, **(s.get("env") or {})}})
    gate, adds = [], []
    for s in steps:
        gate += gate_tokens(s["run"])
        adds += git_add_paths(s["run"])
    return {
        "name": d.get("name"), "starts": norm_on(on),
        "concurrency": eval_template(group) if group is not None else None,
        "timeout_min": max(timeouts) if timeouts else None,
        "gate": sorted(set(gate)), "adds": sorted(set(adds)), "steps": steps,
    }


def extract_repo(name: str, root: str, repo_cfg: dict) -> dict:
    """1 つのリポジトリの実物から読む：ワークフロー（X1・X3・X4・X8）、dispatch（X2）、URL（X5）、監視表（X7）。"""
    wdir = os.path.join(root, ".github", "workflows")
    workflows = {}
    if os.path.isdir(wdir):
        for f in sorted(os.listdir(wdir)):
            if f.endswith((".yml", ".yaml")):
                workflows[f] = load_workflow(os.path.join(wdir, f))
    files = list_files(root)
    exclude = DEFAULT_SCAN_EXCLUDE + list(repo_cfg.get("scan_exclude") or [])
    url_scan = repo_cfg.get("url_scan", ["**"])
    dispatches, urls, script_adds = [], [], {}
    for rel in files:
        if not rel.endswith(TEXT_EXT) or matches(rel, exclude):
            continue
        text = read_text(os.path.join(root, rel))
        if not text:
            continue
        for rx in DISPATCH_RES:
            for m in rx.finditer(text):
                dispatches.append({"via": rel, "to": m.group(1)})
        if matches(rel, url_scan):
            for m in SITE_URL_RE.finditer(text):
                urls.append({"file": rel, "url": m.group(0)})
        if rel.endswith(".sh") and "git add" in text:
            script_adds[rel] = sorted(set(git_add_paths(text)))
    # dispatch の鍵（X3）：ワークフローの中の呼び出しはそのステップの env、スクリプトはそれを動かすステップの env
    seen, out = set(), []
    for d in dispatches:
        k = (d["via"], d["to"])
        if k in seen:
            continue
        seen.add(k)
        toks = set()
        if d["via"].startswith(".github/workflows/"):
            wf = workflows.get(os.path.basename(d["via"]))
            for s in (wf or {}).get("steps", []):
                if d["to"] in s["run"]:
                    t = step_token(s["env"])
                    if t:
                        toks.add(t)
        else:
            for wf in workflows.values():
                for s in wf["steps"]:
                    if d["via"] in s["run"]:
                        t = step_token(s["env"])
                        if t:
                            toks.add(t)
        out.append({**d, "tokens": sorted(toks)})
    health = None
    hp = os.path.join(root, "analysis", "health.py")
    if name == THIS_REPO and os.path.isfile(hp):
        health = read_health_table(root)
    uniq_urls = sorted({(u["file"], u["url"]) for u in urls})
    return {"workflows": workflows, "dispatches": out, "urls": [{"file": f, "url": u} for f, u in uniq_urls],
            "script_adds": script_adds, "health": health, "files": files}


def read_health_table(root: str):
    """analysis/health.py の監視表（X7）。health_workflows.json があればそれ、無ければ WORKFLOWS の字面（ast）。"""
    js = os.path.join(root, "analysis", "health_workflows.json")
    if os.path.isfile(js):
        with open(js, encoding="utf-8") as f:
            return json.load(f)
    tree = ast.parse(read_text(os.path.join(root, "analysis", "health.py")))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "WORKFLOWS" for t in node.targets):
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None


# ------------------------------------------------------------------ 正本

def load_spec(path=SPEC) -> dict:
    if yaml is None:
        raise SystemExit("PyYAML が要る（pip install pyyaml==6.0.3）")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


class Finding:
    def __init__(self, rule, node, msg, scope=None):
        self.rule, self.node, self.msg, self.scope = rule, node, msg, scope
        self.known = None

    def __str__(self):
        return f"{self.rule} {self.node}: {self.msg}"


def node_repo(spec, n):
    return (spec["nodes"].get(n) or {}).get("repo")


def is_workflow(nd):
    return nd.get("kind", WORKFLOW_KIND) == WORKFLOW_KIND


def is_planned(x):
    return (x or {}).get("state") == "planned"


def probe_only(nd) -> bool:
    st = [norm_start(s) for s in nd.get("starts") or []]
    if not st:
        return False
    for s in st:
        if "push" not in s:
            return False
        br = s["push"].get("branches") or []
        if not br or any(b == "main" for b in br):
            return False
    return True


def pr_only(nd) -> bool:
    st = [norm_start(s) for s in nd.get("starts") or []]
    return bool(st) and all("pull_request" in s or ("push" in s and "main" in (s["push"].get("branches") or [])
                                                    and not nd.get("writes")) for s in st)


def main_writer(nd) -> bool:
    if not is_workflow(nd) or probe_only(nd):
        return False
    return any(is_repo_path(w) for w in nd.get("writes") or [])


def is_repo_path(w) -> bool:
    """writes の 1 つがこのリポジトリのパスか（branch:・cf:・URL・説明の文は違う）。"""
    return isinstance(w, str) and bool(re.match(r"^[A-Za-z0-9_.\-/<>*]+$", w)) and ":" not in w


def collector(nd) -> bool:
    if not is_workflow(nd) or probe_only(nd) or not nd.get("writes"):
        return False
    kinds = {k for s in nd.get("starts") or [] for k in norm_start(s)}
    return bool(kinds & {"schedule", "dispatch", "workflow_run"})


def validate(spec) -> list:
    """正本の書き方（S）：知らない鍵、無いノードへの参照、形の誤り。"""
    out = []
    for k in spec:
        if k not in TOP_KEYS:
            out.append(Finding("S", "-", f"知らない最上位の鍵 {k}"))
    repos = spec.get("repos") or {}
    nodes = spec.get("nodes") or {}
    for n, nd in nodes.items():
        if not isinstance(nd, dict):
            out.append(Finding("S", n, "ノードが dict でない")); continue
        for k in nd:
            if k not in NODE_KEYS:
                out.append(Finding("S", n, f"知らない鍵 {k}"))
        if nd.get("repo") and nd["repo"] not in repos:
            out.append(Finding("S", n, f"知らないリポジトリ {nd['repo']}"))
        private = (repos.get(nd.get("repo")) or {}).get("visibility") == "private"
        if private:
            for k in sorted(PRIVATE_FORBIDDEN & set(nd)):
                out.append(Finding("S", n, f"非公開のノードに {k} を書かない（ops/triggers-local.yml に書く）"))
            for d in nd.get("dispatches") or []:
                if d.get("via"):
                    out.append(Finding("S", n, "非公開のノードの dispatches に via を書かない（対応表に書く）"))
            for st in nd.get("starts") or []:
                for kind in ("push", "pull_request"):
                    if isinstance(st.get(kind), dict) and set(st[kind]) - {"branches"}:
                        out.append(Finding("S", n, f"非公開のノードの {kind} に paths などを書かない（対応表に書く）"))
        if is_workflow(nd) and private:
            if "starts" not in nd:
                out.append(Finding("S", n, "starts が無い"))
        elif is_workflow(nd):
            for k in ("repo", "file", "name", "starts"):
                if k not in nd:
                    out.append(Finding("S", n, f"{k} が無い"))
            short = (repos.get(nd.get("repo")) or {}).get("short")
            if short and nd.get("file") and n != f"{short}/{re.sub(r'.ya?ml$', '', nd['file'])}":
                out.append(Finding("S", n, f"ノード名は {short}/<ファイル名> にする"))
        for s in nd.get("starts") or []:
            kinds = set(s) - START_EXTRA - {"branches", "types"}
            if len(kinds) != 1 or not kinds <= START_KINDS:
                out.append(Finding("S", n, f"starts の行の形が違う: {s}"))
            if s.get("fires_for") not in (None, "owner_only", "human_only"):
                out.append(Finding("S", n, f"fires_for は owner_only か human_only: {s}"))
            if s.get("role") not in (None, "main", "fallback"):
                out.append(Finding("S", n, f"role は main か fallback: {s}"))
        for d in nd.get("dispatches") or []:
            for k in d:
                if k not in DISPATCH_KEYS:
                    out.append(Finding("S", n, f"dispatches の知らない鍵 {k}"))
            if d.get("to") not in nodes:
                out.append(Finding("S", n, f"dispatches の宛先 {d.get('to')} がノードに無い"))
            if d.get("token") not in TOKENS:
                out.append(Finding("S", n, f"dispatches の token は {sorted(TOKENS)} のどれか: {d}"))
        for c in nd.get("calls") or []:
            if c not in nodes:
                out.append(Finding("S", n, f"calls の宛先 {c} がノードに無い"))
        mon = nd.get("monitor")
        if mon is not None and (not isinstance(mon, dict) or not set(mon) or not set(mon) <= MONITOR_KEYS):
            out.append(Finding("S", n, f"monitor の形が違う: {mon}"))
        if mon and mon.get("by") and mon["by"] not in nodes:
            out.append(Finding("S", n, f"monitor.by の {mon['by']} がノードに無い"))
        if is_planned(nd) and not parse_day(nd.get("until")):
            out.append(Finding("S", n, "state: planned には until（日付）が要る"))
    for t in spec.get("timing") or []:
        for k in ("after", "node"):
            if t.get(k) not in nodes:
                out.append(Finding("S", "-", f"timing の {k} {t.get(k)} がノードに無い"))
    for k in spec.get("known") or []:
        if not k.get("reason") or not parse_day(k.get("until")) or k.get("rule") not in RULE_TEXT:
            out.append(Finding("S", str(k.get("node")), f"known には rule・reason・until が要る: {k}"))
        if k.get("node") not in nodes:
            out.append(Finding("S", str(k.get("node")), "known のノードが無い"))
    for screen, items in (spec.get("screens") or {}).items():
        if not isinstance(items, list):
            out.append(Finding("S", screen, "screens は一覧にする"))
    return out


# ------------------------------------------------------------------ 照合（E1・E2・W5）

def compare_repo(spec, repo, ex, today) -> list:
    out = []
    nodes = {n: nd for n, nd in spec["nodes"].items() if nd.get("repo") == repo}
    wf_nodes = {nd["file"]: n for n, nd in nodes.items() if is_workflow(nd) and nd.get("file")}

    def expired(x):
        return is_planned(x) and parse_day(x.get("until")) and parse_day(x["until"]) < today

    # X1：ワークフロー
    for f, real in ex["workflows"].items():
        n = wf_nodes.get(f)
        if not n:
            out.append(Finding("E1", f"{repo}:{f}", "ワークフローが図に無い", repo)); continue
        nd = nodes[n]
        if nd.get("name") != real["name"]:
            out.append(Finding("E1", n, f"name が違う：図 {nd.get('name')!r}・実物 {real['name']!r}", repo))
        decl = {ckey(norm_start(s)) for s in nd.get("starts") or [] if not is_planned(s)}
        plan = {ckey(norm_start(s)) for s in nd.get("starts") or [] if is_planned(s)}
        have = {ckey(s) for s in real["starts"]}
        for s in sorted(have - decl - plan):
            out.append(Finding("E1", n, f"起動が図に無い：{s}", repo))
        for s in sorted(decl - have):
            out.append(Finding("E2", n, f"図の起動が実物に無い：{s}", repo))
        if nd.get("concurrency") != real["concurrency"]:
            out.append(Finding("E1", n, f"concurrency が違う：図 {nd.get('concurrency')!r}・実物 {real['concurrency']!r}",
                               repo))
        if nd.get("timeout_min") != real["timeout_min"]:
            out.append(Finding("E1", n, f"timeout_min が違う：図 {nd.get('timeout_min')}・実物 {real['timeout_min']}", repo))
        if sorted(nd.get("gate") or []) != real["gate"]:
            out.append(Finding("E1", n, f"gate（試験の門）が違う：図 {sorted(nd.get('gate') or [])}・実物 {real['gate']}",
                               repo))
    for f, n in wf_nodes.items():
        if f not in ex["workflows"]:
            nd = nodes[n]
            if expired(nd):
                out.append(Finding("E2", n, f"state: planned の期限 {nd['until']} を過ぎたのに {f} が無い", repo))
            elif not is_planned(nd):
                out.append(Finding("E2", n, f"{f} が実物に無い", repo))
    for n, nd in nodes.items():
        if is_planned(nd) and expired(nd) and nd.get("file") in ex["workflows"]:
            out.append(Finding("E2", n, f"state: planned の期限 {nd['until']} を過ぎた（実物はある。planned を外す）", repo))

    # X2・X3：dispatch の呼び出し
    decl_d = {}
    for n, nd in spec["nodes"].items():
        for d in nd.get("dispatches") or []:
            tgt = spec["nodes"].get(d["to"]) or {}
            if tgt.get("repo") == repo or nd.get("repo") == repo:
                decl_d.setdefault((d.get("via"), tgt.get("file")), []).append((n, d))
    found = {(d["via"], d["to"]): d for d in ex["dispatches"]}
    for (via, to), d in sorted(found.items()):
        owners = decl_d.get((via, to))
        if not owners:
            out.append(Finding("E1", f"{repo}:{via}", f"{to} を dispatch している（図に無い）", repo)); continue
        for n, dd in owners:
            if d["tokens"] and dd.get("token") not in d["tokens"]:
                out.append(Finding("E1", n, f"{via} → {to} の鍵が違う：図 {dd.get('token')}・実物 {d['tokens']}", repo))
    for (via, to), owners in sorted(decl_d.items(), key=lambda x: str(x[0])):
        for n, dd in owners:
            if node_repo(spec, n) != repo or (via, to) in found:
                continue
            if is_planned(dd):
                if expired(dd):
                    out.append(Finding("E2", n, f"planned の dispatch（{via} → {to}）の期限 {dd['until']} を過ぎた", repo))
                continue
            if is_planned(nodes.get(n)) or is_planned(spec["nodes"].get(dd["to"])):
                continue
            out.append(Finding("E2", n, f"図の dispatch（{via} → {to}）が実物に無い", repo))

    # X5：他サイトの URL。ファイルの持ち主は code: とワークフローのファイル
    def owners_of(rel):
        res = []
        for n, nd in nodes.items():
            if (is_workflow(nd) and rel == f".github/workflows/{nd.get('file')}") or matches(rel, nd.get("code")):
                res.append(n)
        return res

    def declared_urls(nd):
        vals = list(nd.get("reads") or []) + list(nd.get("writes") or [])
        return [v for v in vals if isinstance(v, str) and v.startswith("http")]
    for u in ex["urls"]:
        own = owners_of(u["file"])
        if not own:
            out.append(Finding("E1", f"{repo}:{u['file']}", f"他サイトの URL {u['url']} を持つが、持ち主のノードが無い（code:）",
                               repo)); continue
        ok = any(url_compatible(u["url"], d) for n in own for d in declared_urls(nodes[n]))
        if not ok:
            out.append(Finding("E1", own[0], f"{u['file']} の {u['url']} が reads・writes に無い", repo))
    url_scan = ((spec.get("repos") or {}).get(repo) or {}).get("url_scan", ["**"])
    for n, nd in nodes.items():
        if is_planned(nd):
            continue
        # 図の URL は、ノードのファイルのどれかが URL を探す範囲（url_scan）にある時だけ確かめる
        if not any(matches(f, url_scan) and n in owners_of(f) for f in ex["files"]):
            continue
        mine = [u for u in ex["urls"] if n in owners_of(u["file"])]
        for d in nd.get("reads") or []:
            if not isinstance(d, str) or not SITE_URL_RE.match(d):
                continue
            if not any(url_compatible(u["url"], d) for u in mine):
                out.append(Finding("E2", n, f"図の {d} を、ノードのコード（file・code:）が読んでいない", repo))

    # X4・W5：git add
    for n, nd in nodes.items():
        if not is_workflow(nd) or nd.get("file") not in ex["workflows"]:
            continue
        adds = list(ex["workflows"][nd["file"]]["adds"])
        for rel, paths in ex["script_adds"].items():
            if matches(rel, nd.get("code")):
                adds += paths
        writes = [w for w in nd.get("writes") or [] if is_repo_path(w)]
        for p in sorted(set(adds)):
            if any(is_ancestor(w, p) for w in writes):
                pass
            elif any(is_ancestor(p, w, proper=True) for w in writes):
                out.append(Finding("W5", n, f"git add {p} が図の書き込み {writes} より広い", repo))
                continue
            else:
                out.append(Finding("E1", n, f"git add {p} が writes に無い", repo))
                continue
            if probe_only(nd):
                continue
            for m, md in spec["nodes"].items():
                if m == n or md.get("repo") != repo or not main_writer(md):
                    continue
                inner = [w for w in md.get("writes") or [] if is_ancestor(p, str(w), proper=True)]
                if inner:
                    out.append(Finding("W5", n, f"git add {p} が {m} の出力 {inner} を含む", repo))

    # X7：監視表（health.py）
    if repo == THIS_REPO and ex.get("health") is not None:
        real = {w["file"]: w for w in ex["health"]}
        want = {e["file"]: e for e in health_table(spec)}
        for f in sorted(set(real) - set(want)):
            out.append(Finding("E1", f"{repo}:{f}", "health.py の監視表にあるが、図の monitor: {health: ...} に無い", repo))
        for f in sorted(set(want) - set(real)):
            n = wf_nodes.get(f, f)
            out.append(Finding("E2", n, "図の monitor: {health: ...} が health.py の監視表に無い", repo))
        for f in sorted(set(real) & set(want)):
            if canon(real[f]) != canon(want[f]):
                out.append(Finding("E1", wf_nodes.get(f, f), f"監視表の行が違う：図 {want[f]}・実物 {real[f]}", repo))
    return out


# ------------------------------------------------------------------ 正本の上の規則（E3〜E8・W1〜W4）

def cron_times(expr: str) -> list:
    """cron の分と時から、1 日の中の分（0〜1439）の一覧。日・月・曜日は見ない。"""
    parts = str(expr).split()
    if len(parts) < 2:
        return []

    def field(s, lo, hi):
        vals = set()
        for item in s.split(","):
            step = 1
            if "/" in item:
                item, st = item.split("/"); step = int(st)
            if item == "*":
                a, b = lo, hi
            elif "-" in item:
                a, b = (int(x) for x in item.split("-"))
            else:
                a = int(item); b = a if step == 1 else hi
            vals.update(range(a, b + 1, step))
        return sorted(vals)
    return sorted(h * 60 + m for h in field(parts[1], 0, 23) for m in field(parts[0], 0, 59))


def node_times(spec, n, main_only=True) -> list:
    nd = spec["nodes"][n]
    t = []
    for s in nd.get("starts") or []:
        if "schedule" in s and not is_planned(s) and (not main_only or s.get("role", "main") == "main"):
            t += cron_times(s["schedule"])
    if not t:
        for m, md in spec["nodes"].items():
            if md.get("slot_cron") and any(d.get("to") == n for d in md.get("dispatches") or []):
                t += cron_times(md["slot_cron"])
    return sorted(set(t))


def edges(spec) -> list:
    """起動の辺（dispatch・workflow_run・push）と呼び出し（calls）。"""
    nodes = spec["nodes"]
    by_name = {}
    for n, nd in nodes.items():
        if is_workflow(nd) and nd.get("name"):
            by_name.setdefault((nd["repo"], nd["name"]), n)
    out = []
    for n, nd in nodes.items():
        for d in nd.get("dispatches") or []:
            out.append({"from": n, "to": d["to"], "kind": "dispatch", "token": d.get("token"), "via": d.get("via"),
                        **({"state": "planned", "until": str(d["until"])} if is_planned(d) else {})})
        for c in nd.get("calls") or []:
            out.append({"from": n, "to": c, "kind": "call"})
        for s in nd.get("starts") or []:
            if "workflow_run" in s:
                for name in s["workflow_run"]:
                    up = by_name.get((nd.get("repo"), name))
                    e = {"from": up or f"?{name}", "to": n, "kind": "workflow_run"}
                    if s.get("branches"):
                        e["branches"] = s["branches"]
                    if s.get("fires_for"):
                        e["fires_for"] = s["fires_for"]
                    out.append(e)
            if "push" in s and "main" in ((s.get("push") or {}).get("branches") or []):
                paths = (s.get("push") or {}).get("paths") or []
                for m, md in nodes.items():
                    if m != n and md.get("repo") == nd.get("repo") and main_writer(md):
                        hit = [w for w in md.get("writes") or [] for p in paths
                               if is_ancestor(p.split("*")[0].rstrip("/"), str(w)) or
                               is_ancestor(str(w), p.split("*")[0].rstrip("/"))]
                        if hit:
                            out.append({"from": m, "to": n, "kind": "push", "paths": sorted(set(hit)),
                                        **({"fires_for": s["fires_for"]} if s.get("fires_for") else {})})
    return out


def bot_started(spec, n) -> bool:
    """GITHUB_TOKEN で dispatch されることがあるか（その回の完了では workflow_run が起きない）。"""
    return any(d.get("to") == n and d.get("token") == "GITHUB_TOKEN" and not is_planned(d)
               for nd in spec["nodes"].values() for d in nd.get("dispatches") or [])


def graph_rules(spec, today) -> list:
    out = []
    nodes = spec["nodes"]
    names = {(nd.get("repo"), nd.get("name")) for nd in nodes.values() if is_workflow(nd)}
    es = edges(spec)
    disp = {(e["from"], e["to"]) for e in es if e["kind"] == "dispatch" and not e.get("state")}
    wr_up = {}
    for e in es:
        if e["kind"] == "workflow_run":
            wr_up.setdefault(e["to"], []).append(e)
    for n, nd in nodes.items():
        if not is_workflow(nd):
            continue
        starts = nd.get("starts") or []
        # E3
        for s in starts:
            for name in s.get("workflow_run") or []:
                if (nd.get("repo"), name) not in names:
                    out.append(Finding("E3", n, f"workflow_run の {name!r} という name のワークフローが無い"))
            # W4
            if "workflow_run" in s and not s.get("branches"):
                out.append(Finding("W4", n, f"workflow_run {s['workflow_run']} に branches: [main] が無い"))
        # E4：bot が起こす上流の回では workflow_run は起きない
        for e in wr_up.get(n, []):
            up = e["from"]
            if up.startswith("?") or not bot_started(spec, up):
                continue
            if e.get("fires_for") == "owner_only" and (up, n) in disp:
                continue
            why = "fires_for: owner_only が無い" if e.get("fires_for") != "owner_only" else f"{up} から {n} への dispatch が無い"
            out.append(Finding("E4", n, f"workflow_run ← {up}：{up} は bot（GITHUB_TOKEN）の dispatch でも動くので、その回の後に"
                                        f"起きない（{why}）"))
        for e in es:
            if e["kind"] != "push" or e["to"] != n:
                continue
            up = e["from"]
            if e.get("fires_for") == "human_only" and not nd.get("writes"):
                continue  # 試験など：bot の push の後に動かなくてよい
            if e.get("fires_for") != "human_only":
                out.append(Finding("E4", n, f"push（main）← {up} の書く {e['paths']}：bot の push では起きない（fires_for: "
                                            f"human_only が無い）"))
            elif (up, n) not in disp and not any(x["from"] == up and not bot_started(spec, up) for x in wr_up.get(n, [])):
                out.append(Finding("E4", n, f"push（main）← {up}：{up} の公開の後に {n} を起こす別の道（dispatch か workflow_run）が無い"))
        # E6
        if nd.get("repo") == "notam-auto-update" and (nd.get("timeout_min") or 0) > 15 and not nd.get("timeout_exception"):
            out.append(Finding("E6", n, f"timeout {nd.get('timeout_min')} 分（15 分まで。例外は timeout_exception: に理由）"))
        # E7
        kinds = {k for s in starts for k in norm_start(s)}
        if not probe_only(nd) and ({"schedule", "workflow_run"} & kinds or main_writer(nd)) and not nd.get("monitor"):
            out.append(Finding("E7", n, "定期・workflow_run・main への書き込みがあるのに monitor: が無い"))
        # W1：全試験を前に置く収集（11-27 の形）
        if collector(nd) and {"unittest discover", "npm test"} & set(nd.get("gate") or []):
            out.append(Finding("W1", n, f"全試験（{sorted({'unittest discover', 'npm test'} & set(nd['gate']))}）を前に置く収集。"
                                        "試験 1 本の失敗でこの収集が止まる"))
        # W2：schedule だけの日次以上（時計の鎖の補い無し）
        if not probe_only(nd) and "schedule" in kinds and not kinds & {"workflow_run"} and \
                not any(d.get("to") == n for md in nodes.values() for d in md.get("dispatches") or []):
            if any(len(cron_times(s["schedule"])) >= 1 for s in starts if "schedule" in s):
                out.append(Finding("W2", n, "schedule だけで起動する（GitHub は定期実行を落とす。時計の鎖の補いが無い）"))
    # E5：workflow_run の深さ（3 段まで）
    depth = {}

    def own_start(n):
        nd = nodes[n]
        return any(k in norm_start(s) for s in nd.get("starts") or [] for k in ("schedule", "dispatch", "push",
                                                                               "pull_request")) or \
            any(d.get("to") == n for md in nodes.values() for d in md.get("dispatches") or [])
    for n in nodes:
        if own_start(n):
            depth[n] = 0
    changed = True
    while changed:
        changed = False
        for to, ups in wr_up.items():
            for e in ups:
                if e["from"] in depth and depth.get(to, 99) > depth[e["from"]] + 1:
                    depth[to] = depth[e["from"]] + 1; changed = True
    longest = {}

    def deep(n, seen):
        best = 0
        for e in wr_up.get(n, []):
            if e["from"] in seen or e["from"].startswith("?"):
                continue
            best = max(best, deep(e["from"], seen | {e["from"]}) + 1)
        return best
    for n in wr_up:
        longest[n] = deep(n, {n})
        if depth.get(n, 99) > 3:
            out.append(Finding("E5", n, f"workflow_run の {depth.get(n)} 段目でしか起動されない（GitHub は 4 段目を起こさない）"))
        elif longest[n] > 3:
            out.append(Finding("E5w", n, f"workflow_run の道に {longest[n]} 段目のものがある（その道では起きない。他の道あり）"))
    # E8：時刻の約束
    for t in spec.get("timing") or []:
        xs, ys = node_times(spec, t["after"]), node_times(spec, t["node"], main_only=False)
        if not xs or not ys:
            out.append(Finding("E8", t["node"], f"timing（{t['after']} の後）の時刻を cron から読めない"))
            continue
        bad = []
        for y in ys:
            gap = min((y - x) % 1440 for x in xs)
            if gap < int(t["min_gap_min"]):
                bad.append(f"{y // 60:02d}:{y % 60:02d}（{gap} 分後）")
        if bad:
            out.append(Finding("E8", t["node"], f"{t['after']} の後 {t['min_gap_min']} 分を空ける約束を破る：{', '.join(bad[:4])}"))
    # W3：concurrency group の共有
    groups = {}
    for n, nd in nodes.items():
        if is_workflow(nd) and nd.get("concurrency") and not is_planned(nd):
            groups.setdefault(f"{nd['repo']}:{nd['concurrency']}", []).append(n)
    declared = {k: sorted(v) for k, v in (spec.get("shared_concurrency") or {}).items()}
    for g, ns in groups.items():
        if len(ns) > 1 and declared.get(g) != sorted(ns):
            out.append(Finding("W3", sorted(ns)[0], f"concurrency group {g} を {sorted(ns)} が共有している（shared_concurrency に"
                                                    "書く）"))
    for g, ns in declared.items():
        if sorted(groups.get(g, [])) != ns:
            out.append(Finding("W3", ns[0] if ns else "-", f"shared_concurrency の {g} が実際の共有 {groups.get(g, [])} と違う"))
    return out


# ------------------------------------------------------------------ check

def public_start(s) -> dict:
    """公開の正本に書ける起動の形（push・pull_request の paths などを除く）。"""
    s = norm_start(s)
    for kind in ("push", "pull_request"):
        if kind in s:
            s[kind] = {k: v for k, v in s[kind].items() if k == "branches"}
    return s


def is_private_repo(spec, repo) -> bool:
    return ((spec.get("repos") or {}).get(repo) or {}).get("visibility") == "private"


def merge_local(spec, local) -> tuple:
    """非公開側の対応表（ops/triggers-local.yml）を公開の正本に重ねる。食い違いは E1・S。"""
    out = []
    merged = json.loads(json.dumps(spec, default=str))
    repo = local.get("repo")
    for k in local:
        if k not in LOCAL_TOP:
            out.append(Finding("S", "-", f"対応表の知らない鍵 {k}"))
    if not is_private_repo(spec, repo):
        out.append(Finding("S", "-", f"対応表の repo {repo} は正本の非公開リポジトリでない"))
        return merged, out
    rc = merged["repos"][repo]
    for k in ("url_scan", "scan_exclude"):
        if k in local:
            rc[k] = local[k]
    nodes = merged["nodes"]
    for alias, ld in (local.get("nodes") or {}).items():
        nd = nodes.get(alias)
        if not nd or nd.get("repo") != repo:
            out.append(Finding("S", alias, "対応表の別名が正本に無い")); continue
        for k in ld:
            if k not in LOCAL_NODE_KEYS:
                out.append(Finding("S", alias, f"対応表の知らない鍵 {k}"))
        if "starts" in ld:
            a = sorted(ckey(public_start(x)) for x in ld["starts"])
            b = sorted(ckey(public_start(x)) for x in nd.get("starts") or [])
            if a != b:
                out.append(Finding("E1", alias, f"公開の正本と対応表で起動の形が違う：正本 {b}・対応表 {a}", repo))
        if "timeout_min" in ld and nd.get("timeout_min") != ld["timeout_min"]:
            out.append(Finding("E1", alias, "公開の正本と対応表で timeout_min が違う", repo))
        if "dispatches" in ld:
            a = sorted({(d.get("to"), d.get("token")) for d in ld["dispatches"]})
            b = sorted({(d.get("to"), d.get("token")) for d in nd.get("dispatches") or []})
            if a != b:
                out.append(Finding("E1", alias, f"公開の正本と対応表で dispatches（宛先・鍵）が違う：正本 {b}・対応表 {a}", repo))
        for k, v in ld.items():
            if k != "note":
                nd[k] = v
    for n, nd in nodes.items():
        if nd.get("repo") == repo and is_workflow(nd) and n not in (local.get("nodes") or {}):
            out.append(Finding("S", n, "非公開のワークフローの別名が対応表に無い"))
    sc = merged.setdefault("shared_concurrency", {})
    sc.update(local.get("shared_concurrency") or {})
    return merged, out


def check(spec, roots: dict, today: date, locals_=None):
    """違反の一覧（Finding）と、照合しなかった非公開リポジトリを返す。roots = {リポジトリ名: 根のパス}。
    非公開リポジトリは対応表（<根>/ops/triggers-local.yml か locals_[名前]）がある時だけ照合する。"""
    found = validate(spec)
    if any(f.rule == "S" for f in found):
        return found, []
    skipped, merged = [], spec
    for repo, root in list(roots.items()):
        if not is_private_repo(spec, repo):
            continue
        lp = (locals_ or {}).get(repo) or os.path.join(root, LOCAL_NAME)
        if not os.path.isfile(lp):
            skipped.append(repo); roots = {k: v for k, v in roots.items() if k != repo}; continue
        with open(lp, encoding="utf-8") as f:
            merged, extra = merge_local(merged, yaml.safe_load(f) or {})
        found += extra
    for repo, root in roots.items():
        ex = extract_repo(repo, root, (merged.get("repos") or {}).get(repo) or {})
        found += compare_repo(merged, repo, ex, today)
    found += graph_rules(merged, today)
    spec = merged
    extra = []
    scope_nodes = {n for n, nd in spec["nodes"].items() if nd.get("repo") in roots}
    extraction_rules = {"E1", "E2", "W5"}
    for k in spec.get("known") or []:
        hits = [f for f in found if f.rule == k["rule"] and f.node == k["node"] and
                (not k.get("match") or k["match"] in f.msg) and f.known is None]
        until = parse_day(k["until"])
        if until and (today - until).days > KNOWN_GRACE_DAYS:
            extra.append(Finding(k["rule"], k["node"], f"known の期限 {k['until']} を {KNOWN_GRACE_DAYS} 日より前に過ぎた"
                                                       f"（{k['reason']}）。直すか、正本の until を延ばす"))
            continue
        if until and until < today:
            extra.append(Finding("KW", k["node"], f"known（{k['rule']}）の期限 {k['until']} を過ぎた。"
                                                  f"{KNOWN_GRACE_DAYS - (today - until).days + 1} 日後に誤りになる"
                                                  f"（{k['reason']}）。直すか、正本の until を延ばす"))
        for f in hits:
            f.known = k
        in_scope = k["rule"] not in extraction_rules or k["node"] in scope_nodes
        if not hits and in_scope:
            extra.append(Finding("S", k["node"], f"known（{k['rule']}{' ' + k['match'] if k.get('match') else ''}）に書いたが"
                                                 "違反していない。直したなら known から消す"))
    return found + extra, skipped


def report(found, out=sys.stdout, annotate=False, skipped=()) -> int:
    for repo in skipped:
        print(f"{repo} は非公開で、対応表（{LOCAL_NAME}）が無いので照合しない", file=out)
    errors = [f for f in found if f.known is None and f.rule in ERROR_RULES]
    warns = [f for f in found if f.known is None and f.rule in WARN_RULES]
    knowns = [f for f in found if f.known is not None]
    for f in errors:
        print(f"::error title=triggers {f.rule}::{f}" if annotate else f"誤り {f}", file=out)
    for f in warns:
        print(f"::warning title=triggers {f.rule}::{f}" if annotate else f"警告 {f}", file=out)
    print(f"起動関係の図：誤り {len(errors)}・警告 {len(warns)}・既知 {len(knowns)}", file=out)
    return 1 if errors else 0


# ------------------------------------------------------------------ render・health-table

def health_table(spec) -> list:
    out = []
    for n, nd in spec["nodes"].items():
        h = (nd.get("monitor") or {}).get("health")
        if h and not is_planned(nd):
            row = {"file": nd["file"], **{k: h[k] for k in ("label", "event", "sources", "heartbeat_h") if k in h}}
            out.append(row)
    return out


def to_json(spec) -> dict:
    nodes = {}
    for n, nd in spec["nodes"].items():
        x = json.loads(json.dumps(nd, default=str, ensure_ascii=False))
        x["started_by"] = sorted({d_from for d_from, d in
                                  ((m, d) for m, md in spec["nodes"].items() for d in md.get("dispatches") or [])
                                  if d.get("to") == n})
        nodes[n] = x
    return json.loads(json.dumps({
        "version": spec.get("version"), "generated_from": "ops/triggers.yml（python -m tools.triggers render）",
        "repos": spec.get("repos"), "nodes": nodes, "edges": edges(spec), "screens": spec.get("screens") or {},
        "timing": spec.get("timing") or [], "shared_concurrency": spec.get("shared_concurrency") or {},
        "expect": spec.get("expect") or [], "known": spec.get("known") or [],
        "health_table": health_table(spec)}, default=str, ensure_ascii=False))


def mid(n: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", n)


def fmt_start(s) -> str:
    s0 = norm_start(s)
    k = next(iter(set(s0) - {"branches", "types"}))
    v = s0[k]
    if k == "schedule":
        txt = f"schedule `{v}`"
    elif k == "dispatch":
        txt = "dispatch"
    elif k == "workflow_run":
        txt = "workflow_run［" + "・".join(v) + "］" + (f"（{','.join(s0['branches'])}）" if s0.get("branches") else "（branches なし）")
    else:
        bits = []
        for kk in ("branches", "paths", "paths-ignore"):
            if v.get(kk):
                bits.append(f"{kk} " + "・".join(f"`{x}`" for x in v[kk]))
        txt = k + ("（" + "、".join(bits) + "）" if bits else "")
    extra = [x for x in (s.get("role"), s.get("fires_for")) if x]
    if is_planned(s):
        extra.append(f"planned〜{s.get('until')}")
    return txt + (f" [{', '.join(extra)}]" if extra else "")


def cell(items) -> str:
    return "<br>".join(str(x).replace("|", "\\|") for x in items) if items else "—"


def to_markdown(spec) -> str:
    nodes = spec["nodes"]
    es = edges(spec)
    lines = ["# 起動関係の図（生成物）", "",
             "`ops/triggers.yml`（正本）から `python -m tools.triggers render` が作る。手で直さない。正本を直して作り直す。",
             "時刻はすべて UTC。bot = GITHUB_TOKEN（その起動・push の完了では workflow_run・push の起動が起きない）。", "",
             "## 図（起動の辺。probe と手動だけのものは除く）", "", "```mermaid", "flowchart LR"]
    # 試験など（書かないノード）への human_only の push は図に描かない（表にはある）
    es = [e for e in es if not (e["kind"] == "push" and e.get("fires_for") == "human_only"
                                and not (nodes.get(e["to"]) or {}).get("writes"))]
    shown = set()
    for e in es:
        if e["kind"] in ("dispatch", "workflow_run", "push", "call"):
            shown.update([e["from"], e["to"]])
    by_repo = {}
    for n, nd in nodes.items():
        if n in shown:
            by_repo.setdefault(nd.get("repo") or "external", []).append(n)
    for repo, ns in by_repo.items():
        lines.append(f"  subgraph {mid(repo)}[\"{repo}\"]")
        for n in ns:
            nd = nodes[n]
            label = n + ("（予定）" if is_planned(nd) else "")
            lines.append(f"    {mid(n)}[\"{label}\"]")
        lines.append("  end")
    for e in es:
        if e["from"].startswith("?"):
            continue
        a, b = mid(e["from"]), mid(e["to"])
        if e["kind"] == "dispatch":
            lbl = "dispatch" + (" bot" if e.get("token") == "GITHUB_TOKEN" else f" {e.get('token')}") + \
                  (" 予定" if e.get("state") else "")
            lines.append(f"  {a} -->|{lbl}| {b}")
        elif e["kind"] == "workflow_run":
            lbl = "wr" + (" owner_only" if e.get("fires_for") else "")
            lines.append(f"  {a} -.->|{lbl}| {b}")
        elif e["kind"] == "push":
            lines.append(f"  {a} -.->|push {e.get('fires_for') or ''}| {b}")
        elif e["kind"] == "call":
            lines.append(f"  {a} ==>|呼ぶ| {b}")
    lines += ["```", ""]
    started_by = {}
    for n, nd in nodes.items():
        for d in nd.get("dispatches") or []:
            started_by.setdefault(d["to"], []).append(f"{n}（{d.get('token')}{'・予定' if is_planned(d) else ''}）")
    wr_down = {}
    for e in es:
        if e["kind"] in ("workflow_run", "push"):
            wr_down.setdefault(e["from"], []).append(f"{e['to']}（{'wr' if e['kind'] == 'workflow_run' else 'push'}）")
    for repo in list(spec.get("repos") or {}) + [None]:
        ns = [n for n, nd in nodes.items() if nd.get("repo") == repo]
        if not ns:
            continue
        lines += [f"## {repo or '外の起動（リポジトリに設定が無いもの）'}", "",
                  "| ノード | ファイル・name | 起動 | 起こされる | 起こすもの | 待ち合わせ・timeout | 読む | 書く | 監視 | 試験の門 |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for n in ns:
            nd = nodes[n]
            fn = [f"`{nd['file']}`"] if nd.get("file") else [nd.get("kind", "")]
            if nd.get("name"):
                fn.append(nd["name"])
            if is_planned(nd):
                fn.append(f"**予定**（〜{nd.get('until')}）")
            st = [fmt_start(s) for s in nd.get("starts") or []]
            if nd.get("slot_cron"):
                st.append(f"cron `{nd['slot_cron']}`")
            if nd.get("at_jst"):
                st.append(f"{nd['at_jst']} JST")
            down = [f"{d['to']}（dispatch・{d.get('token')}{'・予定' if is_planned(d) else ''}）" for d in nd.get("dispatches") or []]
            down += wr_down.get(n, []) + [f"{c}（呼ぶ）" for c in nd.get("calls") or []]
            wait = [x for x in (nd.get("concurrency"), f"{nd['timeout_min']} 分" if nd.get("timeout_min") else None,
                                nd.get("waits_for")) if x]
            mon = nd.get("monitor") or {}
            mtxt = []
            if mon.get("health"):
                h = mon["health"]
                ev = h.get("event")
                mtxt.append(f"health.py（{'・'.join(ev) if isinstance(ev, list) else ev}）")
            for k in ("data", "by", "none"):
                if mon.get(k):
                    mtxt.append({"data": "データ：", "by": "", "none": "なし："}[k] + str(mon[k]))
            lines.append("| " + " | ".join([
                n, cell(fn), cell(st), cell(started_by.get(n)), cell(down), cell(wait),
                cell(nd.get("reads")), cell(nd.get("writes")), cell(mtxt), cell(nd.get("gate"))]) + " |")
        lines.append("")
    lines += ["## 画面のタブと読むファイル", "", "| タブ | 読むもの |", "| --- | --- |"]
    for k, v in (spec.get("screens") or {}).items():
        lines.append(f"| {k} | {cell(v)} |")
    lines += ["", "## 時刻の約束（timing、cron から確かめる）", "", "| 前 | 後 | 空ける分 |", "| --- | --- | --- |"]
    for t in spec.get("timing") or []:
        lines.append(f"| {t['after']} | {t['node']} | {t['min_gap_min']} |")
    lines += ["", "## concurrency group の共有", "", "| group | ノード |", "| --- | --- |"]
    for k, v in (spec.get("shared_concurrency") or {}).items():
        lines.append(f"| {k} | {cell(v)} |")
    lines += ["", "## 実行の記録での確かめ（expect、T6 で health.py が見る）", "", "| 前 | 出来事 | 後 | 何分以内 |",
              "| --- | --- | --- | --- |"]
    for x in spec.get("expect") or []:
        lines.append(f"| {x.get('after')} | {x.get('on', '')} | {x.get('node')} | {x.get('within_min')} |")
    lines += ["", "## 今ある違反（known）", "", "| 規則 | ノード | 理由 | 期限 |", "| --- | --- | --- | --- |"]
    for k in spec.get("known") or []:
        lines.append(f"| {k['rule']}（{RULE_TEXT.get(k['rule'], '')}） | {k['node']}{' ' + k['match'] if k.get('match') else ''} | "
                     f"{str(k['reason']).replace('|', '/')} | {k['until']} |")
    lines.append("")
    return "\n".join(lines)


def health_json(spec) -> str:
    return json.dumps(health_table(spec), ensure_ascii=False, indent=1) + "\n"


def render(spec, write=True):
    """生成物（図と表・機械が読む形・health.py の監視表）。"""
    md = to_markdown(spec)
    js = json.dumps(to_json(spec), ensure_ascii=False, indent=1, sort_keys=False) + "\n"
    if write:
        os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
        for path, text in ((OUT_MD, md), (OUT_JSON, js), (OUT_HEALTH, health_json(spec))):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
    return md, js


# ------------------------------------------------------------------ CLI

def parse_repos(items, spec):
    roots = {}
    for it in items or [f"{THIS_REPO}={ROOT}"]:
        name, _, root = it.partition("=")
        if name not in (spec.get("repos") or {}):
            raise SystemExit(f"知らないリポジトリ {name}（{', '.join(spec.get('repos') or {})}）")
        roots[name] = os.path.abspath(root or ".")
    return roots


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.triggers", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--spec", default=SPEC)
    c.add_argument("--repo", action="append", help="NAME=ROOT（繰り返せる）")
    c.add_argument("--today", help="YYYY-MM-DD（試験用）")
    c.add_argument("--local", action="append", help="NAME=PATH：非公開リポジトリの対応表（既定は <根>/ops/triggers-local.yml）")
    r = sub.add_parser("render")
    r.add_argument("--spec", default=SPEC)
    r.add_argument("--check", action="store_true")
    h = sub.add_parser("health-table")
    h.add_argument("--spec", default=SPEC)
    h.add_argument("--out")
    x = sub.add_parser("extract")
    x.add_argument("--spec", default=SPEC)
    x.add_argument("--repo", action="append", required=True)
    a = ap.parse_args(argv)
    spec = load_spec(a.spec)
    if a.cmd == "check":
        today = parse_day(a.today) if a.today else datetime.now(timezone.utc).date()
        locals_ = dict(x.split("=", 1) for x in a.local or [])
        found, skipped = check(spec, parse_repos(a.repo, spec), today, locals_)
        return report(found, annotate=bool(os.environ.get("GITHUB_ACTIONS")), skipped=skipped)
    if a.cmd == "render":
        md, js = render(spec, write=not a.check)
        if a.check:
            stale = [p for p, want in ((OUT_MD, md), (OUT_JSON, js), (OUT_HEALTH, health_json(spec)))
                     if read_text(p) != want]
            for p in stale:
                print(f"{os.path.relpath(p, ROOT)} が正本と合わない。python -m tools.triggers render で作り直す")
            return 1 if stale else 0
        return 0
    if a.cmd == "health-table":
        txt = health_json(spec)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(txt)
        else:
            sys.stdout.write(txt)
        return 0
    if a.cmd == "extract":
        for name, root in parse_repos(a.repo, spec).items():
            ex = extract_repo(name, root, (spec.get("repos") or {}).get(name) or {})
            for w in ex["workflows"].values():
                w.pop("steps", None)
            ex.pop("files", None)
            print(json.dumps({name: ex}, ensure_ascii=False, indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
