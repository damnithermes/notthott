"""Dwight's attacks on --verify-anchor (origin/main 4182e8f9). Read-only on live data:
every mutation is applied to a temp copy of the two pinned files."""
import contextlib, io, os, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

CLONE = Path(os.environ.get("DWIGHT_REPO", Path(__file__).resolve().parents[2])).resolve()
LIVE = Path(os.environ.get("NOTTHOTT_HOME", "/home/ian/notthott"))
sys.path.insert(0, str(CLONE / "testing"))
import numbers_gate as n  # noqa: E402

REL_DB = "wow-sync/databases/recipes/wow-forever-db/wow_read.db"
REL_CLIENT = n.ANCHOR_CLIENT_SQLITE
ANCHOR = CLONE / "testing/fixtures/data-contract/anchors.json"


def make_home(mutate=None, drop_client=False):
    tmp = Path(tempfile.mkdtemp(prefix="dwight-atk-", dir=tempfile.gettempdir()))
    for rel in (REL_DB, REL_CLIENT):
        dst = tmp / "home" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(LIVE / rel, dst)
    if mutate:
        mutate(tmp / "home" / REL_DB)
    if drop_client:
        (tmp / "home" / REL_CLIENT).unlink()
    return tmp / "home"


def cli(home, extra=()):
    p = subprocess.run([sys.executable, str(CLONE / "testing/numbers_gate.py"),
                        "--verify-anchor", "--home", str(home), *extra],
                       capture_output=True, text=True, cwd=CLONE)
    out = (p.stdout + p.stderr).strip().splitlines()
    return p.returncode, out


def sql(db, *stmts):
    con = sqlite3.connect(db)
    for s in stmts:
        con.execute(s)
    con.commit()
    con.close()


def show(label, rc, out, expect):
    print(f"\n== {label}\n   expect: {expect}\n   rc={rc}")
    for line in out[-6:]:
        print("   | " + line[:220])


def main():
    results = {}
    # 0 baseline
    h = make_home()
    rc, out = cli(h); show("0 baseline unmutated copy", rc, out, "PASS rc=0")

    # 1 stale / count-changing: delete one r_zones row (data newer/older than blob)
    h = make_home(lambda p: sql(p, "DELETE FROM r_zones WHERE rowid = (SELECT max(rowid) FROM r_zones)"))
    rc, out = cli(h); show("1 count-changing: one r_zones row deleted", rc, out, "FAIL naming r_zones, rc=1")

    # 2 same row count, different content: swap two r_zones names
    def swap(p):
        sql(p, "UPDATE r_zones SET name = (SELECT name FROM r_zones WHERE rowid=2) WHERE rowid=1",
            "UPDATE r_zones SET name = 'SWAPPED-MARKER' WHERE rowid=2")
    h = make_home(swap)
    rc, out = cli(h); show("2 same count, one value changed (rowid 1 and 2)", rc, out, "FAIL naming r_zones, rc=1")

    # 3 built_at blind spot: a data column named built_at with real values in r_zones
    def addcol(p):
        # built_at already exists in 10 r_* tables (one build stamp value each in live data).
        sql(p, "UPDATE r_items SET built_at = 'semantic-' || rowid")
    h = make_home(addcol)
    rc, out = cli(h); show("3 r_items.built_at (existing column, 32011 rows) rewritten to per-row values", rc, out,
                           "FAIL if built_at is data; PASS means blind spot, rc=0")

    # 4 suffix blind spot: a plain table named r_price_fts with rows
    def fts_named(p):
        sql(p, "CREATE TABLE r_price_fts(sku TEXT, price INTEGER)",
            "INSERT INTO r_price_fts VALUES('a', 1),('b', 2)")
    h = make_home(fts_named)
    rc, out = cli(h); show("4 plain table r_price_fts (name ends _fts) with rows", rc, out,
                           "FAIL if rows matter; PASS = unpinned, rc=0")

    # 5 FTS virtual table with no r_ source: silently skipped by the docsize check
    def fts_virtual(p):
        sql(p, "CREATE VIRTUAL TABLE notes_fts USING fts5(body)",
            "INSERT INTO notes_fts VALUES('first note'),('second note')")
    h = make_home(fts_virtual)
    rc, out = cli(h); show("5 fts5 virtual table notes_fts with content (no r_notes source)", rc, out,
                           "PASS = content unpinned and no gap named, rc=0")

    # 6 volatile meta key carries a change
    def meta(p):
        sql(p, "INSERT OR REPLACE INTO read_model_meta(key, value) VALUES('hotfix_stale', 'CHANGED')")
    h = make_home(meta)
    rc, out = cli(h); show("6 read_model_meta.hotfix_stale changed", rc, out,
                           "PASS = dropped from digest (documented exclusion), rc=0")

    # 7 corrupt read model
    h = make_home(lambda p: p.write_bytes(b"not a sqlite file" * 500))
    rc, out = cli(h); show("7 garbage bytes as wow_read.db", rc, out, "non-zero rc, no PASS")

    # 8 zero-byte read model
    h = make_home(lambda p: p.write_bytes(b""))
    rc, out = cli(h); show("8 zero-byte wow_read.db", rc, out, "non-zero rc, no PASS")

    # 9 client sqlite missing
    h = make_home(drop_client=True)
    rc, out = cli(h); show("9 client sqlite missing", rc, out, "UNVERIFIED rc=3")

    # 10 home empty dir
    empty = Path(tempfile.mkdtemp(prefix="dwight-empty-", dir=tempfile.gettempdir()))
    rc, out = cli(empty); show("10 --home empty dir", rc, out, "UNVERIFIED rc=3")

    # 11 client sqlite replaced, CSV untouched (control)
    def client_mut(p):
        pass
    h = make_home()
    sql(h / REL_CLIENT, "UPDATE items SET 1") if False else None
    with sqlite3.connect(h / REL_CLIENT) as c:
        names = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
    rc, out = cli(h); show(f"11 control: client sqlite tables {names[:4]}", rc, out, "PASS rc=0")

    # 12 --home points at the live tree (read-only check, must not mutate)
    rc, out = cli(LIVE); show("12 --home /home/ian/notthott (live)", rc, out, "PASS rc=0")

    # 13 same-code: derivation bug self-confirms (in-process, injected committed text)
    orig = n._table_content
    def buggy(con, table):
        if table == "r_zones":
            return {"rows": 0, "sha256": "x"}
        return orig(con, table)
    h = make_home(lambda p: sql(p, "DELETE FROM r_zones WHERE rowid=1"))
    n._table_content = buggy
    try:
        doc, _ = n.derive_anchor_document(h)
        committed = n._anchor_text(doc)  # what a recorder running the buggy code would commit
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_same = n.verify_anchor(h, ANCHOR, repo_root=CLONE, committed_text=committed)
        print("\n== 13a same-code: buggy recorder + buggy verifier, real r_zones row deleted")
        print(f"   expect (if same-code proves little): PASS rc=0 -> rc={rc_same}")
        print("   | " + buf.getvalue().strip().splitlines()[-1][:220])
    finally:
        n._table_content = orig
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc_ind = n.verify_anchor(h, ANCHOR, repo_root=CLONE, committed_text=committed)
    print("== 13b same committed text, unpatched verifier")
    print(f"   rc={rc_ind}")
    for line in buf.getvalue().strip().splitlines()[-3:]:
        print("   | " + line[:220])


if __name__ == "__main__":
    main()
