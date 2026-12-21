"""Run the Phase 3 long-gap and donor-support workflow (T17+)."""
import argparse
import sys
from pathlib import Path

from .phase3_cases import run_t18
from .phase3_coverage import run_t17
from .quality_inputs import Checks
from .run import Run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=["T17", "T18", "T19", "T20", "T21", "E02", "T22", "T23"])
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--prior")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--experiment", type=Path, default=Path("configs/extension_e01.json"))
    parser.add_argument("--inventory", type=Path, default=Path("runs/t11_inventory"))
    parser.add_argument("--full", type=Path, default=Path("runs/t14_full"))
    parser.add_argument("--lock", type=Path, default=Path("runs/q01_lock_r2"))
    parser.add_argument("--map", type=Path, default=Path("runs/q03_map_r2"))
    parser.add_argument("--delivery", type=Path, default=Path("runs/q05_delivery_r2"))
    parser.add_argument("--coverage", type=Path, default=Path("runs/t17_coverage_r2"))
    parser.add_argument("--cases", type=Path, default=Path("runs/t18_cases"))
    parser.add_argument("--support", type=Path, default=Path("runs/t19_support"))
    parser.add_argument("--training", type=Path, default=Path("runs/t20_training"))
    parser.add_argument("--test-run", type=Path, default=Path("runs/t21_test_r2"))
    parser.add_argument("--extension", type=Path, default=Path("runs/e01_methods_r3"))
    parser.add_argument("--e02-run", type=Path, default=Path("runs/e02_test"))
    parser.add_argument("--repro-run", type=Path, default=Path("runs/t22_repro_r2"))
    parser.add_argument("--test-protocol", type=Path, default=Path("configs/extension_e02.json"))
    parser.add_argument("--repro-cases", type=Path)
    parser.add_argument("--repro-support", type=Path)
    parser.add_argument("--repro-training", type=Path)
    parser.add_argument("--repro-test", type=Path)
    parser.add_argument("--repro-extension", type=Path)
    parser.add_argument("--repro-e02", type=Path)
    parser.add_argument("--skip-extension", action="store_true")
    args = parser.parse_args()
    if args.config is None:
        args.config = Path("configs/evaluation_v3.json" if args.task == "T17" else "configs/evaluation_v3_1.json")
    with Run(args.run, args.task, prior=args.prior) as run:
        run.info["command"] = [sys.executable, "-m", "honda.phase3", *sys.argv[1:]]
        run.save()
        checks = Checks(run.path / "checks.json")
        if args.task == "T17":
            run_t17(run, checks, args)
        elif args.task == "T18":
            run_t18(run, checks, args)
        elif args.task == "T19":
            from .phase3_support import run_t19
            run_t19(run, checks, args)
        elif args.task == "T20":
            from .phase3_training import run_t20
            run_t20(run, checks, args)
        elif args.task == "T22":
            from .phase3_repro import run_t22
            run_t22(run, checks, args)
        elif args.task == "T23":
            from .phase3_delivery import run_t23
            run_t23(run, checks, args)
        else:
            from .phase3_test import run_test
            run_test(run, checks, args)


if __name__ == "__main__":
    main()
