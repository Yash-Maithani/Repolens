# Changelog

## 0.1.0

First release. The package on PyPI is `repolens-check`, and the command is `repolens`.

- `repolens scan`: modules, imports and import cycles of Python and Java projects, as JSON with the file and line of each import. Finds Java classes that are used without an import, in the same package or written with their full name.
- `repolens init`: writes a starter `repolens.yml` that lists the packages of the project.
- `repolens check`: fails when a dependency breaks the layers in `repolens.yml` or forms a forbidden cycle. Warns about every file it could not read.
- `repolens baseline update`: accepts the current violations, so only new ones fail.
- `repolens report`: one HTML file with violations, cycles, a dependency map and all modules. Works offline and says when files could not be read.
- GitHub Action with annotations on the changed lines and the HTML report.

Known limitations are listed in the README.
