import argparse
import datetime
def _now(stamp=None):
    return datetime.datetime.now(stamp)
def header():
    return {"source": 1, "build": 2, "generated_at": 3, "content_checked_at": 4}
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
# --json --self-test --replay --check-bindings
BINDINGS = {}