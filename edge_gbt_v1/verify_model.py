import json
import math
import platform
import sys

from pathlib import Path
from edge_inference import EdgeGBTRegressor

BASE = Path(__file__).resolve().parent
TOLERANCE = 1e-6

model = EdgeGBTRegressor(
    BASE / "rul_gbt_v1.json"
)

with (BASE / "test_vectors.json").open(
    encoding="utf-8"
) as f:
    vectors = json.load(f)

if len(vectors) != 100:
    raise RuntimeError("Expected 100 test vectors")

if len({v["unit_id"] for v in vectors}) != 100:
    raise RuntimeError("Duplicate engine IDs")

differences = []
errors = []

for item in vectors:

    prediction = model.predict(item["sensors"])
    expected = item["spark_prediction"]

    if not math.isfinite(prediction):
        raise RuntimeError("Non-finite prediction")

    difference = abs(prediction - expected)

    differences.append(difference)
    errors.append(prediction - item["true_rul"])

passed = sum(d < TOLERANCE for d in differences)

rmse = math.sqrt(
    sum(e * e for e in errors) / len(errors)
)

mae = sum(abs(e) for e in errors) / len(errors)

print("=" * 55)
print("EDGE GBT MODEL VERIFICATION")
print("=" * 55)

print("Architecture:", platform.machine())
print("Python:", platform.python_version())
print("Features:", model.feature_count)
print("Trees:", model.tree_count)
print("Total tests:", len(vectors))
print("Passed:", passed)
print("Failed:", len(vectors) - passed)

print(f"Maximum difference: {max(differences):.15f}")
print(f"RMSE: {rmse:.8f}")
print(f"MAE: {mae:.8f}")

if passed != len(vectors):
    print("VERIFICATION FAILED")
    sys.exit(1)

print("VERIFICATION PASSED")
