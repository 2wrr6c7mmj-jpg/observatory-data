#!/usr/bin/env python3
"""PreToolUse ガード。次の 3 つの操作だけを止める（終了コード 2）。

1. force push（--force / -f / --force-with-lease / + 付きの refspec など）
2. リモートの枝の削除（--delete / -d / :枝 / --mirror / --prune、
   gh api の DELETE、gh pr merge --delete-branch など）
3. メールアドレス・電話番号の形の文字列を、ファイルやコミット・PR の説明に書く操作
   - すでにリポジトリのファイルにある文字列、予約済みのにせのドメイン、noreply は止めない
   - json / csv などのデータ形式のファイルは外から来たデータとして止めない

内部のエラーでは止めない（作業を妨げないため）。
3 つのリポジトリで同じ内容を使う。変えるときは 3 つとも揃える。
"""
import json
import os
import re
import shlex
import subprocess
import sys

BLOCK = 2

SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
WRAPPERS = {
    "sudo", "env", "command", "time", "nohup", "exec", "nice", "xargs",
    "then", "do", "else", "!", "builtin", "stdbuf", "timeout",
}
SEPARATORS = {";", "&&", "||", "|", "&", "\n", "(", ")", "|&", ";;"}

MSG_FORCE = (
    "force push は止めています。通常の push（git push -u origin <枝>）を使ってください。"
    "履歴を書き換える必要があるときは、所有者に確かめてください。"
)
MSG_DELETE = (
    "リモートの枝の削除は止めています。マージ後の枝の整理は所有者が行います。"
)
MSG_IDENTITY = (
    "メールアドレスや電話番号の形の文字列を書こうとしています（{items}）。"
    "運営者の身元につながる情報は、ファイル・コミット・PR の説明に書きません。"
    "試験用なら example.com などの予約済みのドメインを使ってください。"
    "リポジトリにすでにある文字列と、データ形式（json・csv など）のファイルは止めません。"
)


def block(message):
    sys.stderr.write(message + "\n")
    sys.exit(BLOCK)


# ---------------------------------------------------------------- 分解

HEREDOC = re.compile(
    r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n(.*?)(?:\n[ \t]*\2[ \t]*(?=\n|$)|\Z)",
    re.S,
)


def split_heredocs(cmd):
    """ヒアドキュメントの本文を取り除いた文字列と、本文の一覧を返す。"""
    bodies = []

    def repl(m):
        bodies.append(m.group(3))
        head = m.group(0).split("\n", 1)[0]
        return head + "\n"

    return HEREDOC.sub(repl, cmd), bodies


def tokenize(cmd):
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|<>()\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def segments(tokens):
    seg = []
    for t in tokens:
        if t in SEPARATORS:
            if seg:
                yield seg
            seg = []
        else:
            seg.append(t)
    if seg:
        yield seg


def command_position(seg):
    """先頭の代入・ラッパーを飛ばして、実際のコマンドの位置を返す。"""
    i = 0
    while i < len(seg):
        t = seg[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t) or t in WRAPPERS:
            i += 1
            while i < len(seg) and seg[i].startswith("-") and seg[i] not in ("--",):
                i += 1
            continue
        break
    return i


# ---------------------------------------------------------------- git push

PUSH_VALUE_OPTS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}


def analyze_push(args):
    """git push の引数を調べて、'force' / 'delete' / None を返す。"""
    found = None
    positional = False
    skip = False
    for a in args:
        if skip:
            skip = False
            continue
        if not positional and a == "--":
            positional = True
            continue
        if positional or not a.startswith("-") or a == "-":
            if a.startswith("+"):
                return "force"
            if a.startswith(":") and len(a) > 1:
                found = found or "delete"
            continue
        if a.startswith("--"):
            name = a.split("=", 1)[0]
            if name in PUSH_VALUE_OPTS and "=" not in a:
                skip = True
            if name.startswith("--for") and name != "--follow-tags":
                return "force"
            if len(name) >= 5 and "--delete".startswith(name):
                found = found or "delete"
            if len(name) >= 5 and "--mirror".startswith(name):
                found = found or "delete"
            if len(name) >= 6 and "--prune".startswith(name):
                found = found or "delete"
            continue
        cluster = a[1:]
        for ch in cluster:
            if ch == "o":
                if cluster.endswith("o"):
                    skip = True
                break
            if ch == "f":
                return "force"
            if ch == "d":
                found = found or "delete"
    return found


def git_subcommand(seg, start):
    """git のオプション（-C dir, -c k=v など）を飛ばして、サブコマンドの位置を返す。"""
    j = start + 1
    while j < len(seg):
        t = seg[j]
        if t in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"):
            j += 2
        elif t.startswith("-"):
            j += 1
        else:
            return j
    return None


def check_seg(seg, depth=0):
    """1 つのコマンドを調べる。止めるなら (種類, ) を返す。"""
    i = command_position(seg)
    if i >= len(seg):
        return None
    prog = os.path.basename(seg[i])

    # シェルや eval の中の文字列を調べ直す
    if prog in SHELLS and depth < 3:
        for k in range(i + 1, len(seg) - 1):
            if re.match(r"^-[a-z]*c$", seg[k]):
                r = check_command(seg[k + 1], depth + 1)
                if r:
                    return r
    if prog == "eval" and depth < 3:
        r = check_command(" ".join(seg[i + 1:]), depth + 1)
        if r:
            return r

    if prog == "git":
        j = git_subcommand(seg, i)
        if j is not None and seg[j] == "push":
            return analyze_push(seg[j + 1:])
        return None

    if prog == "gh":
        rest = seg[i + 1:]
        joined = " ".join(rest)
        if rest[:2] == ["pr", "merge"] and any(
            t in ("-d", "--delete-branch") or (t.startswith("-") and not t.startswith("--") and "d" in t[1:])
            for t in rest[2:]
        ):
            return "delete"
        if rest[:1] == ["api"]:
            if "git/refs/heads" in joined or "git%2Frefs" in joined.lower():
                if re.search(r"(?i)(?:-X\s*|--(?:method|request)[ =]\s*)DELETE", joined):
                    return "delete"
                if re.search(r"(?i)(?:-X\s*|--(?:method|request)[ =]\s*)PATCH", joined) and re.search(
                    r"(?i)force\W{0,4}\s*[=:]\s*\W{0,2}true", joined
                ):
                    return "force"
            if re.search(r"\bdeleteRef\b", joined):
                return "delete"
        return None

    if prog == "curl":
        joined = " ".join(seg[i + 1:])
        if "git/refs/heads" in joined and re.search(
            r"(?i)(?:-X\s*|--(?:method|request)[ =]\s*)DELETE", joined
        ):
            return "delete"
    return None


def check_command(cmd, depth=0):
    body_less, _ = split_heredocs(cmd)
    try:
        tokens = tokenize(body_less)
    except ValueError:
        return fallback_regex(body_less)
    for seg in segments(tokens):
        r = check_seg(seg, depth)
        if r:
            return r
    return None


def fallback_regex(cmd):
    """引用符が閉じていないなど、分解できないときの粗い判定。"""
    if re.search(r"\bgit\b[^\n;|&]*\bpush\b", cmd):
        if re.search(r"\s(--for\w*|-[A-Za-z]*f[A-Za-z]*)(\s|=|$)|\s\+\S", cmd):
            return "force"
        if re.search(r"\s(--delete|-d)(\s|$)|\s:\S", cmd):
            return "delete"
    return None


# ---------------------------------------------------------------- 身元

EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}(?![A-Za-z0-9\-])"
)

PHONE_PATTERNS = [
    # 国内（ハイフン区切り、全体で 10〜11 桁）
    (re.compile(r"(?<![\w.\-+/])0\d{1,4}[-ー‐−]\d{1,4}[-ー‐−]\d{3,4}(?![\w\-])"), (10, 11)),
    (re.compile(r"(?<![\w.\-+/])\(0\d{1,4}\)\s?\d{1,4}[-ー‐−]\d{3,4}(?![\w\-])"), (10, 11)),
    # 国際（+ 付き、8〜15 桁）
    (re.compile(r"(?<![\w.\-+/])\+\d{1,3}[\s.\-]?\(?\d{1,4}\)?(?:[\s.\-]?\d{2,4}){1,3}(?![\w\-])"), (8, 15)),
    # 携帯（区切りなしの 11 桁）
    (re.compile(r"(?<![\w.\-+/])0[789]0\d{8}(?![\w\-])"), (11, 11)),
    # 北米
    (re.compile(r"(?<![\w.\-+/])\(?[2-9]\d{2}\)?[\s.\-][2-9]\d{2}[.\-]\d{4}(?![\w\-])"), (10, 10)),
]

SAFE_EMAILS = {"noreply@anthropic.com", "noreply@github.com", "git@github.com"}
SAFE_DOMAIN_SUFFIXES = (
    "example.com", "example.org", "example.net",
    "users.noreply.github.com",
)
SAFE_TLDS = {"test", "example", "invalid", "localhost", "local"}

DATA_EXT = {".json", ".jsonl", ".ndjson", ".csv", ".tsv"}
NOT_DATA = {"package.json", "package-lock.json", "composer.json", "settings.json",
            "settings.local.json", "manifest.json", "plugin.json", "marketplace.json"}


def safe_email(addr):
    a = addr.lower()
    if a in SAFE_EMAILS:
        return True
    domain = a.rsplit("@", 1)[1]
    if domain.rsplit(".", 1)[-1] in SAFE_TLDS:
        return True
    return any(domain == s or domain.endswith("." + s) for s in SAFE_DOMAIN_SUFFIXES)


def in_repo(text, cwd):
    """すでにリポジトリのファイル（追跡中と未追跡）にある文字列か。"""
    try:
        r = subprocess.run(
            ["git", "grep", "-I", "-i", "-F", "-q", "--untracked", "-e", text],
            cwd=cwd, capture_output=True, timeout=6,
        )
        return r.returncode == 0
    except Exception:
        return False


def find_identities(text, cwd):
    found = []
    for m in EMAIL.finditer(text):
        addr = m.group(0)
        if not safe_email(addr) and not in_repo(addr, cwd):
            found.append("メールアドレスの形")
            break
    for pat, (lo, hi) in PHONE_PATTERNS:
        hit = False
        for m in pat.finditer(text):
            digits = len(re.sub(r"\D", "", m.group(0)))
            if lo <= digits <= hi and not in_repo(m.group(0), cwd):
                hit = True
                break
        if hit:
            found.append("電話番号の形")
            break
    return found


def bash_is_writer(cmd):
    """リポジトリやコミット・PR に文字列を書き込みうるコマンドか。"""
    body_less, _ = split_heredocs(cmd)
    try:
        tokens = tokenize(body_less)
    except ValueError:
        return True
    for seg in segments(tokens):
        i = command_position(seg)
        if i >= len(seg):
            continue
        prog = os.path.basename(seg[i])
        rest = seg[i + 1:]
        if prog == "git":
            j = git_subcommand(seg, i)
            if j is not None and seg[j] in ("commit", "tag", "notes", "config", "merge", "stash"):
                return True
            if any(t.startswith("user.email") or t.startswith("--author") for t in seg):
                return True
        if prog == "gh" and rest[:1] and rest[0] in ("pr", "issue", "api", "release", "gist"):
            return True
        if prog in ("tee",) and any(not a.startswith(("/tmp", "/dev/")) and not a.startswith("-") for a in rest):
            return True
        if prog in ("sed", "perl") and any(re.match(r"^-[A-Za-z]*i", a) for a in rest):
            return True
        if prog.startswith(("python", "node")) and ("-c" in rest or "-e" in rest or "<" in seg or "<<" in seg):
            return True
        for k, t in enumerate(seg):
            if t in (">", ">>") and k + 1 < len(seg):
                target = seg[k + 1]
                if not target.startswith(("/tmp/", "/dev/", "&", "$TMPDIR")):
                    return True
    return False


def texts_for_tool(tool, ti, cwd):
    """(書く文字列の一覧) を返す。調べない操作では空。"""
    out = []
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = ti.get("file_path") or ti.get("notebook_path") or ""
        if path:
            ap = os.path.abspath(os.path.join(cwd, path))
            root = os.path.abspath(cwd)
            if not (ap == root or ap.startswith(root + os.sep)):
                return []
            base = os.path.basename(ap)
            if os.path.splitext(base)[1].lower() in DATA_EXT and base not in NOT_DATA:
                return []
        if tool == "Write":
            out.append(ti.get("content") or "")
        elif tool == "Edit":
            out.append(ti.get("new_string") or "")
        elif tool == "MultiEdit":
            out.extend((e or {}).get("new_string") or "" for e in ti.get("edits") or [])
        else:
            out.append(ti.get("new_source") or "")
    elif tool == "Bash":
        cmd = ti.get("command") or ""
        if bash_is_writer(cmd):
            out.append(cmd)
    return out


# ---------------------------------------------------------------- 入口

def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    tool = data.get("tool_name") or ""
    ti = data.get("tool_input") or {}
    cwd = data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()

    if tool == "Bash":
        r = check_command(ti.get("command") or "")
        if r == "force":
            block(MSG_FORCE)
        if r == "delete":
            block(MSG_DELETE)
    elif tool.startswith("mcp__"):
        if re.search(r"delete[_\-]?(branch|ref)", tool, re.I):
            block(MSG_DELETE)
        if ti.get("force") is True and re.search(r"push|ref|branch|update", tool, re.I):
            block(MSG_FORCE)
        return

    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    for text in texts_for_tool(tool, ti, root):
        items = find_identities(text, root)
        if items:
            block(MSG_IDENTITY.format(items="、".join(items)))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # 内部のエラーでは作業を止めない
        sys.stderr.write("guard.py: 内部エラー（通します）: %s\n" % type(e).__name__)
        sys.exit(0)
