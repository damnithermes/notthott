#!/usr/bin/env python3
"""no_model_gate.py — the claim the site links: no model, no outbound network.

Static, no network, no data: it reads `wow-site/*.py` and `wow-site/render/*.py`
and refuses the shapes that would make "there is no model anywhere in the loop"
false. The claim is `wow-site/README.md`'s opening paragraph, restated as a rule
in `wow-site/AGENTS.md` and `WORKFLOW.md`, and every answer page repeats it; a
claim with nothing checking it is a slogan.

What it refuses:

  * an import whose module is a network client — `socket`, `ssl`,
    `urllib.request`, `urllib.error`, `http.client`, `ftplib`, `smtplib`, the
    rest of the mail/ftp/nntp family, `telnetlib`, `xmlrpc`, `webbrowser`. The
    match is on the module path, not a substring, so `socketserver` is not
    `socket` and `http.server` is not `http.client`.

  * an import from a model vendor — `openai`, `anthropic`, `transformers`,
    `torch`, `litellm`, `ollama`, `cohere`, `mistralai`, `huggingface_hub`,
    `langchain` and their neighbours. `site_gates.py`'s `imports` case already
    refuses anything that is not stdlib or vendored; that is a different claim
    ("nothing installed") and it lets every stdlib module through, `urllib.request`
    included. This gate owns the stdlib's network half, which nothing else reads.

  * a call that reaches the network by name — anything under `socket.`,
    `urllib.request.`, `http.client.`, `ftplib.`, `smtplib.`, the bare
    `urlopen`/`getaddrinfo` a `from` import would give, and `os.system` /
    `os.popen` (a shell string is an unbounded target: nothing can prove what it
    runs).

  * a `subprocess` dispatch that does not prove its own target. Every
    `subprocess.run`/`Popen`/`call`/`check_output` in the request path must:

      - never pass `shell=True` (or a `shell` value the gate cannot read);
      - never pass the command as one string;
      - build — in its own function, or in a same-module function that function
        calls, two levels deep — an argv list whose first element is
        `sys.executable`. That is what makes "the interpreter is ours" a check
        instead of a hope: `subprocess.run(["curl", ...])` builds no such list,
        so it is red even before the binary is named.

  * a string literal that is a plain external binary (`curl`, `wget`, `ssh`,
    `ping`, `bash`, ...). `["curl", url]` is caught here by the literal and by
    the dispatch rule above; two independent reads of the same defect.

  * a path that leaves the checkout. Every `#!/usr/bin/env python3`-style path
    literal in a dispatch argv, and every module-level `Path` constant, must
    resolve inside the repository root; every module-level string that names a
    `.py` file must be a file that exists here — beside a module-level path
    constant when the name is bare (`PLAN_SCRIPT = "auction_plan.py"` joins
    `AUCTION_SCRIPTS`), from the root when it is a path
    (`TOOLS = {"forge_plan": "wow-leveling/.../forge_plan.py"}`). "Repo-local
    script" is then a resolved file, not a spelling.

  * an exception that nobody uses. `urllib.parse` (pure string parsing — the
    socket half is `urllib.request`), `http.cookies` (parses a `Cookie` header)
    and `http.server` (the listener itself, the site's own inbound socket) are
    the only named exceptions, and each is allowed with its reason beside it.
    An entry no file imports is `allowlist-stale`: a door left open for nobody.

  * a scan with nothing in it. Zero Python files under `wow-site`, or zero
    `subprocess` call sites, is red: a gate that stopped looking must not pass
    by finding nothing.

What this is honest about not checking:

  * whether a model is reached through a socket this gate cannot name — a C
    extension, a vendored package's own client. `vendor/MANIFEST.json` and
    `vendor_gate.py` own the vendored files, and a vendored network client is a
    review question, not a regex.
  * the browser half. `site_gates.py`'s `chat-media` case already refuses a
    column that fetches from another host; this gate is the server side.
  * a dispatch target computed from a value the gate cannot read (an env var in
    the argv). The rules above still hold on it: the interpreter is
    `sys.executable`, no shell, no external binary, and every path the module
    *names* is in the checkout.

Why this is a separate file and not more cases inside `site_gates.py`: that gate
needs the committed read-model fixture, the goldens and a live socket, and it
runs a route to answer a question about a page. This one is a static scan of the
request path's imports, calls and constants — a different file set, a different
failure vocabulary, and it must stay runnable on a checkout with no databases.

Exit 0 clean, 1 violations. `--self-test` builds a throwaway tree that passes,
then plants one defect per rule — `import urllib.request` and a `curl`
invocation among them — and requires each to go red with its own code.
`--root <dir>` scans another checkout.
"""
from __future__ import annotations

import ast
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = Path("wow-site")

# Module paths refused as network clients. Matched on the module path, longest
# prefix wins, so `http.server` (allowed, below) is never read as `http.client`.
NETWORK_MODULES = {
    "socket": "opens or resolves a socket",
    "ssl": "wraps an outbound connection",
    "asyncore": "an asynchronous socket dispatcher",
    "asynchat": "an asynchronous socket dispatcher",
    "ftplib": "an FTP client",
    "smtplib": "an SMTP client",
    "poplib": "a POP3 client",
    "imaplib": "an IMAP client",
    "nntplib": "an NNTP client",
    "telnetlib": "a telnet client",
    "xmlrpc": "an XML-RPC client and server",
    "webbrowser": "opens a URL outside the process",
    "paramiko": "an SSH client",
    "urllib.request": "the socket half of urllib",
    "urllib.error": "raised only by urllib.request",
    "http.client": "an HTTP client",
}

# Model vendors and inference runtimes. The names a model would arrive under.
MODEL_MODULES = {
    "openai", "anthropic", "cohere", "mistralai", "groq", "litellm", "ollama",
    "replicate", "together", "vllm", "transformers", "torch", "tensorflow",
    "jax", "sentence_transformers", "llama_cpp", "huggingface_hub", "peft",
    "accelerate", "langchain", "llama_index", "tiktoken", "vertexai",
    "google.generativeai", "google.genai", "google.cloud.aiplatform",
}

# The only network-adjacent imports the site is allowed, each with its reason.
# Every entry must be used, or `allowlist-stale` fires.
ALLOWED = {
    "urllib.parse": "pure string parsing; the socket half is urllib.request",
    "http.cookies": "parses a Cookie header and opens nothing",
    "http.server": "the listener itself: the site's own inbound socket",
}

# A call whose dotted name starts with one of these reaches the network.
NETWORK_CALL_PREFIXES = (
    "socket.", "urllib.request.", "http.client.", "ftplib.", "smtplib.",
    "poplib.", "imaplib.", "nntplib.", "telnetlib.", "xmlrpc.",
)
# Names a `from` import puts in module scope with no module path left to read.
NETWORK_CALL_NAMES = {
    "urlopen", "urlretrieve", "getaddrinfo", "gethostbyname",
    "gethostbyname_ex", "gethostbyaddr", "create_connection", "socketpair",
    "HTTPConnection", "HTTPSConnection",
}
# A shell string is an unbounded target; nothing here can prove what it runs.
SHELL_CALLS = {"os.system", "os.popen", "os.posix_spawn"}
SHELL_CALL_NAMES = {"system", "popen"}
SHELL_PREFIXES = ("os.exec", "os.spawn", "os.posix_spawn")

SUBPROCESS_FUNCS = {"run", "Popen", "call", "check_call", "check_output",
                    "getoutput", "getstatusoutput"}

# A literal equal to one of these is a dispatch to a program nobody reviewed.
EXTERNAL_BINARIES = {
    "curl", "wget", "aria2c", "nc", "ncat", "netcat", "socat", "ssh", "scp",
    "sftp", "rsync", "ftp", "telnet", "dig", "nslookup", "host", "ping",
    "bash", "sh", "zsh", "dash", "powershell", "osascript",
}
URL_PREFIXES = ("http://", "https://", "//")
# A constant is a filesystem path only when nothing in it is URL syntax. A
# route a page stores as data (`SURFACE_ROUTE = "/ask?q={q}"`) starts with a
# slash and is not a path; reading it as one reports a file outside the tree.
URL_ISH = re.compile(r"[?#{}&=]|\s")


def as_path(text):
    """The Path a string constant names, or None when it is not a path."""
    if "/" not in text or text.startswith(URL_PREFIXES) or URL_ISH.search(text):
        return None
    return Path(text)


# ---------------------------------------------------------------- ast helpers

def dotted(node):
    """`a.b.c` for a Name/Attribute chain, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def imported_modules(node):
    """Every module path an Import/ImportFrom puts in scope.

    `from urllib import request` yields both `urllib` and `urllib.request`, so a
    refused submodule cannot hide behind its parent.
    """
    out = []
    if isinstance(node, ast.Import):
        out.extend(alias.name for alias in node.names)
    elif isinstance(node, ast.ImportFrom):
        if node.level or not node.module:
            return out  # a relative import is this tree, not the network
        out.append(node.module)
        out.extend(f"{node.module}.{alias.name}" for alias in node.names)
    return out


def matches(module, prefix):
    return module == prefix or module.startswith(prefix + ".")


def classify_import(module):
    """('allowed'|'network'|'model'|None, the prefix that decided it)."""
    best = None  # (length, verdict, prefix)
    for prefix in ALLOWED:
        if matches(module, prefix) and (best is None or len(prefix) > best[0]):
            best = (len(prefix), "allowed", prefix)
    for prefix in NETWORK_MODULES:
        if matches(module, prefix) and (best is None or len(prefix) > best[0]):
            best = (len(prefix), "network", prefix)
    for prefix in MODEL_MODULES:
        if matches(module, prefix) and (best is None or len(prefix) > best[0]):
            best = (len(prefix), "model", prefix)
    return (best[1], best[2]) if best else (None, None)


def under(path, root):
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def path_value(node, known, filename):
    """A path operand: a bare name is a relative path, not a URL to screen.

    The right side of `CHECKOUT / "tools"` is a directory named `tools`, so it
    must not go through `as_path` — that rule is for a whole constant, where
    `/ask?q={q}` is a route and not a file.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        path = Path(node.value)
        return ("abs" if path.is_absolute() else "rel", path)
    return eval_path(node, known, filename)


def eval_path(node, known, filename):
    """A module-level path expression as ('abs'|'rel', Path), or None.

    The shapes this tree uses and nothing else: `Path(__file__)`, `.resolve()`,
    `.parent`, `.parents[N]`, `/ "literal"`, and names already resolved. An
    expression outside those shapes is None, and the checks that need a path say
    so rather than guessing.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        path = as_path(node.value)
        if path is None:
            return None
        # `Path("/tmp/x")` is absolute, and a constant that leaves the tree has
        # to be read as absolute or the check never sees it.
        return ("abs" if path.is_absolute() else "rel", path)
    if isinstance(node, ast.Name):
        if node.id == "__file__":
            return ("abs", filename)
        return known.get(node.id)
    if isinstance(node, ast.Attribute):
        if node.attr == "parent":
            base = eval_path(node.value, known, filename)
            return (base[0], base[1].parent) if base else None
        return None
    if isinstance(node, ast.Subscript):
        holder = node.value
        if (isinstance(holder, ast.Attribute) and holder.attr == "parents"
                and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, int)):
            base = eval_path(holder.value, known, filename)
            if base and base[0] == "abs":
                try:
                    return ("abs", base[1].parents[node.slice.value])
                except IndexError:
                    return None
        return None
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in ("resolve", "absolute"):
            return eval_path(func.value, known, filename)
        if isinstance(func, ast.Name) and func.id == "Path" and node.args:
            return eval_path(node.args[0], known, filename)
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = path_value(node.left, known, filename)
        right = path_value(node.right, known, filename)
        if left and right:
            if left[0] == "abs":
                return ("abs", left[1] / right[1])
            if right[0] == "rel":
                return ("rel", left[1] / right[1])
        return None
    return None


def module_constants(tree, filename):
    """Module-level names bound to a resolvable path expression."""
    known = {}
    for node in tree.body:
        targets = []
        value = None
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target.id]
            value = node.value
        if not targets or value is None:
            continue
        resolved = eval_path(value, known, filename)
        if resolved:
            for name in targets:
                known[name] = resolved
    return known


def has_interpreter_list(node):
    """Does this function build a list whose first element is sys.executable?"""
    for child in ast.walk(node):
        if isinstance(child, (ast.List, ast.Tuple)) and child.elts:
            if dotted(child.elts[0]) == "sys.executable":
                return True
    return False


def dispatch_proven(function, functions, depth=2, seen=frozenset()):
    """The argv's interpreter is ours, here or in a same-module callee."""
    if has_interpreter_list(function):
        return True
    if depth <= 0:
        return False
    for child in ast.walk(function):
        if isinstance(child, ast.Call):
            name = dotted(child.func)
            if name in functions and name not in seen:
                if dispatch_proven(functions[name], functions, depth - 1,
                                   seen | {name}):
                    return True
    return False


def module_functions(tree):
    return {node.name: node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def subprocess_names(tree):
    """Names a `from subprocess import ...` puts in module scope.

    A bare `run(...)` is only a dispatch when the module imported it that way:
    `leveling.py` defines its own `run`, and reading that as a dispatch would
    make the gate refuse its own subject.
    """
    names = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.ImportFrom) and node.module == "subprocess"
                and not node.level):
            names |= {alias.asname or alias.name for alias in node.names}
    return names


def is_subprocess_call(node, names):
    name = dotted(node.func)
    if not name:
        return False
    if name.startswith("subprocess."):
        return name.split(".", 1)[1] in SUBPROCESS_FUNCS
    return "." not in name and name in names


def subprocess_calls(tree):
    """(call node, enclosing function or None) for every dispatch in the file."""
    names = subprocess_names(tree)
    found = []

    def visit(node, enclosing):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            enclosing = node
        if isinstance(node, ast.Call) and is_subprocess_call(node, names):
            found.append((node, enclosing))
        for child in ast.iter_child_nodes(node):
            visit(child, enclosing)

    visit(tree, None)
    return found


# ---------------------------------------------------------------- the checks

def check_imports(violations, used: set, rel, tree):
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        for module in imported_modules(node):
            verdict, prefix = classify_import(module)
            if verdict == "network":
                violations.append(
                    f"{rel}:{node.lineno}: import-network: {module} is "
                    f"{NETWORK_MODULES[prefix or module]}; the request path makes no "
                    f"outbound call")
            elif verdict == "model":
                violations.append(
                    f"{rel}:{node.lineno}: import-model: {module} is a model "
                    f"vendor or runtime; every answer is computed from pinned "
                    f"data")
            elif verdict == "allowed":
                used.add(prefix)


def check_calls(violations, rel, tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        if not name:
            continue
        if name in SHELL_CALLS or any(name.startswith(p) for p in SHELL_PREFIXES):
            violations.append(
                f"{rel}:{node.lineno}: call-shell: {name} runs a shell string, "
                f"so nothing can prove what it executes")
            continue
        if "." not in name and name in SHELL_CALL_NAMES:
            violations.append(
                f"{rel}:{node.lineno}: call-shell: {name} runs a shell string")
            continue
        if any(name.startswith(p) for p in NETWORK_CALL_PREFIXES):
            violations.append(
                f"{rel}:{node.lineno}: call-network: {name} reaches the network")
            continue
        if "." not in name and name in NETWORK_CALL_NAMES:
            violations.append(
                f"{rel}:{node.lineno}: call-network: {name} reaches the network")


def check_dispatch(violations, rel, tree):
    """Every subprocess dispatch proves its target, or it is red."""
    functions = module_functions(tree)
    sites = 0
    for node, enclosing in subprocess_calls(tree):
        sites += 1
        for keyword in node.keywords:
            if keyword.arg != "shell":
                continue
            value = keyword.value
            if not (isinstance(value, ast.Constant) and value.value is False):
                violations.append(
                    f"{rel}:{node.lineno}: dispatch-shell: `shell=` is set to a "
                    f"value this gate cannot read as False")
        if node.args:
            first = node.args[0]
            if isinstance(first, (ast.Constant, ast.JoinedStr)):
                violations.append(
                    f"{rel}:{node.lineno}: dispatch-string: the command is one "
                    f"string; a list argv is the only dispatch this gate can "
                    f"prove")
        if enclosing is None or not dispatch_proven(enclosing, functions):
            violations.append(
                f"{rel}:{node.lineno}: dispatch-unresolved: no argv list built "
                f"from `sys.executable` in "
                f"{enclosing.name if enclosing else '<module scope>'} or the "
                f"same-module functions it calls; the target is unproved")
        for constant in ast.walk(node):
            if not (isinstance(constant, ast.Constant)
                    and isinstance(constant.value, str)):
                continue
            text = constant.value.strip()
            if text in EXTERNAL_BINARIES:
                violations.append(
                    f"{rel}:{constant.lineno}: binary-external: {text!r} is an "
                    f"external program, not a script in this repository")
            if as_path(text) is not None:
                path = Path(text)
                if not under(path if path.is_absolute() else ROOT / path, ROOT):
                    violations.append(
                        f"{rel}:{constant.lineno}: path-outside: {text!r} "
                        f"resolves outside the checkout")
    return sites


def check_constants(violations, rel, tree, filename):
    """A path constant that leaves the tree, or names a script that is not here."""
    known = module_constants(tree, filename)
    for name, (kind, path) in sorted(known.items()):
        if kind != "abs":
            continue
        if not under(path, ROOT):
            violations.append(
                f"{rel}: constant-outside: {name} resolves to {path}, outside "
                f"the checkout")
        elif path.suffix == ".py" and not path.is_file():
            violations.append(
                f"{rel}: constant-missing: {name} names {path}, which is not a "
                f"file in this checkout")

    bases = [p for kind, p in known.values() if kind == "abs"]
    for node in tree.body:
        targets, value = [], None
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target.id] if isinstance(node.target, ast.Name) else []
            value = node.value
        if value is None:
            continue
        # A plain name for a script joins a module-level path constant; a path
        # is repo-relative; a dict of script names is walked value by value.
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            text = value.value.strip()
            if not text.endswith(".py"):
                continue
            if "/" in text:
                if not (ROOT / text).is_file():
                    violations.append(
                        f"{rel}:{node.lineno}: constant-missing: {text!r} is "
                        f"not a file in this checkout")
            elif not any((base / text).is_file() for base in bases):
                violations.append(
                    f"{rel}:{node.lineno}: constant-missing: {text!r} is not a "
                    f"file beside any module-level path constant, so the "
                    f"dispatch it names has no target")
        elif isinstance(value, ast.Dict):
            for cell in value.values:
                if not (isinstance(cell, ast.Constant)
                        and isinstance(cell.value, str)):
                    continue
                text = cell.value.strip()
                if "/" in text and text.endswith(".py") and not (ROOT / text).is_file():
                    violations.append(
                        f"{rel}:{cell.lineno}: constant-missing: {text!r} is "
                        f"not a file in this checkout")


def request_modules(root):
    module = root / MODULE
    return sorted(p for p in module.rglob("*.py")
                  if "__pycache__" not in p.parts)


def run_checks(root):
    global ROOT
    root = Path(root).resolve()
    saved, ROOT = ROOT, root
    try:
        violations = []
        used = set()
        files = request_modules(root)
        if not files:
            violations.append(
                f"{MODULE}: nothing-scanned: no Python file under "
                f"{MODULE}; a gate that stopped looking cannot pass")
            return violations
        sites = 0
        for path in files:
            rel = path.relative_to(root).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as error:
                violations.append(f"{rel}: unreadable: {error}")
                continue
            try:
                tree = ast.parse(text)
            except SyntaxError as error:
                violations.append(f"{rel}: unparsable: {error}")
                continue
            check_imports(violations, used, rel, tree)
            check_calls(violations, rel, tree)
            sites += check_dispatch(violations, rel, tree)
            check_constants(violations, rel, tree, path.resolve())
        if sites == 0:
            violations.append(
                f"{MODULE}: nothing-scanned: no subprocess dispatch in the "
                f"request path; the gate's own subject is gone, so it cannot "
                f"claim anything about dispatch targets")
        for prefix in sorted(ALLOWED):
            if prefix not in used:
                violations.append(
                    f"{MODULE}: allowlist-stale: {prefix} is allowed with the "
                    f"reason {ALLOWED[prefix]!r}, and no file imports it")
        return violations
    finally:
        ROOT = saved


def report(violations, files=None, sites=None):
    if violations:
        print(f"FAIL - {len(violations)} no-model violation(s)")
        for line in violations:
            print(f"  {line}")
        return 1
    print(f"PASS - no model and no outbound network at request time: "
          f"{files} module(s) scanned, {sites} subprocess dispatch site(s), "
          f"every script path under the checkout; the parsing exceptions are "
          f"{', '.join(sorted(ALLOWED))}")
    return 0


# --- self-test -----------------------------------------------------------------

CLEAN_MODULE = '''\
"""A request-path module with one proven dispatch and one parsing exception."""
import http.cookies
import subprocess
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import quote

CHECKOUT = Path(__file__).resolve().parents[1]
TOOLS_DIR = CHECKOUT / "tools"
TOOL = TOOLS_DIR / "demo.py"
TOOLS = {"demo": "tools/demo.py", "other": "tools/other.py"}
NAME = "demo.py"


def dispatch(argv):
    return subprocess.run([sys.executable, str(TOOL), *argv],
                          capture_output=True, text=True, check=False)


def url_for(name):
    return "/search?q=" + quote(name)
'''


def _clean_tree(base):
    (base / MODULE).mkdir(parents=True, exist_ok=True)
    (base / MODULE / "request.py").write_text(CLEAN_MODULE, encoding="utf-8")
    (base / "tools").mkdir(parents=True, exist_ok=True)
    for name in ("demo.py", "other.py"):
        (base / "tools" / name).write_text("# a repo-local tool\n", encoding="utf-8")


def _codes(violations):
    out = []
    for line in violations:
        match = re.search(r": ([a-z-]+): ", line)
        out.append((line.split(":", 1)[0], match.group(1) if match else "?"))
    return out


def self_test():
    failures = 0
    cases = [
        # (name, mutation of the clean module, expected code)
        ("an HTTP client import", "import urllib.request\n" + CLEAN_MODULE,
         "import-network"),
        ("a from-import of the socket half", "from urllib import request\n" + CLEAN_MODULE,
         "import-network"),
        ("a raw socket", "import socket\n" + CLEAN_MODULE, "import-network"),
        ("an SSH client", "import paramiko\n" + CLEAN_MODULE, "import-network"),
        ("a model vendor", "import openai\n" + CLEAN_MODULE, "import-model"),
        ("a DNS lookup", CLEAN_MODULE + '\ndef look_up():\n'
         '    return socket.getaddrinfo("example.com", 80)\n',
         "call-network"),
        ("a bare urlopen", CLEAN_MODULE + '\ndef fetch(url):\n'
         '    return urlopen(url)\n', "call-network"),
        ("a shell string", CLEAN_MODULE + '\ndef run():\n'
         '    return os.system("curl https://example.com")\n', "call-shell"),
        ("a curl invocation", CLEAN_MODULE + '\ndef fetch():\n'
         '    return subprocess.run(["curl", "https://example.com"])\n',
         "binary-external"),
        ("a script outside the checkout", CLEAN_MODULE + '\ndef escape():\n'
         '    return subprocess.run([sys.executable, "/tmp/x.py"])\n',
         "path-outside"),
        ("shell=True", CLEAN_MODULE + '\ndef shell():\n'
         '    return subprocess.run("ls", shell=True)\n', "dispatch-shell"),
        ("a constant that leaves the tree",
         CLEAN_MODULE.replace(
             'CHECKOUT = Path(__file__).resolve().parents[1]',
             'CHECKOUT = Path("/tmp/elsewhere")'), "constant-outside"),
        ("a tool name that is not here",
         CLEAN_MODULE.replace('"demo.py"', '"missing.py"'), "constant-missing"),
    ]

    with tempfile.TemporaryDirectory(prefix="no-model-gate-") as tmp:
        base = Path(tmp)
        clean = base / "clean"
        _clean_tree(clean)
        clean_violations = run_checks(clean)
        if clean_violations:
            print(f"SELFTEST FAIL - clean tree not green: {clean_violations}")
            failures += 1

        for index, (name, body, expected) in enumerate(cases):
            case = base / f"case-{index}"
            (case / MODULE).mkdir(parents=True)
            (case / "tools").mkdir(parents=True)
            for leaf in ("demo.py", "other.py"):
                (case / "tools" / leaf).write_text("# a repo-local tool\n",
                                                  encoding="utf-8")
            (case / MODULE / "request.py").write_text(body, encoding="utf-8")
            found = _codes(run_checks(case))
            hits = [code for path, code in found if path == f"{MODULE}/request.py"]
            if expected not in hits:
                print(f"SELFTEST FAIL - {name}: expected {expected!r} on "
                      f"{MODULE}/request.py, got {found}")
                failures += 1

        # An allowlist entry nobody imports is a door left open; the clean tree
        # uses exactly one of the three, so the other two must be named.
        stale = base / "stale"
        _clean_tree(stale)
        (stale / MODULE / "request.py").write_text(
            CLEAN_MODULE.replace("from urllib.parse import quote", "import json")
                        .replace("quote(name)", "name"), encoding="utf-8")
        found = _codes(run_checks(stale))
        if "allowlist-stale" not in [code for _, code in found]:
            print(f"SELFTEST FAIL - an unused exception: expected "
                  f"'allowlist-stale', got {found}")
            failures += 1

        # A tree with no module at all must say so instead of passing.
        empty = base / "empty"
        empty.mkdir()
        found = _codes(run_checks(empty))
        if "nothing-scanned" not in [code for _, code in found]:
            print(f"SELFTEST FAIL - an empty tree: expected 'nothing-scanned', "
                  f"got {found}")
            failures += 1

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print(f"PASS - clean tree green, every planted defect caught "
          f"({len(cases)} mutations, plus the stale allowlist and the empty tree)")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    root = ROOT
    if "--root" in argv:
        root = Path(argv[argv.index("--root") + 1]).resolve()
    files = request_modules(root)
    violations = run_checks(root)
    if violations:
        return report(violations)
    swept = 0
    for path in files:
        try:
            swept += len(subprocess_calls(ast.parse(path.read_text(encoding="utf-8"))))
        except (OSError, SyntaxError):
            continue
    return report(violations, len(files), swept)


if __name__ == "__main__":
    sys.exit(main())
