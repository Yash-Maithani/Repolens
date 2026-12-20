"""repolens.yml: what is accepted, and a clear error for everything else (SPEC.md section 7c)."""

from __future__ import annotations

from pathlib import Path

import pytest

from repolens.config import Config, ConfigError, Layer, load_config, parse_config


def test_full_config() -> None:
    config = parse_config(
        """
version: 1
layers:
  controller:
    modules: ["app.controller.*", "app.api"]
    may_use: [service]
  service:
    modules: ["app.service.*"]
no_cycles: packages
"""
    )
    assert config == Config(
        layers=(
            Layer("controller", ("app.controller.*", "app.api"), frozenset({"service"})),
            Layer("service", ("app.service.*",), frozenset()),  # no may_use: may use nothing
        ),
        no_cycles="packages",
    )


def test_only_the_version_is_required() -> None:
    assert parse_config("version: 1") == Config(layers=(), no_cycles="off")


@pytest.mark.parametrize("text", ["off", '"off"', "modules", "packages"])
def test_no_cycles_values(text: str) -> None:
    assert parse_config(f"version: 1\nno_cycles: {text}").no_cycles == text.strip('"')


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "the file must be a mapping"),
        ("- a", "the file must be a mapping"),
        ("layers: {}", "'version' is missing"),
        ("version: 2", "version must be 1"),
        ("version: true", "version must be 1"),
        ("version: 1\nlayer: {}", "unknown key 'layer'"),
        ("version: 1\nversion: 1", "line 2: 'version' appears twice"),
        ("version: 1\nno_cycles: yes", "no_cycles must be one of"),
        ("version: 1\nno_cycles: [a]", "no_cycles must be one of"),
        ("version: 1\nlayers: [a]", "layers must be a mapping"),
        ("version: 1\nlayers: {no: {modules: [a]}}", "put it in quotes"),
        ("version: 1\nlayers: {a: }", "layer 'a' must be a mapping"),
        ("version: 1\nlayers: {a: {}}", "'modules' is missing"),
        ("version: 1\nlayers: {a: {modules: []}}", "modules must not be empty"),
        ("version: 1\nlayers: {a: {modules: x}}", "modules must be a list of texts"),
        ("version: 1\nlayers: {a: {modules: [1]}}", "modules must be a list of texts"),
        ("version: 1\nlayers: {a: {modules: [x], may_uses: []}}", "unknown key 'may_uses'"),
        ("version: 1\nlayers: {a: {modules: [x], may_use: [b]}}", "unknown layer 'b'"),
        ("version: 1\nlayers: {a: {modules: [x]}, a: {modules: [y]}}", "'a' appears twice"),
        ("version: [", "line 1: not valid YAML"),
        ("version: \x01", "not valid YAML"),
        ("[" * 3000, "not valid YAML"),
    ],
)
def test_mistakes_give_a_clear_error(text: str, message: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        parse_config(text)
    assert message in str(excinfo.value)


def test_a_config_can_never_run_code(tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    text = f"version: !!python/object/apply:pathlib.Path.touch [!!python/object/apply:pathlib.Path ['{marker.as_posix()}']]"
    with pytest.raises(ConfigError):
        parse_config(text)
    assert not marker.exists()


def test_unreadable_files(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read it"):
        load_config(tmp_path / "missing.yml")
    bad = tmp_path / "bad.yml"
    bad.write_bytes(b"version: 1 # caf\xe9")
    with pytest.raises(ConfigError, match="not valid UTF-8"):
        load_config(bad)
