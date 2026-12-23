"""Validate Marketplace packaging, manifest, and translations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "custom_components" / "iaqualink" / "manifest.json"
HACS_PATH = ROOT / "hacs.json"
STRINGS_PATH = ROOT / "custom_components" / "iaqualink" / "strings.json"
TRANSLATIONS_PATH = (
    ROOT / "custom_components" / "iaqualink" / "translations" / "en.json"
)


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _walk_strings(value: Any, path: str = "$") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            found.extend(_walk_strings(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_walk_strings(child, f"{path}[{index}]"))
    elif isinstance(value, str):
        found.append((path, value))
    return found


def test_manifest_required_fields() -> None:
    """manifest.json has custom-component fields and 0.8.0 pins."""
    manifest = _load(MANIFEST_PATH)
    assert manifest["domain"] == "iaqualink"
    assert manifest["name"] == "Jandy iAquaLink"
    assert manifest["version"] == "0.8.0-custom.1"
    assert manifest["documentation"] == "https://github.com/chayelheinsen/ha-iaqualink-tcx"
    assert (
        manifest["issue_tracker"]
        == "https://github.com/chayelheinsen/ha-iaqualink-tcx/issues"
    )
    assert manifest["requirements"] == ["iaqualink==0.8.0", "h2==4.4.1"]
    assert manifest["config_flow"] is True
    assert manifest["codeowners"]


def test_hacs_json() -> None:
    """hacs.json is valid Marketplace metadata."""
    hacs = _load(HACS_PATH)
    assert hacs["name"] == "iAquaLink (TCX / 0.8.0)"
    assert hacs["render_readme"] is True
    assert hacs["homeassistant"] == "2026.12.0"


def test_translations_are_resolved_english() -> None:
    """translations/en.json is valid JSON with no unresolved key references."""
    translations = _load(TRANSLATIONS_PATH)
    strings = _load(STRINGS_PATH)
    unresolved = [
        (path, text)
        for path, text in _walk_strings(translations)
        if "[%key:" in text
    ]
    assert unresolved == []
    assert translations["config"]["step"]["user"]["title"] == "Connect to iAquaLink"
    assert translations["config"]["error"]["cannot_connect"] == "Failed to connect"
    assert translations["config"]["error"]["invalid_auth"] == "Invalid authentication"
    assert (
        translations["config"]["abort"]["already_configured"]
        == "Account is already configured"
    )
    assert (
        translations["config"]["step"]["user"]["data"]["username"]
        == strings["config"]["step"]["user"]["data"]["username"].replace(
            "[%key:common::config_flow::data::username%]", "Username"
        )
        or translations["config"]["step"]["user"]["data"]["username"] == "Username"
    )
    assert translations["config"]["step"]["reauth_confirm"]["data_description"][
        "username"
    ] == strings["config"]["step"]["user"]["data_description"]["username"]
