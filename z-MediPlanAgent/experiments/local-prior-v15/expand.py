from pathlib import Path
p=Path(__file__).resolve().parent
src=(p/'refine.py').read_text(encoding='utf-8-sig')
src=src.replace("ns=dict(__name__","src=src.replace(\"if k in ('S','B'):\",\"if k == 'S':\").replace('num_search_workers=8','num_search_workers=4')\nns=dict(__name__")
ns=dict(__name__='__main__',__file__=str(p/'refine.py'));exec(compile(src,'<variable-area-envelope>','exec'),ns)
