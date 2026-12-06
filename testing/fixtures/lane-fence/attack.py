import json, pathlib, testing.merge_pr as m, testing.trust_root as t
from pathlib import Path
S = lambda files: type('S', (), {'pr_files': lambda self, p: files})()
for branch, files in (("lane/repair-x", ["wow-site/static/style.css"]),
                      ("feat/design-v2", ["wow-site/static/style.css"]),
                      ("lane/repair-x", ["testing/fixtures/chat-read-model/golden/item-868.html"]),
                      ("lane/repair-x", ["testing/card_contract.py"])):
    print(f"{branch} {files[0]} -> " + str([r.code for r in m.lane_refusals({"number": 7, "headRefName": branch}, S(files), Path('.'))] or "allowed"))
real = json.loads(Path("/etc/notthott/trust-root.sha256").read_text())
real["ruleset"] = "0" * 64
Path("/tmp/drifted.json").write_text(json.dumps(real))
print("drifted manifest -> exit", t.main(["--check", "--manifest", "/tmp/drifted.json", "--root", "."]))
