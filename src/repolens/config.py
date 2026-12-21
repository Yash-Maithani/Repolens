"""Read and validate repolens.yml (SPEC.md section 7c).

Validation is strict on purpose. A misspelled key that is silently ignored
looks exactly like a rule that passes, so everything unexpected is an error.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DEFAULT_NAME = "repolens.yml"
VERSION = 1
CYCLE_LEVELS = ("modules", "packages", "off")


class ConfigError(Exception):
    """The config is wrong. The message is shown to the user, and the CLI exits with 2."""


@dataclass(frozen=True)
class Layer:
    name: str
    modules: tuple[str, ...]  # patterns that are matched against module ids
    may_use: frozenset[str]  # names of the other layers this layer may depend on


@dataclass(frozen=True)
class Config:
    layers: tuple[Layer, ...] = ()
    no_cycles: str = "off"  # one of CYCLE_LEVELS


class _Loader(yaml.SafeLoader):
    """SafeLoader, but a key that appears twice is an error.

    SafeLoader only builds plain values (text, numbers, lists, dicts). The
    full YAML loaders can create any Python object and so run code that is
    hidden in a file, which reading a config must never do.
    """

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        seen: set[str] = set()
        for key_node, _ in node.value:
            if isinstance(key_node, yaml.ScalarNode):
                if key_node.value in seen:
                    raise ConfigError(
                        f"line {key_node.start_mark.line + 1}: '{key_node.value}' appears twice"
                    )
                seen.add(key_node.value)
        return super().construct_mapping(node, deep)


def load_config(path: Path) -> Config:
    """Read a config file. Raises ConfigError with a clear message if anything is wrong."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except OSError as exc:
        raise ConfigError(f"cannot read it: {exc.strerror or type(exc).__name__}") from None
    except UnicodeDecodeError:
        raise ConfigError("it is not valid UTF-8") from None
    return parse_config(text)


def parse_config(text: str) -> Config:
    try:
        # _Loader is a SafeLoader, so this is as safe as yaml.safe_load.
        data = yaml.load(text, Loader=_Loader)
    except yaml.MarkedYAMLError as exc:
        where = f"line {exc.problem_mark.line + 1}: " if exc.problem_mark else ""
        raise ConfigError(f"{where}not valid YAML: {exc.problem}") from None
    except (yaml.YAMLError, RecursionError):
        raise ConfigError("not valid YAML") from None

    top = _mapping(data, "the file", required=("version",), optional=("layers", "no_cycles"))
    version = top["version"]
    if type(version) is not int or version != VERSION:  # `True == 1` in Python
        raise ConfigError(f"version must be {VERSION}")
    return Config(_layers(top.get("layers", {})), _no_cycles(top.get("no_cycles", "off")))


def _no_cycles(value: Any) -> str:
    if value is False:
        return "off"  # YAML reads the bare word off as false
    if not isinstance(value, str) or value not in CYCLE_LEVELS:
        raise ConfigError(f"no_cycles must be one of: {', '.join(CYCLE_LEVELS)}")
    return value


def _layers(value: Any) -> tuple[Layer, ...]:
    if not isinstance(value, dict):
        raise ConfigError("layers must be a mapping of layer names")
    layers: list[Layer] = []
    for name, body in value.items():
        if not isinstance(name, str) or not name:
            # YAML reads bare words such as on, off, yes and no as true or false.
            raise ConfigError(f"layers: the name {name!r} is not text; put it in quotes")
        where = f"layer '{name}'"
        fields = _mapping(body, where, required=("modules",), optional=("may_use",))
        patterns = _texts(fields["modules"], f"{where}: modules")
        if not patterns:
            raise ConfigError(f"{where}: modules must not be empty")
        may_use = _texts(fields.get("may_use", []), f"{where}: may_use")
        for other in may_use:
            if other not in value:
                raise ConfigError(f"{where}: may_use names an unknown layer '{other}'")
        layers.append(Layer(name, tuple(patterns), frozenset(may_use)))
    return tuple(layers)


def _mapping(
    value: Any, where: str, required: tuple[str, ...], optional: tuple[str, ...]
) -> dict[str, Any]:
    """Check that value is a mapping with exactly the keys we know."""
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping with the keys: {', '.join(required + optional)}")
    for key in value:
        if key not in required + optional:
            raise ConfigError(
                f"{where}: unknown key {key!r}; known keys: {', '.join(required + optional)}"
            )
    for key in required:
        if key not in value:
            raise ConfigError(f"{where}: the key '{key}' is missing")
    return value


def _texts(value: Any, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{where} must be a list of texts")
    return value
