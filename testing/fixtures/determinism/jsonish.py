import argparse
import json
def rows():
    return [{"n": 1}]
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.parse_args()
    print(json.dumps(rows()))