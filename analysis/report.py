"""Render thesis measurements from one or more existing software run artifacts."""

import argparse

from plaimera_instruments.report import main as instrument


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="cases/legacy/case1_ble_temperature_oled_baseline_v4tov5")
    parser.add_argument("--run", help="Directory holding an archived migration")
    parser.add_argument("--eval", help="Saved method_evaluation.json")
    parser.add_argument("--out", help="Output basename for JSON and Markdown")
    args = parser.parse_args()
    return instrument(args.case, args.run, args.eval, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
