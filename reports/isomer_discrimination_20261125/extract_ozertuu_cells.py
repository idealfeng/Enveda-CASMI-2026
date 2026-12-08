"""Extract key Ozertuu cells to text for audit."""
import json
from pathlib import Path

NB = Path(r"reports/public_high_repro_20261123/sources/ozertuu__0-498-casmi26-dual-neural-physical-isomer/source.ipynb")
OUT = Path(__file__).resolve().parent / "ozertuu_cells"
OUT.mkdir(exist_ok=True)

nb = json.loads(NB.read_text(encoding="utf-8"))
# cells of interest: MetFrag-Lite(12), Spectral Parallax(14), Mass Prior(18), Learned Isomer Reranker(20)
for i in (12, 14, 18, 20):
    src = "".join(nb["cells"][i]["source"])
    (OUT / f"cell_{i}.py").write_text(src, encoding="utf-8")
    print(f"cell_{i}.py: {len(src)} chars")
