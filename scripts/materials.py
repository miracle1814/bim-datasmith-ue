"""Revit material labels -> Twinmotion substitutions -> native Datasmith PBR."""

import copy
import csv
import math
import re
import uuid

from checks import ET, index, require


def rgb(s):
    require(re.fullmatch("[0-9a-fA-F]{6}", s), f"Bad RGB {s}")
    return [int(s[i : i + 2], 16) for i in (0, 2, 4)]


def linear(s):
    return [((v / 255 + 0.055) / 1.055) ** 2.4 if v > 10 else v / 3294.6 for v in rgb(s)]


def color(triple):
    return "(R={:.6f},G={:.6f},B={:.6f},A=1.000000)".format(*tuple(triple))


def split_materials(root, cfg):
    require(
        root.findtext("Host") == "Revit"
        and root.findall("MaterialInstance")
        and not any(m.tag in ("UEPbrMaterial", "Texture", "Material") for m in root),
        "Builder expects a Revit MaterialInstance baseline without embedded textures or PBR. Preserve other scenes and adapt first.",
    )
    for part in cfg.get("split", []):
        mats = index(root.findall("MaterialInstance"), "label")
        targets = [m for m in root.findall("StaticMesh") if m.get("label") == part["mesh"]]
        require(targets, "Unknown split mesh " + part["mesh"])
        old = mats[part["source"]]
        require(part["label"] not in mats, "Already split. Use the original source.")
        new = copy.deepcopy(old)
        new.attrib.update(name=part["name"], label=part["label"])
        root.insert(list(root).index(old), new)
        for target in targets:
            slots = [s for s in target.findall("Material") if s.get("name") == old.get("name")]
            require(slots, f"Expected shared material missing on {part['mesh']}")
            for slot in slots:
                slot.set("name", part["name"])
    mats = index(root.findall("MaterialInstance"), "label")
    missing = set(mats) - set(cfg["materials"])
    require(not missing, f"Map source material labels in profile first: {sorted(missing)}")
    used = {s: copy.deepcopy(cfg["materials"][s]) for s in mats}
    names = [p["label"] for p in used.values()]
    require(
        len(names) == len(set(names)) and all(re.fullmatch("[A-Za-z0-9_]+", n) for n in names),
        "Use unique ASCII template labels",
    )
    for p in used.values():
        p["tint"] = linear(p["color"])
        p.setdefault("size_m", 1.0)
        p.setdefault("tm_roughness_scale", 1.0)
        require(0 < p["tm_roughness_scale"] <= 2, "Bad TM roughness factor")
        require(
            all(0 <= p[k] <= 1 for k in ["metallic", "roughness"]) and p.get("size_m", 1) > 0,
            "Invalid PBR parameters",
        )
    return used


def prepare(root, used, out):
    for m in root.findall("MaterialInstance"):
        p = used[m.get("label")]
        m.set("label", p["label"])
        values = {
            "DiffuseColor": color(p["tint"]),
            "Glossiness": "%.6f" % (1 - p["roughness"]),
            "IsMetal": str(bool(p["metallic"])),
        }
        if "opacity" in p:
            require(0 <= p["opacity"] <= 1, "Invalid opacity")
            values.update(Transparency="%.6f" % (1 - p["opacity"]))
        for k in m:
            if k.get("name") in values:
                k.set("val", values[k.get("name")])
    with (out / "Substitution.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["#version=2"] + [""] * 23)
        w.writerow(
            [
                "#Row ID",
                "Row Name",
                "Substitution Type",
                "Filter",
                "Condition",
                "Value",
                "TM Library GUID",
                "Instance Type",
                "Parameter Overrides >>>",
            ]
            + [""] * 15
        )
        for i, p in enumerate(used.values(), 1):
            require(
                not any(p["label"] in o["label"] for o in used.values() if o != p),
                "Ambiguous Contains rules",
            )
            require(
                isinstance(p.get("tm"), str)
                and re.fullmatch(r"[\w][\w .()/-]*", p["tm"])
                and uuid.UUID(p.get("guid") or "0" * 32).int,
                "Supply a valid TM library name and GUID before prepare",
            )
            p["guid"] = str(uuid.UUID(p["guid"])).upper()
            glass = "opacity" in p
            tint = "[TintColor {} {} {}]".format(*rgb(p["color"]))
            args = (
                ["[BaseMaterialType 0]", tint]
                if glass
                else [
                    tint,
                    f"[Scale {p['size_m']}]",
                    f"[Roughness {p['roughness'] * p['tm_roughness_scale']:.3f}]",
                    f"[Metallic {p['metallic']}]",
                ]
            )
            row = [
                f"{i:02d}-" + ("Glass Standard" if glass else "Generic"),
                p["tm"],
                "Material",
                "Name",
                "Contains",
                p["label"],
                p["guid"],
                "Copy",
            ] + args
            w.writerow(row + [""] * (24 - len(row)))


def vector(s):
    v = [float(x) for x in re.findall(r"[RGBA]=([-+0-9.eE]+)", s)]
    require(len(v) == 4 and all(map(math.isfinite, v)), f"Invalid vector: {s}")
    return v


def transfer(used, reference, edited):
    def read(path):
        root = ET.parse(path).getroot()
        require(root.findtext("Host") == "Twinmotion", "Expected Twinmotion export")
        return {
            lab: {p.get("name"): p.get("val") for p in m}
            for lab, m in index(root.findall("MaterialInstance"), "label").items()
        }

    base, after = read(reference), read(edited)
    require(
        set(base) == set(after) and len(used) == len(base),
        "Material set changed. Reconcile material links before updating.",
    )
    assigned = set()
    for p in used.values():
        candidates = [
            k
            for k, v in base.items()
            if "TintColor" in v and math.dist(p["tint"], vector(v["TintColor"])[:3]) < 0.0001
        ]
        key = p.get("tm_label") or (candidates[0] if len(candidates) == 1 else None)
        require(key in base and key not in assigned, f"Map tm_label explicitly for {p['label']}")
        assigned.add(key)
        old, new = base[key], after[key]
        changed = {k for k in set(old) | set(new) if old.get(k) != new.get(k)}
        allowed = {"TintColor", "UVOffsetAndScale", "MetallicAmount", "RoughnessAmount"}
        if "opacity" in p:
            allowed = {"TintColor"}
        if "base_map" in p:
            allowed.discard("TintColor")
        if "rough_map" in p:
            allowed.discard("RoughnessAmount")
        require(changed <= allowed, f"Reconcile unsupported changes in {key}: {changed - allowed}")
        if "TintColor" in changed:
            p["tint"] = vector(new["TintColor"])[:3]
        if "opacity" not in p:
            if "MetallicAmount" in changed:
                p["metallic"] = float(new["MetallicAmount"])
            if "RoughnessAmount" in changed:
                p["roughness"] = round(float(new["RoughnessAmount"]) / p["tm_roughness_scale"], 6)
            require(all(0 <= p[k] <= 1 for k in ("metallic", "roughness")), f"Recalibrate {key}")
        if "UVOffsetAndScale" in changed:
            a, b = [vector(o["UVOffsetAndScale"]) for o in (old, new)]
            require(
                a[:2] == b[:2] and min(a[2:] + b[2:]) > 0,
                "UV translation or inversion requires manual mapping",
            )
            require(
                any(k in p for k in ("normal", "base_map", "rough_map")),
                f"No native map to scale on {key}",
            )
            p["uv_ratio"] = [
                1 / round(x / y)
                if round(x / y) > 0 and math.isclose(x / y, round(x / y), rel_tol=1e-5)
                else y / x
                for x, y in zip(a[2:], b[2:])
            ]
        if changed:
            print(p["label"], sorted(changed), "UV multiplier", p.get("uv_ratio"))


def native(root, used, unit):
    require(unit > 0 and math.isfinite(unit), "Bad UV unit")
    maps = {}
    for old in root.findall("MaterialInstance"):
        p = used[old.get("label")]
        node = ET.Element("UEPbrMaterial", name=old.get("name"), label=p["label"])
        exp = ET.SubElement(node, "Expressions")

        def link(dest, slot, idx, output=0):
            ET.SubElement(dest, "Input", Name=slot, expression=str(idx), OutputIndex=str(output))

        def const(slot, value, kind="Scalar", *, node=node, exp=exp):
            link(node, slot, len(exp))
            ET.SubElement(exp, kind, Name=slot, constant=str(value))

        def sample(slot, key, mode, *, p=p, node=node, exp=exp):
            img = p[key]
            require(
                re.fullmatch("[A-Za-z0-9_]+", img) and maps.setdefault(img, mode) == mode,
                "Texture name or mode conflict",
            )
            link(node, slot, len(exp), int(mode == "5"))
            expr = ET.SubElement(exp, "Texture", Name=slot + "Map", PathName=img)
            link(expr, "Coordinates", 0)

        if any(k in p for k in ("normal", "base_map", "rough_map")):
            u, v = [round(unit / p["size_m"] * q, 7) for q in p.get("uv_ratio", [1, 1])]
            require(min(u, v) > 0 and all(map(math.isfinite, [u, v])), "Invalid UV tiling")
            ET.SubElement(exp, "TextureCoordinate", Index="0", UTiling=str(u), VTiling=str(v))
        if "normal" in p:
            sample("Normal", "normal", "2")
        if "base_map" in p:
            sample("BaseColor", "base_map", "0")
        else:
            const("BaseColor", color(p["tint"]), "Color")
        const("Metallic", p["metallic"])
        if "rough_map" in p:
            sample("Roughness", "rough_map", "5")
        else:
            const("Roughness", p["roughness"])
        if "opacity" in p:
            require(0 <= p["opacity"] <= 1, "Invalid opacity")
            const("Opacity", p["opacity"])
            ET.SubElement(node, "TranslucencyLightingMode", value="5")
        ET.SubElement(node, "Blendmode", value="2" if "opacity" in p else "0")
        root.insert(list(root).index(old), node)
        root.remove(old)
    return maps
