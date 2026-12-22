# Changelog

## 0.1.0

First release.

- `repolens scan`: modules, imports and import cycles of Python and Java projects, as JSON with the file and line of each import. Finds Java classes of the same package that are used without an import.
- `repolens init`: writes a starter `repolens.yml` that lists the packages of the project.
- `repolens check`: fails when a dependency breaks the layers in `repolens.yml` or forms a forbidden cycle.
- `repolens baseline update`: accepts the current violations, so only new ones fail.
- `repolens report`: one HTML file with violations, cycles, a dependency map and all modules. Works offline.
- GitHub Action with annotations on the changed lines and the HTML report.

Known limitations are listed in the README.
