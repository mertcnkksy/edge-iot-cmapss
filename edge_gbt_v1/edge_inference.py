import json
import math
from pathlib import Path


class EdgeGBTRegressor:

    def __init__(self, model_path):

        self.model_path = Path(model_path)

        with self.model_path.open(
            "r", encoding="utf-8"
        ) as f:
            model = json.load(f)

        if model["format_version"] != 1:
            raise ValueError("Unsupported model format")

        if model["model_type"] != "GBTRegressor":
            raise ValueError("Invalid model type")

        if model["aggregation"] != "weighted_sum":
            raise ValueError("Invalid aggregation")

        if model["split_rule"] != "less_than_or_equal_goes_left":
            raise ValueError("Invalid split rule")

        self.feature_names = tuple(model["feature_names"])
        self.feature_count = model["feature_count"]
        self.tree_count = model["tree_count"]
        self.trees = model["trees"]

        if len(self.feature_names) != self.feature_count:
            raise ValueError("Feature count mismatch")

        if len(set(self.feature_names)) != self.feature_count:
            raise ValueError("Duplicate features")

        if len(self.trees) != self.tree_count:
            raise ValueError("Tree count mismatch")

        if self.tree_count == 0:
            raise ValueError("Empty model")

        for tree in self.trees:

            if not math.isfinite(tree["weight"]):
                raise ValueError("Invalid tree weight")

            self._validate_node(tree["root"])

    def _validate_node(self, node):

        if node["type"] == "leaf":

            if not math.isfinite(node["value"]):
                raise ValueError("Invalid leaf value")

            return

        if node["type"] != "split":
            raise ValueError("Invalid node type")

        index = node["feature_index"]

        if type(index) is not int or not 0 <= index < self.feature_count:
            raise ValueError("Invalid feature index")

        if not math.isfinite(node["threshold"]):
            raise ValueError("Invalid threshold")

        self._validate_node(node["left"])
        self._validate_node(node["right"])

    def prepare_features(self, record):

        features = []

        for name in self.feature_names:

            if name not in record:
                raise ValueError(f"Missing sensor: {name}")

            try:
                value = float(record[name])
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f"Invalid sensor: {name}")

            if not math.isfinite(value):
                raise ValueError(f"Non-finite sensor: {name}")

            features.append(value)

        return features

    @staticmethod
    def _predict_tree(node, features):

        while node["type"] != "leaf":

            index = node["feature_index"]

            if features[index] <= node["threshold"]:
                node = node["left"]
            else:
                node = node["right"]

        return node["value"]

    def predict(self, record):

        features = self.prepare_features(record)

        prediction = 0.0

        for tree in self.trees:

            tree_prediction = self._predict_tree(
                tree["root"],
                features
            )

            prediction += tree["weight"] * tree_prediction

        if not math.isfinite(prediction):
            raise ValueError("Invalid prediction")

        return prediction

    def predict_batch(self, records):

        return [
            self.predict(record)
            for record in records
        ]

    def model_info(self):

        return {
            "feature_count": self.feature_count,
            "tree_count": self.tree_count,
            "feature_names": list(self.feature_names),
            "model_size_kb": round(
                self.model_path.stat().st_size / 1024,
                2
            )
        }
