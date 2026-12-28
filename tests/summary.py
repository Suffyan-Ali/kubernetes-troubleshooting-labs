"""Produce a GitHub job summary from the actual observations in this run."""
import json
from pathlib import Path

print("## Kubernetes recovery evidence\n")
print("| Case | Fault observed | HTTP verification | Seconds |")
print("| --- | --- | --- | ---: |")
passed = 0
for i in range(1, 25):
    path = Path(f"reports/{i:02}.json")
    if path.exists():
        row = json.loads(path.read_text())
        fault = row["fault"].replace("|", "/").replace("\n", " ")
        print(f'| {i:02} | {fault} | {row["repair"]} | {row["seconds"]} |')
        passed += 1
    else:
        print(f"| {i:02} | No complete result | Check the job log | — |")
print(f"\n**{passed}/24** cases recorded both observations. Job status also covers cleanup.")
