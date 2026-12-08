"""Extract frag_rescore.py (MetFrag-Lite) from the Ozertuu cell via AST."""
import ast
from pathlib import Path

CELL = Path(__file__).resolve().parent / "ozertuu_cells" / "cell_12.py"
OUT = Path(__file__).resolve().parent / "frag_rescore.py"

tree = ast.parse(CELL.read_text(encoding="utf-8"))
for node in tree.body:
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "_physical":
                code = ast.literal_eval(node.value)
                OUT.write_text(code, encoding="utf-8")
                print("extracted frag_rescore.py:", len(code), "chars")
                break
