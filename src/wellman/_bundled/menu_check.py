#!/usr/bin/env python3
"""wellmanifest/menu conformance checker.

Validates a `wellmanifest.menu/v1` document and its SVG icon registry.
Read-only; a local PASS grants no execution, review, merge or publication
authority.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "wellmanifest.menu/v1"
ORIENTATIONS = {"horizontal", "vertical"}
ICON_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
PATH_RE = re.compile(r"^/[^\s]*$")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")
HARDCOLOR = re.compile(
    r"""(?:fill|stroke)\s*=\s*["'](?!none\b|currentColor\b|transparent\b|inherit\b)[^"']+["']""",
    re.IGNORECASE,
)
REQUIRED_ITEM = ("id", "path", "labelKey", "icon", "order", "group", "roles")


def finding(findings: list[dict], code: str, message: str, path: object = "config") -> None:
    findings.append({"code": code, "path": str(path), "message": message})


def walk_strings(value, prefix: str = ""):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk_strings(child, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_strings(child, f"{prefix}[{index}]")
    elif isinstance(value, str):
        yield prefix, value


def load_config(path) -> object:
    raw = Path(path).read_text(encoding="utf-8")
    if Path(path).suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as error:
            raise ValueError("PyYAML is required for YAML menu documents") from error
        return yaml.safe_load(raw)
    return json.loads(raw)


def icon_findings(icons_dir, icon_id, findings: list[dict], owner: str) -> None:
    if not isinstance(icon_id, str) or not ICON_ID.fullmatch(icon_id):
        finding(findings, "MENU-ICON-ID", f"{owner} icon id is invalid", owner)
        return
    path = Path(icons_dir) / f"{icon_id}.svg"
    if not path.is_file():
        finding(findings, "MENU-ICON-MISSING", f"{owner} references missing SVG icon '{icon_id}'", path)
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        finding(findings, "MENU-ICON-READ", f"{owner} icon is unreadable: {error}", path)
        return
    if "<svg" not in text.lower():
        finding(findings, "MENU-ICON-SVG", f"{owner} icon is not an SVG document", path)
    if not re.search(r"""viewBox\s*=\s*["']0 0 24 24["']""", text):
        finding(findings, "MENU-ICON-VIEWBOX", f"{owner} icon must declare viewBox=\"0 0 24 24\"", path)
    if "currentColor" not in text:
        finding(findings, "MENU-ICON-COLOR", f"{owner} icon must colour through currentColor", path)
    if HARDCOLOR.search(text):
        finding(findings, "MENU-ICON-HARDCOLOR", f"{owner} icon must not use hard-coded fill/stroke colours", path)
    if EMOJI.search(text):
        finding(findings, "MENU-ICON-EMOJI", f"{owner} icon must not contain emoji", path)


def check_config(config, icons_dir) -> list[dict]:
    findings: list[dict] = []
    if not isinstance(config, dict):
        finding(findings, "MENU-SCHEMA", "menu document must be an object")
        return findings
    if config.get("schema") != SCHEMA:
        finding(findings, "MENU-SCHEMA", f"schema must be {SCHEMA}")
    if config.get("orientation") not in ORIENTATIONS:
        finding(findings, "MENU-ORIENTATION", "orientation must be horizontal or vertical")
    if not isinstance(config.get("labels"), bool):
        finding(findings, "MENU-LABELS", "labels must be a boolean")

    toggle = config.get("toggle")
    if not isinstance(toggle, dict):
        finding(findings, "MENU-TOGGLE", "toggle is required")
    else:
        icon_findings(icons_dir, toggle.get("icon"), findings, "toggle")
        if toggle.get("shortClick") != "orientation":
            finding(findings, "MENU-TOGGLE", "toggle.shortClick must be orientation")
        if toggle.get("longPress") != "labels":
            finding(findings, "MENU-TOGGLE", "toggle.longPress must be labels")
        delay = toggle.get("longPressMs")
        if not isinstance(delay, int) or isinstance(delay, bool) or not 300 <= delay <= 1500:
            finding(findings, "MENU-TOGGLE", "toggle.longPressMs must be an integer in 300..1500")

    items = config.get("items")
    if not isinstance(items, list) or not items:
        finding(findings, "MENU-ITEMS", "items must be a non-empty array")
        items = []
    ids: set[str] = set()
    groups: set[str] = set()
    for index, item in enumerate(items):
        owner = f"items[{index}]"
        if not isinstance(item, dict):
            finding(findings, "MENU-ITEM", f"{owner} must be an object", owner)
            continue
        for field in REQUIRED_ITEM:
            if field not in item:
                finding(findings, "MENU-ITEM-FIELD", f"{owner} is missing '{field}'", owner)
        item_id = item.get("id")
        if not isinstance(item_id, str) or not ICON_ID.fullmatch(item_id):
            finding(findings, "MENU-ITEM-ID", f"{owner} id is invalid", owner)
        elif item_id in ids:
            finding(findings, "MENU-ITEM-ID", f"{owner} id '{item_id}' is duplicated", owner)
        else:
            ids.add(item_id)
        path = item.get("path")
        if not isinstance(path, str) or not PATH_RE.fullmatch(path):
            finding(findings, "MENU-ITEM-PATH", f"{owner} path must start with '/' and contain no whitespace", owner)
        label = item.get("labelKey")
        if not isinstance(label, str) or not label:
            finding(findings, "MENU-ITEM-LABEL", f"{owner} labelKey is required", owner)
        elif EMOJI.search(label):
            finding(findings, "MENU-EMOJI", f"{owner} labelKey must not contain emoji", owner)
        icon_findings(icons_dir, item.get("icon"), findings, owner)
        order = item.get("order")
        if not isinstance(order, int) or isinstance(order, bool):
            finding(findings, "MENU-ITEM-ORDER", f"{owner} order must be an integer", owner)
        group = item.get("group")
        if not isinstance(group, str) or not group:
            finding(findings, "MENU-ITEM-GROUP", f"{owner} group is required", owner)
        else:
            groups.add(group)
        roles = item.get("roles")
        if not isinstance(roles, list) or not roles or not all(isinstance(role, str) and role for role in roles):
            finding(findings, "MENU-ITEM-ROLES", f"{owner} roles must be a non-empty string array", owner)
        if "visible" in item and not isinstance(item["visible"], bool):
            finding(findings, "MENU-ITEM-VISIBLE", f"{owner} visible must be a boolean", owner)
        if "users" in item and (
            not isinstance(item["users"], list) or not all(isinstance(user, str) and user for user in item["users"])
        ):
            finding(findings, "MENU-ITEM-USERS", f"{owner} users must be a string array", owner)

    group_labels = config.get("groupLabels")
    if group_labels is None:
        group_labels = {}
    if not isinstance(group_labels, dict):
        finding(findings, "MENU-GROUPS", "groupLabels must be an object")
        group_labels = {}
    for group, label in group_labels.items():
        if not isinstance(label, str) or not label:
            finding(findings, "MENU-GROUP-LABEL", f"groupLabels.{group} must be a non-empty string")
        elif EMOJI.search(label):
            finding(findings, "MENU-EMOJI", f"groupLabels.{group} must not contain emoji")
    for group in sorted(groups - set(group_labels)):
        finding(findings, "MENU-GROUP-LABEL", f"group '{group}' has no label in groupLabels")

    for section in ("roleOverrides", "userOverrides"):
        overrides = config.get(section)
        if overrides is None:
            continue
        if not isinstance(overrides, dict):
            finding(findings, "MENU-OVERRIDES", f"{section} must be an object")
            continue
        for key, override in overrides.items():
            if not isinstance(override, dict):
                finding(findings, "MENU-OVERRIDES", f"{section}.{key} must be an object")
                continue
            for field in ("hide", "order"):
                values = override.get(field)
                if values is None:
                    continue
                if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
                    finding(findings, "MENU-OVERRIDES", f"{section}.{key}.{field} must be a string array")
                    continue
                unknown = sorted(set(values) - ids)
                if unknown:
                    finding(
                        findings,
                        "MENU-OVERRIDES",
                        f"{section}.{key}.{field} references unknown item ids: {', '.join(unknown)}",
                    )

    for path, value in walk_strings(config):
        if EMOJI.search(value):
            finding(findings, "MENU-EMOJI", "emoji is not allowed in menu strings", path)
    return findings


def self_test() -> None:
    example = load_config(ROOT / "examples/oqlos-menu.json")
    if check_config(example, ROOT / "icons"):
        raise SystemExit("self-test: reference menu is not conformant")

    def emoji(candidate):
        candidate["items"][0]["labelKey"] = "\U0001F4CA"

    def missing_icon(candidate):
        candidate["items"][0]["icon"] = "missing-icon"

    def duplicate(candidate):
        candidate["items"][1]["id"] = candidate["items"][0]["id"]

    def orientation(candidate):
        candidate["orientation"] = "diagonal"

    def toggle(candidate):
        candidate.pop("toggle", None)

    def override(candidate):
        candidate["roleOverrides"]["operator"]["hide"] = ["does-not-exist"]

    def group_label(candidate):
        candidate["groupLabels"].pop("motion", None)

    for name, mutate in (
        ("emoji", emoji),
        ("missing-icon", missing_icon),
        ("duplicate-id", duplicate),
        ("orientation", orientation),
        ("toggle", toggle),
        ("override", override),
        ("group-label", group_label),
    ):
        candidate = copy.deepcopy(example)
        mutate(candidate)
        if not check_config(candidate, ROOT / "icons"):
            raise SystemExit(f"self-test: {name} was accepted")

    with tempfile.TemporaryDirectory() as name:
        icons = Path(name) / "icons"
        shutil.copytree(ROOT / "icons", icons)
        (icons / "status.svg").write_text('<svg viewBox="0 0 24 24" fill="#fff"><path d="M0 0"/></svg>')
        if not check_config(example, icons):
            raise SystemExit("self-test: hard-coded icon colour was accepted")
        (icons / "status.svg").write_text('<svg viewBox="0 0 24 24"><path d="M0 0"/></svg>')
        if not check_config(example, icons):
            raise SystemExit("self-test: icon without currentColor was accepted")
    print("menu self-test: OK")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="menu document (JSON or YAML)")
    parser.add_argument("--icons", default=str(ROOT / "icons"), help="SVG icon registry directory")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            self_test()
            return 0
        if not args.config:
            parser.error("--config is required unless --self-test is used")
        findings = check_config(load_config(args.config), args.icons)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        return 2
    if args.json:
        print(json.dumps({"ok": not findings, "findings": findings}, indent=2))
    elif not findings:
        print("menu: conformant")
    else:
        for entry in findings:
            print(f"{entry['code']}: {entry['path']}: {entry['message']}")
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
