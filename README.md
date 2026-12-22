# RepoLens

[![test](https://github.com/Yash-Maithani/Repolens/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/Yash-Maithani/Repolens/actions/workflows/test.yml)

RepoLens is a command-line tool for Python and Java developers that shows how the modules of a project depend on each other, and fails the build when a change breaks the layers you defined or adds an import cycle.

It reads source code only. It does not run or compile your project, needs no JDK, and sends nothing over the network.

![RepoLens report of Spring Petclinic: a summary, no violations, and a map with the rows app, web, data and domain](https://raw.githubusercontent.com/Yash-Maithani/Repolens/main/docs/images/petclinic-report.png)

The report of [Spring Petclinic](https://github.com/spring-projects/spring-petclinic), without its tests. The rows are the layers from its rules file.

## Quick start

You need Python 3.10 or newer. RepoLens is not on PyPI yet, so install it from GitHub:

```bash
pip install git+https://github.com/Yash-Maithani/Repolens
```

Then, in the folder of your project:

```bash
repolens init .                    # write a starter repolens.yml with your packages
repolens scan . -o graph.json      # every import with its file and line, as JSON
repolens check .                   # exit code 1 if a rule is broken
repolens report . -o report.html   # one HTML file that works offline
```

The starter file only forbids loops between packages. Remove the `#` in front of the layers you want to check, and say which layer may use which.

## Rules

A Spring application with controllers, services and repositories:

```yaml
version: 1
layers:
  controller:
    modules: ["com.example.shop.controller.*"]
    may_use: [service, model]
  service:
    modules: ["com.example.shop.service.*"]
    may_use: [repository, model]
  repository:
    modules: ["com.example.shop.repository.*"]
    may_use: [model]
  model:
    modules: ["com.example.shop.model.*"]
no_cycles: packages
```

If your packages are features (`owner`, `vet`) and not layers, match class names instead: `modules: ["com.example.shop.*Controller"]`.

A Python package:

```yaml
version: 1
layers:
  cli:
    modules: ["mypackage.cli"]
    may_use: [core, storage]
  core:
    modules: ["mypackage.core.*"]
    may_use: [storage]
  storage:
    modules: ["mypackage.storage.*"]
no_cycles: modules
```

A broken rule names the line:

```text
$ repolens check .
app/controller/web.py:1: layers: app.controller.web (controller) -> app.repository.orders (repository)
1 new violation.
```

An existing project often breaks its own rules already. `repolens baseline update .` accepts what is there today, and from then on only new violations fail.

[docs/usage.md](https://github.com/Yash-Maithani/Repolens/blob/main/docs/usage.md) describes every command, the JSON, the baseline and the report.

## GitHub Action

New violations show on their line in the pull request. The HTML report is kept as a download on the run, also when the check fails.

```yaml
name: architecture
on: [push, pull_request]
jobs:
  repolens:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Yash-Maithani/Repolens@v0.1.0
        with:
          report: repolens-report.html
      - uses: actions/upload-artifact@v4
        if: ${{ !cancelled() }}
        with:
          name: repolens-report
          path: repolens-report.html
```

## Other tools

These are older and more complete for their language. RepoLens is for you if you want one small tool and one rules file for Python and Java, without writing tests.

| Tool | What it does | Pick it when |
| --- | --- | --- |
| [import-linter](https://import-linter.readthedocs.io/) | Checks contracts on the imports between Python modules. It has [several contract types](https://import-linter.readthedocs.io/en/stable/contract_types/), such as layers, forbidden and independence, custom ones in Python, and a browser interface to explore a package. | Your project is Python only and you need more kinds of rules than layers and cycles. |
| [ArchUnit](https://www.archunit.org/userguide/html/000_Index.html) | A Java library. You write rules as Java code in your unit tests, and it checks the compiled bytecode. It covers layers, cycles, annotations, naming and more, and can [freeze existing violations](https://www.archunit.org/userguide/html/000_Index.html#_freezing_arch_rules). | Your project is Java, you want rules in your test suite, or you need rules beyond dependencies. Bytecode also shows dependencies that the source never names, which RepoLens misses. |
| [dependency-cruiser](https://github.com/sverweij/dependency-cruiser) | Validates and draws the dependencies of JavaScript, TypeScript, LiveScript and CoffeeScript projects with your own rules. It can [ignore known violations](https://github.com/sverweij/dependency-cruiser/blob/main/doc/cli.md#--ignore-known-ignore-known-violations). | Your project is JavaScript or TypeScript. RepoLens does not read those. |
| RepoLens | Checks layers and cycles in Python and Java source code from one YAML file, with a baseline, a GitHub Action and an HTML report. | You have Python, Java or both in one repository, and layers and cycles are the rules you need. |

## Tested on real projects

RepoLens was run on Flask, HTTPX, FastAPI, Django, Spring Petclinic, Apache Commons Lang and one private Spring application. [docs/real-world-results.md](https://github.com/Yash-Maithani/Repolens/blob/main/docs/real-world-results.md) has the numbers, the bugs this found, and what RepoLens still gets wrong.

## Known limitations

- Only static imports count. `importlib.import_module("x")` is listed, but never breaks a rule. Other ways to load code, such as Spring wiring by name, are not seen.
- **Java classes written with their full name in the code** (`com.shop.Order o;`, without an import) are not found. A forbidden dependency written that way passes the check.
- Java: a dependency that the source never names, such as the type in the middle of `a.b().c()`, is not found.
- Java: if a file declares a nested class, that name never points to a class of the same name in its package, not even in a place where Java would find the other one.
- Python code is read with the Python that runs RepoLens. A file with newer syntax is listed as a `SyntaxError` and gives no dependencies, so run RepoLens with a Python version at least as new as the one your project uses. The line of a syntax error can also differ between versions.
- Python imports that only work because a tool or script changes `sys.path`, such as `from helpers import x` inside `tests/`, show as `external`.
- Two pieces of Java syntax give a `SyntaxError`, and that file gives no dependencies: `import module ...;` (Java 25) and record patterns with a dotted name, `case Shape.Circle(var r)` (Java 21).

## Roadmap

Not promised, and in no fixed order:

- Java classes written with their full name.
- A setting for extra Python source roots, for tests and scripts.
- Publishing on PyPI.

RepoLens will stay without AI, without a cloud service or account, and will never run your code.

## Contributing

See [CONTRIBUTING.md](https://github.com/Yash-Maithani/Repolens/blob/main/CONTRIBUTING.md). Report security problems as described in [SECURITY.md](https://github.com/Yash-Maithani/Repolens/blob/main/SECURITY.md).

## License

MIT. See [LICENSE](https://github.com/Yash-Maithani/Repolens/blob/main/LICENSE).
