"""Runs only inside an isolated UE editor launched by verify_ue.py."""

import json
import traceback
from pathlib import Path

import unreal as u

here = Path(__file__).resolve().parent


def probe():
    job = json.loads((here / "job.json").read_text(encoding="utf8"))
    cfg = job["profile"]
    ds = u.DatasmithSceneElement.construct_datasmith_scene_from_file(job["scene"])
    if not ds or not ds.translate_scene():
        raise RuntimeError("Translation failed")
    ds.get_options().base_options.static_mesh_options.generate_lightmap_u_vs = False
    res = ds.import_scene("/Game/Probe")
    if not res.import_succeed:
        raise RuntimeError("Import failed")
    actors = [a for a in res.imported_actors if isinstance(a, u.StaticMeshActor)]
    read = u.DatasmithContentLibrary.get_datasmith_user_data_value_for_key
    keys = {cfg.get("id", {}).get("key", "AssetID")}
    report = []
    materials = set()
    for a in actors:
        lab = a.get_actor_label()
        comp = a.static_mesh_component
        par = a.get_attach_parent_actor()
        if (
            not comp.static_mesh
            or not comp.get_materials()
            or any(not v for v in comp.get_materials())
        ):
            raise RuntimeError("Missing mesh or material on " + lab)
        materials.update(v.get_name() for v in comp.get_materials())
        report.append(
            {
                "label": lab,
                "pos": a.get_actor_location().to_tuple(),
                "parent": par.get_actor_label() if par else None,
                "data": {k: read(a, k) for k in keys},
                "mesh": comp.static_mesh.get_name(),
            }
        )
    return {
        "actors": report,
        "materials": sorted(materials),
        "engine": u.SystemLibrary.get_engine_version(),
    }


try:
    result = probe()
except Exception:  # noqa: BLE001 - propagate the editor traceback to the host
    result = {"error": traceback.format_exc()}
(here / "import.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
