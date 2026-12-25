"""Replay the coverage query from T14 in a separate local Spark process."""
import argparse
import csv
import json
import os
from datetime import UTC, datetime
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PANEL_RUN = "t14_full"
SQL = """SELECT meter_id,
       date_format(bin_start_utc,'yyyy-MM') AS month_utc,
       reason, count(*) AS bins, sum(row_count) AS input_rows
FROM scale_panel
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3"""


def replay():
    # Keep Java, Spark and their temporary files out of the Streamlit process.
    from honda.panel import spark_session
    from honda.run import Run, completed_input, sha256, write_json

    parser = argparse.ArgumentParser()
    parser.add_argument("--prior")
    args = parser.parse_args()
    run_id = datetime.now(UTC).strftime("demo_coverage_%Y%m%dT%H%M%S_%f")
    with Run(ROOT / "runs" / run_id, "demo_coverage", prior=args.prior) as run:
        run.info["command"] = [sys.executable, "-m", "app.spark_demo", *sys.argv[1:]]
        run.info["code_sha256"]["app/spark_demo.py"] = sha256(__file__)
        base = completed_input(run, ROOT / "runs" / PANEL_RUN, "T14", ["panel", "coverage.csv"])
        (run.path / "coverage.sql").write_text(SQL + "\n", encoding="utf-8")
        with spark_session(run) as spark:
            spark.read.parquet(str(base / "panel")).createOrReplaceTempView("scale_panel")
            query = spark.sql(SQL)
            rows = query.collect()
            plan = query._jdf.queryExecution().executedPlan().toString()
            (run.path / "plan.txt").write_text(plan, encoding="utf-8")
        with (base / "coverage.csv").open(encoding="utf-8") as stream:
            expected = list(csv.reader(stream))[1:]
        if [list(map(str, row)) for row in rows] != expected:
            raise ValueError("Kết quả Spark khác coverage.csv của T14.")
        totals = dict(groups=len(rows), bins=sum(r.bins for r in rows),
                      input_rows=sum(r.input_rows for r in rows))
        run.info.update(totals)
        write_json(run.path / "checked.json", totals)
    print(json.dumps(dict(run_id=run_id, **totals)))


def launch(prior=None):
    env = {**os.environ, "SPARK_LOCAL_IP": "127.0.0.1", "PYSPARK_PYTHON": sys.executable,
           "PYTHONPATH": str(ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    jre = next((ROOT / ".runtime").glob("jdk-21*/bin/java"), None)
    if jre and not env.get("JAVA_HOME"):
        env["JAVA_HOME"] = str(jre.parents[1])
    cmd = [sys.executable, "-m", "app.spark_demo"]
    if prior:
        cmd.extend(["--prior", prior])
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip().splitlines()[-1] if proc.stderr else "Spark dừng sớm.")
    return json.loads(proc.stdout.strip().splitlines()[-1])


if __name__ == "__main__":
    replay()
