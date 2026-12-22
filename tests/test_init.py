"""`repolens init` and `repolens --version` (SPEC.md sections 4 and 7f)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import write_files
from repolens import __version__, cli
from repolens.config import Config, parse_config
from repolens.model import Module
from repolens.starter import starter_config, top_packages

SHOP = {
    "src/main/java/com/shop/App.java": "package com.shop;\nclass App {}\n",
    "src/main/java/com/shop/web/Page.java": "package com.shop.web;\nclass Page {}\n",
    "src/main/java/com/shop/data/Store.java": "package com.shop.data;\nclass Store {}\n",
}


def uncomment_layers(text: str) -> Config:
    """What the user gets after removing the "# " in front of the layers."""
    head, layers = text.split("# layers:\n")
    lines = [line[2:] if line.startswith("#  ") else line for line in layers.split("\n")]
    return parse_config(head + "layers:\n" + "\n".join(lines))


def java(*ids: str) -> list[Module]:
    return [Module(i, "java", i.replace(".", "/") + ".java") for i in ids]


def test_init_writes_a_file_that_works_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(tmp_path, SHOP)
    assert cli.main(["init", str(tmp_path)]) == 0
    data = (tmp_path / "repolens.yml").read_bytes()
    assert b"\r" not in data
    text = data.decode("utf-8")
    assert (
        "# layers:\n"
        "#   data:\n"
        '#     modules: ["com.shop.data.*"]\n'
        "#     may_use: []\n"
        "#   web:\n"
        '#     modules: ["com.shop.web.*"]\n'
        "#     may_use: []\n"
    ) in text
    assert parse_config(text) == Config(no_cycles="packages")
    assert cli.main(["check", str(tmp_path)]) == 0


def test_uncommented_layers_are_valid(tmp_path: Path) -> None:
    write_files(tmp_path, SHOP)
    assert cli.main(["init", str(tmp_path)]) == 0
    config = uncomment_layers((tmp_path / "repolens.yml").read_text(encoding="utf-8"))
    assert [(layer.name, layer.modules) for layer in config.layers] == [
        ("data", ("com.shop.data.*",)),
        ("web", ("com.shop.web.*",)),
    ]


def test_init_never_overwrites(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_files(tmp_path, SHOP | {"repolens.yml": "mine"})
    assert cli.main(["init", str(tmp_path)]) == 2
    assert "already exists" in capsys.readouterr().err
    assert (tmp_path / "repolens.yml").read_bytes() == b"mine"


def test_init_is_deterministic_and_honours_exclude(tmp_path: Path) -> None:
    write_files(tmp_path, {"app/a.py": "", "lib/b.py": "", "tests/test_a.py": ""})
    texts = []
    for _ in range(2):
        assert cli.main(["init", str(tmp_path), "--exclude", "tests/*"]) == 0
        texts.append((tmp_path / "repolens.yml").read_bytes())
        (tmp_path / "repolens.yml").unlink()
    assert texts[0] == texts[1]
    assert b"app.*" in texts[0] and b"tests.*" not in texts[0]


def test_init_without_source_files_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["init", str(tmp_path)]) == 2
    assert "no Python or Java files" in capsys.readouterr().err
    assert not (tmp_path / "repolens.yml").exists()


def test_top_packages_skip_the_shared_part() -> None:
    assert top_packages(java("com.a.x.One", "com.a.x.y.Two", "com.a.z.Three", "com.a.Main")) == [
        "com.a.x",
        "com.a.z",
    ]
    assert top_packages(java("com.a.One", "com.a.Two")) == ["com.a"]
    assert top_packages(java("Main")) == []
    package = Module("app", "python", "app/__init__.py")
    assert top_packages([package, Module("app.web.page", "python", "app/web/page.py")]) == ["app.web"]


def test_unusual_names_stay_valid_yaml() -> None:
    modules = [
        Module(f"{name}.m", "python", f"{name}/m.py")
        for name in ["on", "my-scripts", "2024", "a[1]", 'q"uote', "日本", "a: b"]
    ]
    config = uncomment_layers(starter_config(modules))
    assert {layer.name for layer in config.layers} == {m.id[:-2] for m in modules}


def test_the_same_last_name_twice_gives_two_layers() -> None:
    modules = java("com.a.api.One", "com.b.One") + [
        Module("api.m", "python", "api/m.py"),
        Module("web.m", "python", "web/m.py"),
    ]
    text = starter_config(modules + java("com.c.One"))
    assert len(uncomment_layers(text).layers) == 5
    # Two packages with the same last part: the second gets its full name.
    both = [Module("api.m", "python", "api/m.py"), Module("z.m", "python", "z/m.py")]
    both += java("com.api.One", "com.x.One")
    assert {layer.name for layer in uncomment_layers(starter_config(both)).layers} == {
        "api", "com.api", "x", "z"
    }


def test_version_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        cli.main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out == f"repolens {__version__}\n"
