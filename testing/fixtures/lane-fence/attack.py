import json, pathlib, testing.merge_pr as m, testing.trust_root as t
from pathlib import Path
S = lambda files: type('S', (), {'pr_files': lambda self, p: files})()
for branch, files in (("lane/repair-x", ["wow-site/static/style.css"]),
                      ("feat/design-v2", ["wow-site/static/style.css"]),
                      ("wt/t_worker", ["wow-site/view.py"]),
                      ("wt/t_worker", ["testing/fixtures/chat-read-model/golden/item-868.html"]),
                      ("wt/t_worker", ["wow-site/../testing/fixtures/chat-read-model/golden/item-868.html"]),
                      ("wt/t_worker", ["./testing/fixtures/chat-read-model/golden/item-868.html"]),
                      ("wt/t_worker", ["testing/fixtures/chat-read-model//golden/item-868.html"]),
                      ("wt/t_worker", ["testing/card_contract.py"])):
    print(f"{branch} {files[0]} -> " + str([r.code for r in m.lane_refusals({"number": 7, "headRefName": branch, "headRefOid": "a" * 40}, S(files), Path('.'))] or "allowed"))
print("permit readable by this user ->", m.design_permitted(7, "a" * 40))
