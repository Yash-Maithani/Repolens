# Results on real projects

RepoLens 0.1.0 on seven projects, on 2026-12-22, with Python 3.11.9 on Windows 11. Times are the best of two or three runs and include starting Python. "Edges" are imports, same-package uses and full class names; one import line can give several.

Each project was scanned as it is, tests and examples included. The public ones were cloned with `--depth 1` at the commit shown.

## How the results were checked

- **Correct edges.** 20 local edges per project were picked at random (Python's `random.Random(20261222).sample`, on the edges in the order of the JSON). Each was compared with the source files: the line holds that text, and the target file is the one the import or the class name means. A separate script that uses no RepoLens code did the comparison, and the list was read by hand.
- **Problems.** Every unresolved import and every file with an error was read and explained.
- **Missing edges, Java only.** A second script removed comments and strings, searched each file for the class names of its own and its wildcard-imported packages, and compared that with the edges. It also looked for full class names in the code. All 44 edges that come from a full class name were read by hand and checked by a third script: the line has the name, it is the first such line, the target file declares the class, and there is no second edge to it. All 44 are correct.

20 edges are a small sample. 20 of 20 correct does not prove that every edge is.

## Flask

[pallets/flask](https://github.com/pallets/flask) at `49943b5a94413a530761350f04e896f76e8d620e`

| | |
| --- | --- |
| Scan, report | 0.45 s, 0.47 s |
| Modules | 83 Python |
| Edges | 299 local, 197 stdlib, 179 external, 0 unresolved |
| Files with errors | 0 |
| Observations | 2 (imports whose name is computed at run time) |
| Cycles between modules | 1, with 20 modules |
| Report size | 0.27 MB |
| Sampled edges correct | 20 of 20 |

17 of the external edges are the project's own code: examples and test applications that import themselves by a name that only works after installing them or changing `sys.path`.

## HTTPX

[encode/httpx](https://github.com/encode/httpx) at `e347fb5e93b91f7cf63a575f595f33db8d90fe20`

| | |
| --- | --- |
| Scan, report | 0.43 s, 0.43 s |
| Modules | 60 Python |
| Edges | 124 local, 167 stdlib, 74 external, 0 unresolved |
| Files with errors | 0 |
| Observations | 0 |
| Cycles between modules | 2, with 11 and 6 modules |
| Report size | 0.14 MB |
| Sampled edges correct | 20 of 20 |

1 external edge is the project's own code: `from conftest import TestServer`, which works because of pytest.

## FastAPI

[tiangolo/fastapi](https://github.com/tiangolo/fastapi) at `2d6a88492474311028f2e5d98b7995a6b3b7f114`

| | |
| --- | --- |
| Scan, report | 1.9 s, 2.4 s |
| Modules | 1245 Python |
| Edges | 1957 local, 944 stdlib, 1458 external, 1 unresolved |
| Files with errors | 0 |
| Observations | 171 (imports whose name is computed at run time, nearly all in tests) |
| Cycles between modules | 2, with 9 and 5 modules |
| Report size | 2.0 MB |
| Sampled edges correct | 20 of 20 |

The unresolved import is a real problem in the project: a documentation example imports `fastapi.temp_pydantic_v1_params`, which is not in the repository.

## Django

[django/django](https://github.com/django/django) at `75c356457b9c742933124e6dc2eb7422135c5c30`

| | |
| --- | --- |
| Scan, report | 8.0 s, 8.5 s |
| Modules | 2943 Python |
| Edges | 9330 local, 2794 stdlib, 240 external, 1 unresolved |
| Files with errors | 6 (`SyntaxError`) |
| Observations | 7 (imports whose name is computed at run time) |
| Cycles between modules | 17, the largest with 181 modules |
| Report size | 5.1 MB |
| Sampled edges correct | 20 of 20 |

- The unresolved import is intended: a test file with a relative import that goes above the top package.
- One syntax error is intended: a test file that must not parse. The other five files use syntax from Python 3.12 (`type X = ...` and `class C[T]`). RepoLens ran on 3.11, which cannot read it, so those five files give no edges. Django itself needs Python 3.12.
- 64 external edges are the project's own code. Its tests and scripts run with their own folder on `sys.path`.

## Spring Petclinic

[spring-projects/spring-petclinic](https://github.com/spring-projects/spring-petclinic) at `3be767b4d6ebde5e331302c546d31a3e6884737c`

| | |
| --- | --- |
| Scan, report, check | 0.32 s, 0.35 s, 0.34 s |
| Modules | 50 Java |
| Edges | 91 local (67 of them same-package), 79 stdlib, 365 external, 0 unresolved |
| Files with errors | 0 |
| Observations | 0 |
| Cycles between modules | 0 |
| Violations | 0 |
| Report size | 0.26 MB |
| Sampled edges correct | 20 of 20 |
| Missing edges found | 0 |

Petclinic groups its code by feature, so the rules match class names:

```yaml
version: 1
layers:
  app:
    modules:
      - "org.springframework.samples.petclinic.PetClinicApplication"
      - "org.springframework.samples.petclinic.PetClinicRuntimeHints"
      - "org.springframework.samples.petclinic.system.*Configuration"
    may_use: [web, data, domain]
  web:
    modules:
      - "org.springframework.samples.petclinic.*Controller"
      - "org.springframework.samples.petclinic.owner.PetValidator"
      - "org.springframework.samples.petclinic.owner.PetTypeFormatter"
    may_use: [data, domain]
  data:
    modules: ["org.springframework.samples.petclinic.*Repository"]
    may_use: [domain]
  domain:
    modules:
      - "org.springframework.samples.petclinic.model.BaseEntity"
      - "org.springframework.samples.petclinic.model.NamedEntity"
      - "org.springframework.samples.petclinic.model.Person"
      - "org.springframework.samples.petclinic.owner.Owner"
      - "org.springframework.samples.petclinic.owner.Pet"
      - "org.springframework.samples.petclinic.owner.PetType"
      - "org.springframework.samples.petclinic.owner.Visit"
      - "org.springframework.samples.petclinic.vet.Specialty"
      - "org.springframework.samples.petclinic.vet.Vet"
      - "org.springframework.samples.petclinic.vet.Vets"
no_cycles: packages
```

The image in the README is this report with `--exclude "src/test/*" --exclude "*/package-info.java"`.

## Apache Commons Lang

[apache/commons-lang](https://github.com/apache/commons-lang) at `e5d236f2635b92a973b16da754bef559446bf6e0`

| | |
| --- | --- |
| Scan, report | 1.9 s, 2.0 s |
| Modules | 666 Java |
| Edges | 1939 local (1147 of them same-package, 2 by full name), 2177 stdlib, 2077 external, 0 unresolved |
| Files with errors | 0 (1 before the fix below) |
| Observations | 0 |
| Cycles between modules | 7, the largest with 46 modules |
| Report size | 2.8 MB |
| Sampled edges correct | 20 of 20 |
| Missing edges found | 6 |

The 6 missing edges are builder classes that implement the interface `Builder` of their package and also declare a nested class `Builder`. This is a known limitation.

## A private Spring application (TraceX)

A project of the author of RepoLens. Only totals are shown.

| | |
| --- | --- |
| Scan, report, check | 0.8 s, 0.8 s, 0.8 s |
| Modules | 195 Java |
| Edges | 938 local (71 of them same-package, 42 by full name), 554 stdlib, 1318 external, 0 unresolved |
| Files with errors | 0 |
| Observations | 0 |
| Cycles between modules | 0 |
| Violations | 13: 10 between layers and 3 loops between packages |
| Report size | 0.97 MB |
| Sampled edges correct | 20 of 20 |
| Missing edges found | 0 (42 before the fix below) |

19 of the 42 edges by full name are outside the tests. 2 of them go from a controller to the model, which the rules used here forbid. Before RepoLens read full names, the check found only 8 of the 10 layer violations.

## Bugs found and fixed

| Bug | Found in | Fix |
| --- | --- | --- |
| A Java file with a null character in a string or comment (legal Java) was reported as a `SyntaxError` and gave no edges. | Commons Lang | The null character is replaced with a space before parsing. |
| Modules that are new in Python 3.14 and 3.15, such as `annotationlib`, were classified as `external`. | Django, FastAPI | The frozen stdlib list now covers Python 3.10 to 3.15. |
| Java classes written with their full name, without an import, gave no edge, so a check could pass when it should fail. | TraceX, Commons Lang | They give an edge of kind `qualified`: 42 more edges and 2 more violations in TraceX, 2 more edges in Commons Lang. No other edge changed. |
| `check` said "No new violations." without a word about files it could not read. | Django | It names and counts them: 6 files for Django on Python 3.11. |
| Each file was split into lines again for every import in it. | Django, FastAPI | It is split once. Django went from 31 s to 8 s and FastAPI from 8 s to 2 s, with identical output. |

The dependency map also changed. On the densest maps, swapping neighbouring boxes removes about a quarter of the arrow crossings: from 80 to 61 for the private application, and from 23 to 18 for RepoLens itself. Maps like Petclinic's without tests had none before.

## What remains

- **Project code that relies on `sys.path` counts as external.** 82 edges in the four Python projects, all in tests, examples, documentation tools and scripts.
- **A nested class hides a class of the same name in the package for the whole file.** 6 edges in Commons Lang.
- **Python syntax newer than the Python that runs RepoLens** makes a file give no edges. 5 files in Django. `check` warns about them, and the GitHub Action runs on Python 3.14.
- Dense maps still have many crossings. 61 can be followed, but not at a glance.
