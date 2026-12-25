"""Shared source-file and post-import checks. Python 3.10+."""

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def file_at(base, name):
    require(
        name and not Path(name).is_absolute() and not Path(name).drive and ":" not in name,
        f"Require a relative resource path: {name}",
    )
    p = (base / name).resolve()
    require(
        p.is_relative_to(base.resolve()) and p.is_file() and p.stat().st_size,
        f"Missing or outside package: {name}",
    )
    return p


def load_json(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Duplicate JSON key")
        return obj

    def nonfinite(value):
        raise ValueError(f"Non-finite JSON number {value}")

    result = json.loads(
        Path(path).read_text(encoding="utf-8-sig"),
        object_pairs_hook=unique,
        parse_constant=nonfinite,
    )
    require(isinstance(result, dict), "Expected a JSON object")
    return result


def index(nodes, key="name"):
    nodes = list(nodes)
    by = {n.get(key): n for n in nodes}
    require(
        len(nodes) == len(by) and all(by), f"Duplicate or missing {key}: check scene identifiers"
    )
    return by


def rows(root):
    metadata = {}
    for m in root.findall("MetaData"):
        ref = m.get("reference", "")
        if ref.startswith("Actor."):
            props = metadata.setdefault(ref[6:], {})
            for item in m.findall("KeyValueProperty"):
                key, v = item.get("name"), item.get("val")
                require(key not in props or props[key] == v, f"Conflicting {ref}.{key}")
                props[key] = v
    parents = {
        child.get("name"): a.get("label")
        for a in root.iter()
        if a.tag.startswith("Actor")
        for child in a.findall("./children/ActorMesh")
    }
    out = []
    for name, a in index(root.iter("ActorMesh")).items():
        t = a.find("Transform")
        xyz = [float(t.get(k)) for k in ("tx", "ty", "tz")]
        require(all(map(math.isfinite, xyz)), f"Nonfinite coordinates {name}")
        out.append(
            {
                "actor_name": name,
                "transform": dict(t.attrib),
                "label": a.get("label", ""),
                "parent": parents.get(name),
                "pos": xyz,
                "data": metadata.get(name, {}),
                "mesh": a.find("mesh").get("name"),
            }
        )
    return out


def validate(actual, cfg):
    if "id" not in cfg:
        return None
    rule = cfg["id"]
    require(
        isinstance(rule, dict)
        and all(isinstance(rule.get(k), str) and rule[k].strip() for k in ("key", "label_regex")),
        "Set id.key and id.label_regex or remove id",
    )
    if "count" in rule:
        require(
            type(rule["count"]) is int and rule["count"] > 0, "Use a positive integer for id.count"
        )
    try:
        pattern = re.compile(rule["label_regex"])
    except re.error as exc:
        raise ValueError(f"Invalid id.label_regex: {exc}") from exc
    selected = [(a, pattern.fullmatch(a["label"])) for a in actual]
    selected = [(a, m) for a, m in selected if m]
    ids = [a["data"].get(rule["key"]) for a, m in selected]
    require(
        len(ids) > 0 and len(ids) == rule.get("count", len(ids)),
        f"Matched {len(ids)} actors for {rule['key']}, expected {rule.get('count', 'at least one')}",
    )
    require(
        all(isinstance(v, str) and v.strip() for v in ids) and len(set(ids)) == len(ids),
        f"{rule['key']} missing or duplicated, {len(set(ids))} distinct / {len(ids)}",
    )
    for (a, m), value in zip(selected, ids):
        require(
            not m.groups() or m.group(1) == value,
            f"ID does not match label {a['label']} = {value}",
        )

    if "expected" in rule:
        roster = rule["expected"]
        require(
            isinstance(roster, list)
            and all(isinstance(v, str) and v.strip() for v in roster)
            and len(set(roster)) == len(roster),
            "id.expected must contain distinct string IDs",
        )
        missing = set(roster) - set(ids)
        extra = set(ids) - set(roster)
        require(
            not missing and not extra,
            f"Roster mismatch: {len(missing)} missing, {len(extra)} unexpected",
        )
    return len(ids)


def inspect_scene(path, cfg, verbose=True):
    root = ET.parse(path).getroot()
    require(root.tag == "DatasmithUnrealScene", "Expected DatasmithUnrealScene")
    meshes = index(root.findall("StaticMesh"))
    mats = index(a for a in root if a.tag in ("MaterialInstance", "UEPbrMaterial", "Material"))
    tex = index(root.findall("Texture"))
    actual = rows(root)
    verified = validate(actual, cfg)
    ids = Counter(a["data"].get(cfg.get("id", {}).get("key", "AssetID")) for a in actual)
    ids.pop(None, None)
    stats = {
        "verified_ids": verified,
        "host": root.findtext("Host"),
        "actors": len(actual),
        "meshes": len(meshes),
        "textures": len(tex),
        "materials": [a.get("label") for a in mats.values()],
        "native": len(root.findall("UEPbrMaterial")),
        "external_parents": sorted({a.get("PathName") for a in mats.values() if a.get("PathName")}),
        "ids": sum(ids.values()),
        "unique_ids": len(ids),
        "most_reused_mesh": Counter(a["mesh"] for a in actual).most_common(1),
    }
    require(
        actual and meshes and all(a["mesh"] in meshes for a in actual),
        "Empty scene or unresolved mesh",
    )
    for m in meshes.values():
        resource = file_at(path.parent, m.find("file").get("path"))
        require(resource.suffix.lower() == ".udsmesh", "Unsupported mesh type")
    for x in root.findall("StaticMesh/Material") + root.findall(".//ActorMesh/MaterialOverride"):
        require(x.get("name") in mats, f"Unknown material: {x.attrib}")
    for t in tex.values():
        p = file_at(path.parent, t.get("file"))
        if t.find("Hash") is not None and stats["native"]:
            require(
                hashlib.md5(p.read_bytes()).hexdigest() == t.find("Hash").get("value").lower(),
                f"Check texture hash: {p.name}",
            )
    for expr in root.findall("UEPbrMaterial/Expressions/Texture"):
        require(expr.get("PathName") in tex, f"Unknown texture: {expr.attrib}")
    if not cfg.get("id") and ids:
        require(len(ids) == sum(ids.values()), "Duplicate AssetID values")
    if verbose:
        print(json.dumps(stats, ensure_ascii=False))
    return root, actual
