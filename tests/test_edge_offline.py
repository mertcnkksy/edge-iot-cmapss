"""Offline tests. Run from the repository with python -I tests/test_edge_offline.py -v."""

import json
import math
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
INFERENCE = ROOT / "edge_gbt_v1" / "edge_inference.py"
Regressor = runpy.run_path(str(INFERENCE))["EdgeGBTRegressor"]


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)


class SettingsTests(Workspace):
    def load(self, content="", **env):
        script = self.root / "mqtt_settings.py"
        shutil.copyfile(ROOT / script.name, script)
        (self.root / ".env").write_text(content, encoding="utf-8")
        with patch.dict(os.environ, env, clear=True):
            return runpy.run_path(str(script))

    def test_defaults_and_topics(self):
        s = self.load("MQTT_TOPIC_PREFIX=lab/pi")
        self.assertEqual((s["BROKER"], s["PORT"]), ("broker.hivemq.com", 1883))
        self.assertEqual(s["RESOURCES"], "lab/pi/resources/v1")
        self.assertEqual(s["TELEMETRY"], "lab/pi/telemetry/v1")
        self.assertEqual(s["LEGACY"], "lab/pi/telemetry")

    def test_environment_overrides_file(self):
        s = self.load(
            "MQTT_BROKER=file.local\nMQTT_PORT=1883\nMQTT_TOPIC_PREFIX=file",
            MQTT_BROKER="env.local",
            MQTT_PORT="1884",
            MQTT_TOPIC_PREFIX="env",
        )
        self.assertEqual(
            (s["BROKER"], s["PORT"], s["PREFIX"]), ("env.local", 1884, "env")
        )

    def test_bom_and_spaces(self):
        s = self.load("\ufeffMQTT_TOPIC_PREFIX = lab/a \n# comment\nMQTT_PORT=65535")
        self.assertEqual((s["PREFIX"], s["PORT"]), ("lab/a", 65535))

    def test_duplicate_key(self):
        with self.assertRaisesRegex(ValueError, "Repeated option"):
            self.load("MQTT_TOPIC_PREFIX=a\nMQTT_TOPIC_PREFIX=b")

    def test_missing_prefix(self):
        with self.assertRaisesRegex(ValueError, "MQTT_TOPIC_PREFIX"):
            self.load()

    def test_invalid_prefix(self):
        for value in (
            "a/#",
            "a/+",
            "a//b",
            "/a",
            "a/",
            "a b",
            "your-project-id",
            "a" * 181,
        ):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValueError, "MQTT_TOPIC_PREFIX"
            ):
                self.load(MQTT_TOPIC_PREFIX=value)

    def test_invalid_port(self):
        for value in ("0", "-1", "65536", "1.5", "abc", ""):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValueError, "MQTT_PORT"
            ):
                self.load(MQTT_TOPIC_PREFIX="lab", MQTT_PORT=value)

    def test_invalid_host(self):
        for value in ("", "host name", "http://host", "host:1883"):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValueError, "MQTT_BROKER"
            ):
                self.load(MQTT_TOPIC_PREFIX="lab", MQTT_BROKER=value)


def tiny_model():
    def leaf(value):
        return dict(type="leaf", value=value)

    split = dict(
        type="split", feature_index=1, threshold=5, left=leaf(8), right=leaf(2)
    )
    return dict(
        format_version=1,
        model_type="GBTRegressor",
        aggregation="weighted_sum",
        split_rule="less_than_or_equal_goes_left",
        feature_names=["s1", "s2"],
        feature_count=2,
        tree_count=2,
        trees=[dict(weight=0.5, root=split), dict(weight=-1, root=leaf(1))],
    )


class ModelTests(Workspace):
    def load(self, **changes):
        path = self.root / "model.json"
        path.write_text(json.dumps({**tiny_model(), **changes}), encoding="utf-8")
        return Regressor(path)

    def test_equality_goes_left(self):
        self.assertEqual(self.load().predict({"s2": "5", "s1": 99}), 3)

    def test_just_above_goes_right(self):
        self.assertEqual(self.load().predict({"s2": math.nextafter(5, 6), "s1": 0}), 0)

    def test_batch_order(self):
        m = self.load()
        self.assertEqual(
            m.predict_batch([dict(s1=0, s2=x) for x in (6, 4, 5)]), [0, 3, 3]
        )
        self.assertEqual(m.predict_batch([]), [])

    def test_missing_sensor(self):
        with self.assertRaisesRegex(ValueError, "Missing sensor: s2"):
            self.load().predict({"s1": 1})

    def test_bad_reading(self):
        for x in (None, "", "abc", "nan", math.inf, -math.inf):
            with self.subTest(x=x), self.assertRaises(ValueError):
                self.load().predict(dict(s1=x, s2=1))

    def test_bad_model_metadata(self):
        for key, value in dict(
            format_version=2,
            model_type="Other",
            aggregation="avg",
            split_rule="gt",
            tree_count=1,
            feature_count=3,
            feature_names=["a", "a"],
        ).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load(**{key: value})

    def test_empty_model(self):
        with self.assertRaisesRegex(ValueError, "Empty model"):
            self.load(trees=[], tree_count=0)

    def test_bad_split(self):
        for index in (-1, 2, True, 1.0):
            trees = tiny_model()["trees"]
            trees[0]["root"]["feature_index"] = index
            with self.subTest(index=index), self.assertRaisesRegex(
                ValueError, "feature index"
            ):
                self.load(trees=trees)

    def test_nonfinite_model(self):
        for field in ("weight", "threshold", "value"):
            trees = tiny_model()["trees"]
            target = {
                "weight": trees[0],
                "threshold": trees[0]["root"],
                "value": trees[1]["root"],
            }[field]
            target[field] = math.inf
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load(trees=trees)


class TelemetryTests(Workspace):
    def setUp(self):
        super().setUp()
        model = self.root / "edge_gbt_v1"
        model.mkdir()
        shutil.copyfile(INFERENCE, model / INFERENCE.name)
        (model / "rul_gbt_v1.json").write_text(
            json.dumps(tiny_model()), encoding="utf-8"
        )
        folder = self.root / "producer"
        folder.mkdir()
        script = folder / "edge_rul_telemetry.py"
        shutil.copyfile(ROOT / "producer" / script.name, script)
        publisher = types.ModuleType("edge_mqtt_publisher")
        publisher.DATA_PATH = self.root / "unused"
        self.parse = publisher.parse_line = Mock(
            return_value=dict(unit_id=7, cycle=9, s1=0, s2=5)
        )
        with patch.dict(sys.modules, {"edge_mqtt_publisher": publisher}), patch.object(
            sys, "path", sys.path.copy()
        ):
            sys.modules.pop("edge_inference", None)
            self.module = runpy.run_path(str(script))

    def test_packet(self):
        packet = self.module["create_telemetry"]("row")
        self.parse.assert_called_once_with("row")
        self.assertEqual(
            (packet["unit_id"], packet["cycle"], packet["predicted_rul"]), (7, 9, 3)
        )
        self.assertEqual(packet["model_version"], "GBT-V1")
        self.assertEqual(packet["inference_device"], "raspberry-pi-5")
        self.assertGreaterEqual(packet["inference_ms"], 0)
        self.assertEqual(
            datetime.fromisoformat(packet["inference_timestamp"]).utcoffset(),
            timedelta(0),
        )
        json.dumps(packet, allow_nan=False)

    def test_invalid_prediction(self):
        with patch.object(self.module["model"], "predict", return_value=math.nan):
            with self.assertRaisesRegex(ValueError, "Invalid RUL"):
                self.module["create_telemetry"]("row")

    def test_missing_sensor_in_packet(self):
        self.parse.return_value = {"s1": 1}
        with self.assertRaisesRegex(ValueError, "Missing sensor"):
            self.module["create_telemetry"]("row")


if __name__ == "__main__":
    unittest.main()
