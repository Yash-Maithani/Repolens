# Security

## Report a vulnerability

Please do not open a public issue. Use GitHub's private form instead: open the [Security tab](https://github.com/Yash-Maithani/Repolens/security) of this repository and choose "Report a vulnerability". Only the maintainer can read it.

Include the RepoLens version (`repolens --version`), what an attacker could do, and the smallest example that shows it.

This project has one maintainer, who works on it in their free time. There is no fixed response time.

## Supported versions

Only the latest release gets security fixes.

## What counts

RepoLens reads source code that may not be trusted, for example from a pull request. These are vulnerabilities:

- RepoLens runs code from the project it reads, or from `repolens.yml`.
- Text from the scanned code runs as a script in the HTML report, or the report loads something from the network.
- An input of the GitHub Action runs as a command.
- RepoLens writes to a file the user did not name.

The HTML report and the JSON contain module names, file paths and import lines on purpose. Share them only with people who may see that code.
