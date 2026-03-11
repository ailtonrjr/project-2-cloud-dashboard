import pathlib

REQUIRED_FILES = [
    "task1_analysis/data_analysis.py",
    "task3_serverless/lambda-function.py",
    "task2_docker/Dockerfile",
    "data/All_Diets.csv",
]

missing = [p for p in REQUIRED_FILES if not pathlib.Path(p).exists()]
if missing:
    raise SystemExit(f"Missing required files: {missing}")

print("Smoke check OK: All required files are present.")