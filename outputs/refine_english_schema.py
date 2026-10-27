"""Keep Italian prose readable while translating schema identifiers."""
import ast
import io
from pathlib import Path
import re
import subprocess
import sys
import tokenize

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eda_benchmark.data_management.schema_translation import TABLE_NAMES, COLUMN_NAMES, VIEW_NAMES, STATUS_VALUES

tree = ast.parse((ROOT / "outputs/refactor_english_schema.py").read_text(encoding="utf-8"))
extras = {}
for node in tree.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in {"objects", "aliases"}:
        extras.update(ast.literal_eval(node.value))
mapping = TABLE_NAMES | COLUMN_NAMES | VIEW_NAMES | STATUS_VALUES | extras
generic = {"generazione", "nome", "note", "descrizione", "stato", "linguaggio", "algoritmo", "precisione", "richiamo", "conteggi", "errori"}
pattern = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)) + r")\b")
translate = lambda text, prose=False: pattern.sub(lambda m: m.group() if prose and m.group() in generic else mapping[m.group()], text)
for name in subprocess.check_output(["git", "diff", "--name-only"], cwd=ROOT, text=True).splitlines():
    path = ROOT / name
    if path.suffix != ".py":
        continue
    original = subprocess.check_output(["git", "show", "HEAD:" + name], cwd=ROOT).decode("utf-8-sig")
    replacements = {}
    for token in tokenize.generate_tokens(io.StringIO(original).readline):
        if token.type not in {tokenize.COMMENT, tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1)}:
            continue
        is_sql = re.search(r"\b(SELECT|FROM|WHERE|INSERT|UPDATE|DELETE|CREATE|JOIN|SET|PRAGMA)\b", token.string)
        is_prose = token.type == tokenize.COMMENT or bool(re.search(r"\b(di|del|della|degli|gli|Il|il|le|con|per|senza|dei|delle|La|una|un)\b", token.string))
        if not is_sql and is_prose:
            replacements[translate(token.string)] = translate(token.string, prose=True)
    current = path.read_text(encoding="utf-8")
    lines = current.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    edits = []
    for token in tokenize.generate_tokens(io.StringIO(current).readline):
        if token.type in {tokenize.COMMENT, tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1)} and token.string in replacements:
            replacement = replacements[token.string]
            if replacement != token.string:
                edits.append((offsets[token.start[0]-1]+token.start[1], offsets[token.end[0]-1]+token.end[1], replacement))
    for start, end, replacement in reversed(edits):
        current = current[:start] + replacement + current[end:]
    if edits:
        path.write_text(current, encoding="utf-8", newline="\n")
        print(name, len(edits), "prose corrections")
