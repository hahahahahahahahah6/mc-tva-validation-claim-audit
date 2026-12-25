"""Static audit of Monacan TVA documentation claims.

Reads Markdown prose and Python source with ``ast``; inspected code is
never executed. A finding means the prose and the source evidence disagree.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

__version__ = "0.1.0"

POSITIVE_ID = "documented-mc-tva-validation-claim-false"
NEGATIVE_ID = "documented-no-mc-tva-validation-claim-false"

_SUBJECT = r"(?i:(?<!\w)(?:monacan[-\s]+tva|monaco[-\s]+tva|monacan[-\s]+vat|monaco[-\s]+vat|mc\.tva)(?!\w))"
_VERB = r"(?i:validat\w*|verif\w*|check\w*)"
_POSITIVE = re.compile(r"(?:%s)[^\n]{0,40}?(?:%s)|(?:%s)[^\n]{0,40}?(?:%s)" % (_VERB, _SUBJECT, _SUBJECT, _VERB))
_NEGATION = re.compile(r"\b(?:no|not|never|without|does\s+not|do\s+not|isn'?t|aren'?t|cannot|can'?t)\b", re.IGNORECASE)
_GENERIC = {"%s_%s" % (verb, subject)
            for verb in ("validate", "is_valid", "check", "verify")
            for subject in ("mc_tva", "monacan_tva", "monaco_tva", "monacan_vat", "monaco_vat")}
_MODULE_FUNCS = {"validate", "is_valid"}


def prose(markdown: str) -> str:
    """Markdown with fenced code blocks removed."""
    return re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*(?:\n|$)|^ {0,3}(`{3,}|~{3,})[^\n]*\n.*\Z", " ", markdown)


def claims(text: str) -> tuple[bool, bool]:
    """Return (positive_claim, negative_claim) found in prose text."""
    positive = negative = False
    for sentence in re.split(r"(?<=[!?;])\s+|(?<!Nr\.)(?<=[.])\s+|\n", text):
        if not _POSITIVE.search(sentence):
            continue
        if _NEGATION.search(sentence):
            negative = True
        else:
            positive = True
    return positive, negative


def evidence(source: str) -> bool:
    """True if Python source calls Monacan TVA validation (statically)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    module_aliases: set[str] = set()
    func_aliases: set[str] = set()
    reassigned: set[str] = set()
    foreign: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ("stdnum.mc.tva",):
                    module_aliases.add(alias.asname or alias.name)
                elif alias.name.startswith("stdnum.") and alias.asname:
                    foreign.add(alias.asname)
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.startswith("stdnum.") and node.module not in ("stdnum.mc", "stdnum.mc.tva"):
                foreign.update(alias.asname or alias.name for alias in node.names)
            if node.module == "stdnum.mc":
                for alias in node.names:
                    if alias.name in ("tva",):
                        module_aliases.add(alias.asname or alias.name)
                    else:
                        foreign.add(alias.asname or alias.name)
            elif node.module in ("stdnum.mc.tva",):
                for alias in node.names:
                    if alias.name in _MODULE_FUNCS:
                        func_aliases.add(alias.asname or alias.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for child in ast.walk(target):
                    if isinstance(child, ast.Name):
                        reassigned.add(child.id)
    module_aliases = {name for name in module_aliases
                      if name.split(".")[0] not in reassigned and name.split(".")[0] not in foreign}
    func_aliases -= reassigned | foreign

    def dotted(node: ast.AST) -> str:
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
            return ".".join(reversed(parts))
        return ""

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            if func.id in func_aliases or (func.id in _GENERIC and func.id not in reassigned and func.id not in foreign):
                return True
        elif isinstance(func, ast.Attribute):
            path = dotted(func)
            head, _, tail = path.rpartition(".")
            if tail in _MODULE_FUNCS and head in module_aliases:
                return True
            if func.attr in _GENERIC and not path.startswith("stdnum.") and path.split(".")[0] not in foreign and path.split(".")[0] not in reassigned:
                return True
    return False


def _is_test_path(path: Path, root: Path) -> bool:
    parts = set(path.relative_to(root).parts)
    return bool(parts & {"tests", "test", "examples", "example", "fixtures"})


def audit(root) -> dict:
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(str(root))
    docs = []
    readme = root / "README.md"
    if readme.is_file():
        docs.append(readme)
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        docs.extend(sorted(docs_dir.rglob("*.md")))
    positive = negative = False
    for doc in docs:
        pos, neg = claims(prose(doc.read_text(encoding="utf-8", errors="ignore")))
        positive = positive or pos
        negative = negative or neg
    prod = test_only = False
    for py in sorted(root.rglob("*.py")):
        if any(p in {".venv", "build", "dist", "__pycache__"} for p in py.parts):
            continue
        if evidence(py.read_text(encoding="utf-8", errors="ignore")):
            if _is_test_path(py, root):
                test_only = True
            else:
                prod = True
    findings = []
    if positive and not prod:
        findings.append({
            "id": POSITIVE_ID,
            "severity": "MEDIUM" if test_only else "HIGH",
            "message": "Documentation claims Monacan TVA checking but no production "
                       "source evidence was found.",
        })
    if negative and (prod or test_only):
        findings.append({
            "id": NEGATIVE_ID,
            "severity": "HIGH" if prod else "MEDIUM",
            "message": "Documentation denies Monacan TVA checking but source "
                       "evidence was found.",
        })
    return {"findings": findings, "positive_claim": positive,
            "negative_claim": negative, "production_evidence": prod,
            "test_evidence": test_only}


def main(argv=None) -> int:
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            self.print_usage(sys.stderr)
            raise SystemExit(2)

    parser = Parser(prog="mc-tva-validation-claim-audit")
    parser.add_argument("--version", action="store_true")
    sub = parser.add_subparsers(dest="command", parser_class=Parser)
    run = sub.add_parser("audit")
    run.add_argument("path")
    run.add_argument("--json", action="store_true")
    run.add_argument("--verbose", action="store_true")
    run.add_argument("--ignore", action="append", default=None)
    run.add_argument("--fail-on", action="append", default=None)
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] not in ("audit", "--version", "-h", "--help"):
        argv = ["audit"] + list(argv)
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.command != "audit":
        parser.print_usage(sys.stderr)
        return 2
    ignored = {x for group in (args.ignore or []) for x in group.split(",") if x}
    fail_on = {x for group in (args.fail_on or []) for x in group.split(",") if x}
    try:
        result = audit(args.path)
    except (FileNotFoundError, OSError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    result["findings"] = [f for f in result["findings"]
                           if f["id"] not in ignored]
    if args.json:
        print(json.dumps(result, indent=2 if args.verbose else None))
    elif result["findings"]:
        for finding in result["findings"]:
            print("%s %s: %s" % (finding["severity"], finding["id"],
                                  finding["message"]))
    else:
        print("No findings.")
    if any(f["id"] in fail_on for f in result["findings"]):
        return 1
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
