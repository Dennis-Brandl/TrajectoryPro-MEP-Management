"""Build the Mission 95 action packages from mission95.json and handlers/.

    python actions/build.py [--out actions/dist] [--base-url URL]

mission95.json declares one action library and several environments. Each action names the
environments it belongs to ("environments": a list of keys, or "all"), so an action that several
environments use is declared and coded once. An environment has the Value Types its actions use.

Writes:

    Mission 95(<version>).WFenvirLibX       for Mission Designer: the environments, the action
                                            library and the Value Types
    <environment name>.WFenvirBundleX       for Mission Autopilot, one for each environment: the
                                            environment, its action specifications and their code

`# {{mission95_client}}` in a handler is replaced by common/mission95_client.py, because
Mission Autopilot runs each state's code as one source file. Every action is opaque and has
code for IN_PROGRESS only. The same input gives byte-identical packages.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import uuid
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIMESTAMP = "2026-12-08T00:00:00.000Z"
ZIP_TIME = (2026, 12, 8, 0, 0, 0)
DEFAULT_BASE_URL = "http://host.docker.internal:3010"
TIMEOUT_SECONDS = 30
CLIENT_MARKER = re.compile(r"^# \{\{mission95_client\}\}[ \t]*$", re.M)
STANDARD_INPUTS = (
    {"id": "ErrorOnFail", "default": "false", "description":
        "true: fail the action when the result is not a success, so that a TRY and CATCH can handle it. "
        "false: complete the action and report it in Success and Message"},
)
STANDARD_OUTPUTS = (
    {"id": "Success", "description": "true when the action did what it was asked; false when it could not, "
                                      "for example because an object it refers to was not found"},
    {"id": "Message", "description": "What the action did, or what it did not find"},
)


class BuildError(Exception):
    pass


def oid(*parts: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "https://trajectorypro.io/mission-95/" + "/".join(parts)))


def number_oid(*parts: str) -> str:
    """Parameters and Value Types carry numeric oids in Mission Designer."""
    return str(int(hashlib.sha256("/".join(parts).encode()).hexdigest()[:15], 16) % 10**18).rjust(18, "1")


def load() -> dict:
    spec = json.loads((HERE / "mission95.json").read_text(encoding="utf-8"))
    check(spec)
    return spec


def _keys(spec: dict, action: dict) -> list[str]:
    """The keys of the environments an action belongs to; [] when its declaration is wrong."""
    value = action.get("environments")
    if value == "all":
        return list(spec["environments"])
    if (isinstance(value, list) and value and all(isinstance(k, str) and k in spec["environments"] for k in value)
            and len(set(value)) == len(value)):
        return value
    return []


def environment_actions(spec: dict, key: str) -> list[dict]:
    """The action declarations of one environment, in the order of mission95.json."""
    return [a for a in spec["actions"] if key in _keys(spec, a)]


def environment_value_types(spec: dict, key: str) -> dict[str, dict]:
    """The Value Types the actions of one environment use, in the order of mission95.json."""
    used = {p["type"] for a in environment_actions(spec, key) for p in a["inputs"] + a["outputs"] if p.get("type")}
    return {name: vt for name, vt in spec["value_types"].items() if name in used}


def check(spec: dict) -> None:
    envs = spec.get("environments")
    if not isinstance(envs, dict) or not envs:
        raise BuildError('mission95.json: "environments" must be a map of environment key to name and description')
    wrong = [f"environment {key}: name and description are required" for key, e in envs.items()
             if not (isinstance(e, dict) and all(isinstance(e.get(k), str) and e[k].strip()
                                                 for k in ("name", "description")))]
    if wrong:
        raise BuildError("\n".join(wrong))
    names = [a["name"] for a in spec["actions"]]
    folders = sorted(p.name for p in (HERE / "handlers").iterdir() if p.is_dir())
    problems = [f"duplicate action {n}" for n in set(names) if names.count(n) > 1]
    problems += [f"handlers/{f} has no action in mission95.json" for f in folders if f not in names]
    env_names = [e["name"] for e in spec["environments"].values()]
    problems += [f"duplicate environment name {n}" for n in set(env_names) if env_names.count(n) > 1]
    for a in spec["actions"]:
        if not _keys(spec, a):
            problems.append(f"{a['name']}: environments must be \"all\" or a list, without repeats, of "
                            f"{', '.join(spec['environments'])}, not {json.dumps(a.get('environments'))}")
        if any(p["id"] == "ErrorOnFail" for p in a["inputs"]):
            problems.append(f"{a['name']}: ErrorOnFail is added to every action by the build")
        for p in a["inputs"] + a["outputs"]:
            if p.get("type") and p["type"] not in spec["value_types"]:
                problems.append(f"{a['name']}.{p['id']}: no Value Type {p['type']}")
    problems += [f"environment {key} has no actions" for key in spec["environments"]
                 if not environment_actions(spec, key)]
    used = {p.get("type") for a in spec["actions"] for p in a["inputs"] + a["outputs"]}
    problems += [f"Value Type {name} is used by no action" for name in spec["value_types"] if name not in used]
    if problems:
        raise BuildError("\n".join(problems))


def code(action: str) -> str:
    path = HERE / "handlers" / action / "IN_PROGRESS.py"
    if not path.is_file():
        raise BuildError(f"missing {path.relative_to(HERE)}")
    client = (HERE / "common" / "mission95_client.py").read_text(encoding="utf-8").rstrip() + "\n"
    source, n = CLIENT_MARKER.subn(lambda _m: client, path.read_text(encoding="utf-8"), count=1)
    if n != 1:
        raise BuildError(f"{path.relative_to(HERE)}: no '# {{{{mission95_client}}}}' line")
    try:
        compile(source, str(path), "exec")
    except SyntaxError as e:
        raise BuildError(f"{path.relative_to(HERE)}: {e}") from None
    if not re.search(r"^def execute\(inputs, outputs, props, action_props\):", source, re.M):
        raise BuildError(f"{path.relative_to(HERE)}: no execute(inputs, outputs, props, action_props)")
    return source


def _parameter(spec: dict, action: str, direction: str, p: dict) -> dict:
    if p.get("type"):
        entries = [{"name": e, "value": ""} for e in spec["value_types"][p["type"]]["entries"]]
        description = f"{p.get('description', '')} (Value Type {p['type']})".strip()
    else:
        entries = [{"name": "Value", "value": ""}]
        description = p.get("description", "")
    out = {"id": p["id"], "oid": number_oid(action, direction, p["id"]), "description": description}
    if direction == "in":
        out["default_value"] = p.get("default", "")
        entries[0] = {**entries[0], "value": out["default_value"]} if not p.get("type") else entries[0]
    else:
        out["target"] = p["id"]
    out["entries"] = entries + [{"name": "Description", "value": description}]
    return out


def action_specifications(spec: dict) -> list[dict]:
    out = []
    for a in spec["actions"]:
        outputs = a["outputs"] + [o for o in STANDARD_OUTPUTS if o["id"] not in {x["id"] for x in a["outputs"]}]
        out.append({
            "local_id": a["name"],
            "oid": oid("action", a["name"]),
            "description": a["description"],
            "version": spec["version"],
            "last_modified_date": TIMESTAMP,
            "input_parameter_specifications": [_parameter(spec, a["name"], "in", p)
                                               for p in a["inputs"] + list(STANDARD_INPUTS)],
            "output_parameter_specifications": [_parameter(spec, a["name"], "out", p) for p in outputs],
            "property_specifications": [],
            "action_visibility": "opaque",
        })
    return out


def connection_property(base_url: str) -> dict:
    return {"name": "Mission95", "entries": [
        {"name": "BaseURL", "value": base_url},
        {"name": "ApiKey", "value": ""},
        {"name": "TimeoutSeconds", "value": "15"},
        {"name": "Description", "value":
            "Where the actions reach Mission 95. ApiKey is a Mission 95 API key (Administration > API keys); "
            "leave it blank to use the MISSION95_API_KEY variable of the Mission Autopilot container."},
    ]}


def value_type_specifications(spec: dict, key: str) -> list[dict]:
    return [{"name": name, "oid": number_oid("value-type", name), "description": vt["description"],
             "entries": [{"name": e} for e in vt["entries"]]}
            for name, vt in environment_value_types(spec, key).items()]


def _environment(spec: dict, key: str, base_url: str, actions: list[dict], action_library: str) -> dict:
    """One environment. `actions` are the specifications of every action; it takes its own."""
    own = {a["name"] for a in environment_actions(spec, key)}
    actions = [a for a in actions if a["local_id"] in own]
    return {
        "local_id": spec["environments"][key]["name"],
        "oid": oid("environment", key),
        "description": spec["environments"][key]["description"],
        "version": spec["version"],
        "last_modified_date": TIMESTAMP,
        "state": "Draft",
        "included_actions": [{"action_library": action_library, "action_name": a["local_id"], **a}
                             for a in actions],
        "value_property_specifications": [],
        "action_property_specifications": [connection_property(base_url)],
        "resource_property_specifications": [],
    }


def _json(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def _zip(path: Path, files: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, content.encode("utf-8"))


def build(out_dir: Path, base_url: str = DEFAULT_BASE_URL) -> tuple[Path, dict[str, Path]]:
    """Returns the Designer library package, and the Autopilot bundles by environment key."""
    spec = load()
    actions = action_specifications(spec)
    sources = {a["oid"]: code(a["local_id"]) for a in actions}

    # Mission Designer: an environment library with the environments and their Value Types, plus
    # the one action library they all refer to.
    designer_envs = []
    for key in spec["environments"]:
        env = _environment(spec, key, base_url, actions, spec["action_library"])
        env.update(library_name=spec["library"], library_oid=oid("library"),
                   value_type_specifications=value_type_specifications(spec, key))
        designer_envs.append(env)
    library = {"local_id": spec["library"], "oid": oid("library"), "version": spec["version"],
               "last_modified_date": TIMESTAMP, "environment_specifications": designer_envs}
    action_library = {"local_id": spec["action_library"], "oid": oid("action-library"),
                      "version": spec["version"], "last_modified_date": TIMESTAMP,
                      "action_specifications": actions}
    env_file, act_file = f"{spec['library']}.WFenvir", f"actions/{spec['action_library']}.WFaction"
    lib_path = out_dir / f"{spec['library']}({spec['version']}).WFenvirLibX"
    _zip(lib_path, {
        "manifest.json": _json({
            "packageType": "environment-library", "packageVersion": "1.0", "libraryName": spec["library"],
            "actionLibraries": [spec["action_library"]], "createdAt": TIMESTAMP,
            "files": [{"path": env_file, "type": "environment-library"},
                      {"path": act_file, "type": "action-library"}]}),
        env_file: _json(library),
        act_file: _json(action_library),
    })

    # Mission Autopilot: a bundle for each environment, with its actions and the code by action
    # oid. An action in several environments has the same oid and the same code in each bundle.
    # Autopilot has no action libraries; it names the environment as each action's library.
    timed = [{**a, "timeout_seconds": TIMEOUT_SECONDS} for a in actions]
    bundle_paths = {}
    for key, declared in spec["environments"].items():
        name = declared["name"]
        env = _environment(spec, key, base_url, timed, name)
        bundle = {"local_id": name, "oid": env["oid"], "version": spec["version"],
                  "last_modified_date": TIMESTAMP, "schemaVersion": "4.0",
                  "environment_specifications": [env]}
        included = [a["oid"] for a in env["included_actions"]]
        bundle_paths[key] = out_dir / f"{name}.WFenvirBundleX"
        _zip(bundle_paths[key], {
            "manifest.json": _json({
                "format": "WFenvirBundleX", "format_version": 1, "exported_at": TIMESTAMP,
                "container_version": "3.0.0", "environment_oid": env["oid"],
                "environment_local_id": name, "action_count": len(included),
                "code_file_count": len(included)}),
            f"{name}.WFenvir": _json(bundle),
            **{f"code/{action_oid}/IN_PROGRESS.py": sources[action_oid] for action_oid in included},
        })
    return lib_path, bundle_paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the Mission 95 action packages.")
    ap.add_argument("--out", default=str(HERE / "dist"))
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL,
                    help=f"Mission 95 address written into the environment (default {DEFAULT_BASE_URL})")
    args = ap.parse_args(argv)
    try:
        lib_path, bundle_paths = build(Path(args.out), args.base_url)
        for path in (lib_path, *bundle_paths.values()):
            print(path)
    except BuildError as e:
        print(f"build failed:\n{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
