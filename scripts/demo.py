"""Exercise the same checks as real files using synthetic metadata in a temporary directory."""

import tempfile
from pathlib import Path

from checks import ET, inspect_scene, load_json, require
from materials import native, split_materials


def fixture(scene):
    src = scene.parent
    (src / "sample.udsmesh").write_bytes(b"XML tests only")
    actors = "".join(
        f'''<ActorMesh name="sensor{i}" label="Sensor_{code}">
        <Transform tx="{i}" ty="0" tz="0"/><mesh name="mesh"/></ActorMesh>
        <MetaData reference="Actor.sensor{i}"><KeyValueProperty name="AssetID" val="{code}"/></MetaData>'''
        for i, code in enumerate(["AX", "BY", "CZ"])
    )
    xml = f"""<DatasmithUnrealScene><Host>Revit</Host>
        <StaticMesh name="mesh" label="Unit"><file path="sample.udsmesh"/>
        <Material id="0" name="mat"/></StaticMesh>
        <MaterialInstance name="mat" label="Demo_Panel"/>{actors}</DatasmithUnrealScene>"""
    scene.write_text(xml, encoding="utf8")

    return xml


def run_demo():
    cfg = load_json(Path(__file__).resolve().parents[1] / "assets/example.json")
    with tempfile.TemporaryDirectory() as tmp:
        scene = Path(tmp) / "sample.udatasmith"
        fixture(scene)
        root, original = inspect_scene(scene, cfg, False)
        native(root, split_materials(root, cfg), cfg["uv_unit_m"])
        converted = Path(tmp) / "converted.udatasmith"
        ET.ElementTree(root).write(converted, encoding="utf8")
        output, after = inspect_scene(converted, cfg, False)
        require(after == original, "Actor data changed")
        props = output.findall("MetaData/KeyValueProperty")
        props[1].set("val", props[0].get("val"))
        ET.ElementTree(output).write(converted, encoding="utf8")
        try:
            inspect_scene(converted, cfg, False)
        except ValueError as exc:
            if "duplicated" not in str(exc):
                raise
        else:
            raise ValueError("Duplicate was not detected")
        return {
            "mode": "synthetic XML",
            "actors": len(after),
            "meshes": len(output.findall("StaticMesh")),
            "verified_ids": [a["data"]["AssetID"] for a in after],
            "pbr_materials": len(output.findall("UEPbrMaterial")),
            "duplicate_blocked": True,
            "ue_imported": False,
        }
