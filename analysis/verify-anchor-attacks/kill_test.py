import subprocess, time, signal, sys, hashlib, glob, os
from pathlib import Path
import tempfile
CLONE = os.environ.get("DWIGHT_REPO", str(Path(__file__).resolve().parents[2]))
def tree_state():
    st = subprocess.run(["git", "-C", CLONE, "status", "--porcelain"], capture_output=True, text=True).stdout
    return st
def fixture_hash():
    out = subprocess.run(["git","-C",CLONE,"ls-files","-s","testing/fixtures"],capture_output=True,text=True).stdout
    return hashlib.sha256(out.encode()).hexdigest()[:12]
before_status = tree_state(); before_fx = fixture_hash()
print("clean before:", before_status == "", "fixture digest", before_fx)
for delay in [0.05, 0.3, 0.7, 1.2, 1.8]:
    tmp_before = set(glob.glob(""+tempfile.gettempdir()+"/anchor-selftest-*"))
    p = subprocess.Popen([sys.executable, f"{CLONE}/testing/numbers_gate.py", "--anchor-self-test"],
                         cwd=CLONE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(delay)
    alive = p.poll() is None
    p.send_signal(signal.SIGKILL); p.wait()
    st = tree_state()
    left = set(glob.glob(""+tempfile.gettempdir()+"/anchor-selftest-*")) - tmp_before
    print(f"kill@{delay}s alive={alive} repo_clean={st == before_status} fixture_same={fixture_hash()==before_fx} temp_left={len(left)}")
    if st != before_status: print(st)
# SIGTERM / SIGINT mid-run
for sig in [signal.SIGINT, signal.SIGTERM]:
    p = subprocess.Popen([sys.executable, f"{CLONE}/testing/numbers_gate.py", "--anchor-self-test"], cwd=CLONE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.8); p.send_signal(sig); p.wait()
    print(f"signal {sig.name} rc={p.returncode} repo_clean={tree_state()==before_status}")
print("clean after:", tree_state()=="")
