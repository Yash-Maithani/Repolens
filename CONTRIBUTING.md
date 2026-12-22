# Contributing

Bug reports with a small example are the most useful contribution. For a larger change, open an issue first, so nobody writes code that does not fit.

[SPEC.md](SPEC.md) says what RepoLens must do. [PROGRESS.md](PROGRESS.md) lists every decision with its reason.

## Set up

You need Git and Python 3.10 or newer. You do not need a JDK.

Windows (PowerShell):

```powershell
git clone https://github.com/Yash-Maithani/Repolens
cd Repolens
python -m venv .venv
.venv\Scripts\python -m pip install -e . pytest
```

Linux and macOS:

```bash
git clone https://github.com/Yash-Maithani/Repolens
cd Repolens
python3 -m venv .venv
.venv/bin/python -m pip install -e . pytest
```

## Run the tests

```powershell
.venv\Scripts\python -m pytest -q
```

```bash
.venv/bin/python -m pytest -q
```

RepoLens also checks its own architecture. CI runs this too:

```bash
repolens check . --exclude "tests/fixtures/*"
```

CI runs the tests on Windows and Linux with every supported Python version.

If you change the report, one test fails until you write the example again:

```bash
repolens report tests/fixtures/rules_project -o docs/example-report.html
```

## How the code is organised

Everything is in `src/repolens`. [docs/how-it-works.md](docs/how-it-works.md) explains the algorithms with examples.

| Files | Job |
| --- | --- |
| `cli.py` | Commands, options, exit codes |
| `scan.py` | Runs every language and joins the results |
| `scanner.py` | Finds the source files |
| `python/`, `java/` | One folder per language: read a file, then decide what each name points to |
| `model.py`, `graph.py` | The shared data (`Module`, `Edge`) and the search for cycles |
| `config.py`, `rules.py`, `baseline.py` | Rules file, violations, accepted violations |
| `output.py`, `report.py`, `html_report.py`, `layout.py`, `starter.py` | JSON, text and GitHub output, HTML report, map layout, starter file |

`repolens.yml` in this repository says which of these may import which.

## Rules for a change

- The same input must give the same bytes on every machine: sort everything, use `/` in paths, no absolute paths, no times.
- RepoLens never runs or imports the code it reads, and never uses the network.
- Every bug fix comes with a test that fails without it. Write your own small example. Do not copy code from other projects.
- A new dependency needs an issue first. There are three today.
- Never weaken or skip a test to make it pass.

## Add a language

1. Add a folder next to `java/` with an `analyzer.py` that has `analyze(repo_root, exclude) -> ScanResult`. Use `java/analyzer.py` as the model.
2. Split the work as the other languages do: an extractor that only reads a file, and a resolver that decides what a name points to and gives each import one of the four classes `local`, `unresolved`, `stdlib`, `external`, checked in that order.
3. Return the shared `Module` and `Edge` structures. Cycles, rules, baseline and report then work without changes.
4. Add the file search to `scanner.py`, the analyzer to the list in `scan.py`, and the package to `repolens.yml`.
5. Freeze any list of standard library names in a file. Never ask the installed compiler, because the output would differ between machines.
6. Add tests for every form of import, for files with errors, and one small project that runs through the command line.

Open an issue before you start: a new parser is usually a new dependency.
