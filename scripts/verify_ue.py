"""Run UE imports in a new disposable project. No production project is opened."""

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

from checks import inspect_scene, load_json, require, validate


def main():
    p = argparse.ArgumentParser()
    p.add_argument("scene", type=Path)
    p.add_argument("--profile")
    p.add_argument("--editor", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    args = p.parse_args()
    scene = args.scene.resolve()
    cfg = load_json(args.profile) if args.profile else {}
    root, actual = inspect_scene(scene, cfg)
    require(
        not root.findall("MaterialInstance") and root.findall("UEPbrMaterial"),
        "Verify a native PBR package",
    )
    editor = args.editor.resolve()
    require(
        editor.name.lower() == "unrealeditor-cmd.exe" and editor.is_file(),
        "Select UnrealEditor-Cmd.exe",
    )
    w = args.work.resolve()
    require(
        not w.exists() and not w.is_relative_to(scene.parent),
        "Use a fresh workspace outside the package",
    )
    w.mkdir(parents=True)
    (w / "Content").mkdir()
    (w / "Config").mkdir()
    project = w / "BimProbe.uproject"
    project.write_text(
        json.dumps(
            {
                "FileVersion": 3,
                "Plugins": [
                    {"Name": s, "Enabled": True}
                    for s in ("DatasmithImporter", "PythonScriptPlugin", "EditorScriptingUtilities")
                ],
            }
        ),
        encoding="utf8",
    )
    (w / "job.json").write_text(json.dumps({"scene": str(scene), "profile": cfg}), encoding="utf8")
    script = w / "ue_probe.py"
    shutil.copyfile(Path(__file__).with_name("ue_probe.py"), script)
    cmd = [
        str(editor),
        str(project),
        "-unattended",
        "-nop4",
        "-nosplash",
        "-NoSound",
        "-NoAutoSave",
        "-NoLiveCoding",
        "-NoSourceControl",
        "-NoAnalytics",
        "-NoLoadStartupPackages",
        "-nullrhi",
        "-ExecutePythonScript=" + str(script),
        "-abslog=" + str(w / "import.log"),
    ]
    run = subprocess.run(
        cmd,
        check=False,
        cwd=w,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=900,
    )
    require(run.returncode == 0 and (w / "import.json").is_file(), f"Inspect {w}/import.log")
    data = load_json(w / "import.json")
    require("error" not in data, data.get("error"))
    actors = data.pop("actors")
    require(len(actors) == len(actual), "Actor count changed on import")
    validate(actors, cfg)
    if cfg.get("id"):
        rule = cfg["id"]

        def indexed(items):
            return {
                a["data"][rule["key"]]: a
                for a in items
                if re.fullmatch(rule["label_regex"], a["label"])
            }

        before, after = indexed(actual), indexed(actors)
        require(before.keys() == after.keys(), "ID set changed")
        for k, a in before.items():
            b = after[k]
            require(
                math.dist(a["pos"], b["pos"]) < 0.01 and a["label"] == b["label"],
                f"Imported ID moved: {k}",
            )
            if a["parent"]:
                require(a["parent"] == b["parent"], f"Parent changed: {k}")
        data["unique_ids"] = len(after)
    if root.findall("UEPbrMaterial"):
        require(
            {a.get("label") for a in root.findall("UEPbrMaterial")} == set(data["materials"]),
            "Material assignment changed",
        )
    data.update(actors=len(actors), scene_sha256=hashlib.sha256(scene.read_bytes()).hexdigest())
    msg = json.dumps(data, ensure_ascii=False, indent=2)
    (w / "verified.json").write_text(msg, encoding="utf8")
    print(msg)


if __name__ == "__main__":
    main()
