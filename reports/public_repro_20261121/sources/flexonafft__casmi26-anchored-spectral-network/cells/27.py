# ===== run summary: every audit and report the layers wrote (prints only) =====
import json as _json
from pathlib import Path as _Path
for _p in sorted(_Path('/kaggle/working').glob('*.json')):
    if any(k in _p.name for k in ('audit', 'report', 'status', 'decisions')):
        try:
            print(_p.name, '->', _json.dumps(_json.loads(_p.read_text()))[:400])
        except Exception as _e:
            print(_p.name, '-> unreadable:', repr(_e)[:120])