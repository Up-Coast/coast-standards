"""Find explicit deferrals and common named stubs without running project code.

The change check and local documentation use the same observations. Each observation
covers the declaration and its documentation so deleting only a body is visible.
"""

from __future__ import annotations

import ast
from bisect import bisect_left
import re

import check_doc_comments as comments

TAG = re.compile(r"(?m)^[ \t*/]*@(deferred|no-op)\b([^\n]*)")
RESULT = re.compile(r"return\s+(?:[\w$]*\.)*(?:notImplementedYet|NotImplementedYet|NOT_IMPLEMENTED_YET)\s*;?")
EMPTY = re.compile(r"(?:return\s*;?|pass|\.\.\.|;)?")
STUB = re.compile(r"(?:(?:return|throw)\s+)?(?:TODO|NotImplementedError)\s*\(.*\)\s*;?", re.S)
MESSAGE = re.compile(r"""(?:fatalError|preconditionFailure|(?:new\s+)?Error)\s*\(\s*["'](?:not (?:yet )?implemented|todo|unimplemented)[.!]?["']\s*\)""", re.I)


def entry(name, start, line, end, doc, body, stub=False):
    """Report a declared absence, an empty implementation or an inconsistent marker."""
    tags = TAG.findall(doc)
    result = RESULT.fullmatch(body)
    empty = EMPTY.fullmatch(body)
    if not (tags or empty or result or stub or STUB.fullmatch(body)):
        return None
    # A pure deletion can remove only the documentation directly above the return.
    if result and not tags:
        start = max(0, start - 1)
    record = dict(name=name, start=start, line=line, end=end)
    if len(tags) == 1:
        kind, value = tags[0]
        value = value.removesuffix("*/").strip()
        if kind == "no-op" and value and empty:
            return None
        missing, _, fallback = value.partition("|")
        if kind == "deferred" and result and missing.strip() and fallback.strip():
            return dict(record, status="deferred", missing=missing.strip(), fallback=fallback.strip())
    issue = ("missing or stale deferral documentation or result" if tags or result
             else "empty or unfinished implementation")
    return dict(record, status="review", issue=issue)


def python_entries(source):
    """Read executable Python bodies, excluding interface-only declarations."""
    tree = ast.parse(source)
    abstract = {"overload", "abstractmethod", "abstractclassmethod", "abstractstaticmethod", "abstractproperty"}
    protocols = {fn for cls in ast.walk(tree) if isinstance(cls, ast.ClassDef)
                 if any(ast.unparse(base).split(".")[-1] == "Protocol" for base in cls.bases) for fn in cls.body}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if fn in protocols or any(ast.unparse(d).split(".")[-1] in abstract for d in fn.decorator_list):
            continue
        doc = ast.get_docstring(fn)
        body = fn.body[int(doc is not None):]
        only = body[0] if len(body) == 1 else None
        text = ast.unparse(only) if only else ("..." if not body else "compound")
        exc = only.exc if isinstance(only, ast.Raise) else None
        if isinstance(exc, ast.Call):
            exc = exc.func
        stub = isinstance(exc, ast.Name) and exc.id == "NotImplementedError"
        yield entry(fn.name, fn.lineno, fn.lineno, fn.end_lineno, doc or "", text, stub)


# Match named declarations only. Ignore anonymous callbacks, interface signatures,
# constructors, control flow and arbitrary uses of braces in strings or documentation.
DOC = re.compile(r"(?m)^[ \t]*///[^\n]*|/\*\*.*?\*/", re.S)
NAME = r"[A-Za-z_$][\w$]*"
PARAMS = r"\((?:[^(){};]|\([^(){};]*\))*\)"
GENERIC = r"(?:\s*<[^;{}()]*>)?"
MODIFIERS = r"(?:(?:export|default|public|private|protected|internal|fileprivate|open|override|static|final|async|suspend|mutating|nonisolated|class|abstract|readonly|inline|actual|synchronized|native)\s+)*"
ANNOTATIONS = r"(?:@[\w.]+(?:\([^()]*\))?\s+)*"
PREFIX = r"(?:^|(?<=[{};]))[ \t]*" + ANNOTATIONS + MODIFIERS
PATTERNS = {
    "swift": rf"func\s+({NAME}){GENERIC}\s*{PARAMS}[^{{}};=]*?",
    "kotlin": rf"fun\s+{GENERIC}(?:{NAME}\.)*({NAME})\s*{PARAMS}(?:\s*:[^;={{}}\n]+)?",
    "java": rf"[\w.$<>\[\],?]+\s+({NAME})\s*{PARAMS}(?:\s*throws\s+[\w., ]+)?",
    "typescript": (rf"(?:(?:function\s+)?({NAME}){GENERIC}\s*{PARAMS}(?:\s*:[^;={{}}\n]+)?|"
                   rf"(?:const|let|var)\s+({NAME})\s*=\s*(?:async\s+)?{GENERIC}\s*(?:{PARAMS}|{NAME})"
                   rf"(?:\s*:[^;={{}}\n]+)?\s*=>)"),
}
HEADS = {lang: re.compile(PREFIX + pattern + r"\s*(\{|=\s*TODO\s*\()", re.M)
         for lang, pattern in PATTERNS.items()}


def brace_entries(source, language):
    """Reuse the documentation lexers for strings and comments. Pair nested braces once."""
    clean = (comments.sanitize_js(source) if language == "typescript"
             else comments.sanitize(source, char_literals=language != "swift"))
    breaks = [i for i, char in enumerate(clean) if char == "\n"]

    def line(at):
        return bisect_left(breaks, at) + 1

    docs = {}
    for match in DOC.finditer(clean):
        start, end = line(match.start()), line(match.end())
        if match.group().lstrip().startswith("///") and start - 1 in docs:
            start, prefix = docs.pop(start - 1)
        else:
            prefix = ""
        docs[end] = (start, prefix + match.group() + "\n")
    code = DOC.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), clean)
    if language == "typescript":
        # The JS lexer deliberately retains the two line-comment slashes.
        code = code.replace("//", "  ")
    stack, closes = [], {}
    for match in re.finditer(r"[{}]", code):
        if match.group() == "{":
            stack.append(match.start())
        elif stack:
            closes[stack.pop()] = match.start()
    lines = source.splitlines()
    for head in HEADS[language].finditer(code):
        name = next(group for group in head.groups() if group)
        if name in {"if", "catch", "while", "switch", "for", "constructor", "with", "when", "synchronized"}:
            continue
        at = line(head.start())
        start, doc = docs.pop(at - 1, (at, ""))
        if head.groups()[-1] != "{":
            yield entry(name, start, at, line(head.end()), doc, "TODO()")
            continue
        end = closes.get(head.end() - 1)
        if end is None:
            continue
        last = line(end)
        body = code[head.end():end].strip()
        stub = False
        if re.fullmatch(r'(?:throw\s+(?:new\s+)?Error|fatalError|preconditionFailure)\s*\(\s*["\']{2}\s*\)\s*;?', body):
            stub = bool(MESSAGE.search("\n".join(lines[at - 1:last])))
        yield entry(name, start, at, last, doc, body, stub)
    for end, (start, doc) in docs.items():
        if TAG.search(doc):
            yield dict(name="unattached marker", start=start, line=start, end=end + 1, status="review",
                       issue="put the marker directly above a supported named function")


def inspect(path, source, *, strict=False):
    """Return source-derived records for the gate and the current project reference."""
    language = comments.language_of(path)
    if not language:
        return []
    records = python_entries(source) if language == "python" else brace_entries(source, language)
    try:
        return [record for record in records if record]
    except SyntaxError:
        if strict:
            raise
        # Compilation reports invalid syntax when the change scanner runs.
        return []
