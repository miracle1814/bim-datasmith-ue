"""Offline tests with fictitious metadata. Mesh bytes are placeholders, never import them in UE."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from materials import transfer

HERE = Path(__file__).resolve().parent


class Demo(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        src = self.root / "source"
        src.mkdir()
        self.scene = src / "demo.udatasmith"
        self.profile = self.root / "profile.json"
        self.cfg = json.loads((HERE.parent / "assets/example.json").read_text(encoding="utf8"))
        self.profile.write_text(json.dumps(self.cfg), encoding="utf8")
        (src / "sample.udsmesh").write_bytes(b"XML tests only")
        actors = "".join(
            f'''<ActorMesh name="sensor{i}" label="Sensor_{code}">
            <Transform tx="{i}" ty="0" tz="0"/><mesh name="mesh"/></ActorMesh>
            <MetaData reference="Actor.sensor{i}"><KeyValueProperty name="AssetID" val="{code}"/></MetaData>'''
            for i, code in enumerate(["AX", "BY", "CZ"])
        )
        self.xml = f"""<DatasmithUnrealScene><Host>Revit</Host>
            <StaticMesh name="mesh" label="Unit"><file path="sample.udsmesh"/>
            <Material id="0" name="mat"/></StaticMesh>
            <MaterialInstance name="mat" label="Demo_Panel"/>{actors}</DatasmithUnrealScene>"""
        self.scene.write_text(self.xml, encoding="utf8")

    def call(self, cmd, *args, scene=None, error=None):
        result = subprocess.run(
            [
                sys.executable,
                str(HERE / "pipeline.py"),
                cmd,
                str(scene or self.scene),
                "--profile",
                str(self.profile),
                *args,
            ],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_round_trip(self):
        stats = json.loads(self.call("inspect"))
        self.assertEqual((stats["actors"], stats["meshes"], stats["unique_ids"]), (3, 1, 3))
        self.call("build", "--out", "native")
        native = self.root / "native" / "Scene_UE.udatasmith"
        self.assertEqual(json.loads(self.call("validate", scene=native))["native"], 1)
        self.call("pack", "--out", "handoff", scene=native)
        packed = self.root / "handoff" / "UE" / native.name
        self.assertEqual(packed.read_bytes(), native.read_bytes())
        self.call("validate", scene=packed)
        self.assertEqual(self.scene.read_text(encoding="utf8"), self.xml)

    def test_duplicate(self):
        self.scene.write_text(self.xml.replace('val="BY"', 'val="AX"'), encoding="utf8")
        self.call("validate", error="duplicated")

    def test_mismatch(self):
        self.scene.write_text(self.xml.replace("Sensor_BY", "Sensor_ZZ"), encoding="utf8")
        self.call("validate", error="ID does not match")

    def test_external_resource(self):
        (self.root / "outside.udsmesh").write_bytes(b"outside")
        self.scene.write_text(
            self.xml.replace("sample.udsmesh", "../outside.udsmesh"), encoding="utf8"
        )
        self.call("validate", error="outside package")

    def test_output_protection(self):
        self.call("build", "--out", "source", error="new output directory")

    def test_tm_csv(self):
        self.call("prepare", "--out", "tm", error="valid TM library")
        self.assertFalse((self.root / "tm").exists())
        self.cfg["materials"]["Demo_Panel"].update(tm="Example", guid="1" * 32)
        self.profile.write_text(json.dumps(self.cfg), encoding="utf8")
        self.call("prepare", "--out", "tm")
        with (self.root / "tm" / "Substitution.csv").open(encoding="utf8") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[2][5], "M_Panel")
        self.assertTrue(all(len(row) == 24 for row in rows))

    def test_tm_scale(self):
        def make(scale, shift=0):
            path = self.root / f"tm-{scale}-{shift}.udatasmith"
            xml = ET.fromstring(
                '<DatasmithUnrealScene><Host>Twinmotion</Host><MaterialInstance label="Tile"/></DatasmithUnrealScene>'
            )
            ET.SubElement(
                xml[1],
                "KeyValueProperty",
                name="UVOffsetAndScale",
                val=f"(R={shift},G=0,B={scale},A={scale})",
            )
            ET.ElementTree(xml).write(path)
            return path

        p = {
            "label": "M_Tile",
            "tm_label": "Tile",
            "normal": "T_floor_N",
            "metallic": 0,
            "roughness": 0.5,
        }
        transfer({"Demo_Floor": p}, make(2), make(1))
        self.assertEqual(p["uv_ratio"], [0.5, 0.5])
        with self.assertRaisesRegex(ValueError, "UV translation"):
            transfer({"Demo_Floor": p}, make(2), make(1, 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
