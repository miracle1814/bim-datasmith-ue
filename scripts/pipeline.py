"""Inspect, stage Twinmotion input, build native PBR, or collect a clean handoff."""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

from checks import ET, file_at, inspect_scene, load_json, require
from materials import native, prepare, split_materials, transfer


def copy(src, dst):
    dst.parent.mkdir(exist_ok=True, parents=True)
    if dst.exists():
        require(dst.read_bytes() == src.read_bytes(), f"Name collision: {dst}")
    else:
        shutil.copyfile(src, dst)
        require(dst.read_bytes() == src.read_bytes(), f"Copy failed: {dst}")


def build(args, cfg, path, out):
    root, before = inspect_scene(path, cfg)
    if args.command == "pack":
        require(
            root.findall("UEPbrMaterial")
            and not root.findall("MaterialInstance")
            and not root.findall("Material"),
            "Package a validated native file",
        )
        for s in root.findall("StaticMesh/file") + root.findall("Texture"):
            relative = s.get("path") or s.get("file")
            source = file_at(path.parent, relative)
            require(".." not in Path(relative).parts, "Unsafe path")
            require(
                source.suffix.lower() in {".png", ".udsmesh"},
                "Package expects generated PNG and UDSMESH files",
            )
            copy(source, out / "UE" / relative)
        copy(path, out / "UE" / path.name)
        if args.rvt:
            rvt = Path(args.rvt)
            require(rvt.suffix.lower() == ".rvt" and rvt.stat().st_size, "Select a nonempty RVT")
            copy(rvt, out / rvt.name)
        return out / "UE" / path.name
    used = split_materials(root, cfg)
    for f in root.findall("StaticMesh/file"):
        src = file_at(path.parent, f.get("path"))
        copy(src, out / "Meshes" / src.name)
        f.set("path", "Meshes/" + src.name)
    if root.find("ResourcePath") is not None:
        root.find("ResourcePath").text = "."
    if args.command == "prepare":
        prepare(root, used, out)
    else:
        if args.tm_reference or args.tm_edited:
            require(args.tm_reference and args.tm_edited, "Supply paired TM reference and edit")
            transfer(used, args.tm_reference, args.tm_edited)
        maps = native(root, used, float(cfg["uv_unit_m"]))
        lib = (
            Path(args.textures)
            if args.textures
            else Path(__file__).resolve().parents[1] / "assets" / "textures"
        )
        for name, mode in sorted(maps.items()):
            src = file_at(lib, name + ".png")
            copy(src, out / "Textures" / src.name)
            node = ET.Element(
                "Texture",
                name=name,
                label=name,
                texturemode=mode,
                texturefilter="3",
                textureaddressx="0",
                textureaddressy="0",
                rgbcurve="-1.000000",
                srgb="1" if mode == "0" else "2",
                file="Textures/" + src.name,
            )
            ET.SubElement(node, "Hash", value=hashlib.md5(src.read_bytes()).hexdigest())
            root.insert(5, node)
    ET.indent(root, space="\t")
    target = out / ("Scene_TM.udatasmith" if args.command == "prepare" else "Scene_UE.udatasmith")
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=False)
    _, after = inspect_scene(target, cfg, False)
    require(before == after, "Actor data changed during conversion")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="Run the offline example without source files or an editor")
    for cmd in ("inspect", "validate", "prepare", "build", "pack"):
        s = sub.add_parser(cmd)
        s.add_argument("scene", type=Path)
        s.add_argument("--profile", required=cmd in ("prepare", "build"))
        if cmd in ("prepare", "build", "pack"):
            s.add_argument("--out", type=Path, required=True)
        if cmd == "pack":
            s.add_argument("--rvt")
        if cmd == "build":
            s.add_argument("--tm-reference")
            s.add_argument("--tm-edited")
            s.add_argument("--textures")
    args = parser.parse_args()
    if args.command == "demo":
        from demo import run_demo

        print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
        return
    cfg = load_json(args.profile) if args.profile else {}
    path = args.scene.resolve()
    require(path.suffix.lower() == ".udatasmith", "Use a Datasmith scene file")
    if args.command in ("inspect", "validate"):
        inspect_scene(path, cfg)
        return
    out = args.out.resolve()
    require(
        not out.exists() and not out.is_relative_to(path.parent),
        f"Choose a new output directory: {out}",
    )
    out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="dsstage_") as tmp:
        stage = Path(tmp) / "ready"
        stage.mkdir()
        target = build(args, cfg, path, stage)
        inspect_scene(target, cfg)
        require(not out.exists(), "Destination changed")
        stage.rename(out)
        print(out / target.relative_to(stage))


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        OSError,
        KeyError,
        ET.ParseError,
        TypeError,
        AttributeError,
        OverflowError,
        IndexError,
    ) as e:
        sys.exit(f"STOP: {e}")
