import argparse
import datetime
def decide():
    return datetime.datetime.now()
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
# --json --self-test --replay --check-bindings
BINDINGS = {}