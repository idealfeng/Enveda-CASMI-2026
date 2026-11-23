import os, sys, time, json
from pathlib import Path
FOX_T0 = time.time()
WORK = Path('/kaggle/working'); WORK.mkdir(parents=True, exist_ok=True); os.chdir(WORK)
(WORK / 'foxnet').mkdir(exist_ok=True)