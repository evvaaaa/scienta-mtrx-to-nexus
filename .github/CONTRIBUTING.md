# Contributing to scienta-mtrx-to-nexus

Use [GitHub Issues](https://github.com/evvaaaa/scienta-mtrx-to-nexus/issues) to report bugs or discuss changes. For converter issues, include
the package version, Python version, command, and expected and actual output.
Use synthetic or shareable data when illustrating a problem.

## Developer setup

From a checkout, install [uv](https://docs.astral.sh/uv/) 0.13.5 or newer and run:

```sh
uv sync --locked
uv run pre-commit install
uv run --locked tox -p
```

The default interpreter is Python 3.12. You can also open the checkout in a
[VS Code dev container](https://code.visualstudio.com/docs/devcontainers/containers).

## Checks

- `uv run --locked tox -e pre-commit` checks formatting, lint, secrets and the lockfile.
- `uv run --locked tox -e type-checking` runs mypy and Bandit.
- `uv run --locked tox -e tests` runs pytest with coverage. For a single test, use
  `uv run pytest tests/test_nx_converter.py -k grouped_mean`.
- `uv build` builds the source distribution and wheel.

Add regression tests for changes to parsing or NeXus output. When changing dependencies,
run `uv lock` and include the updated lockfile in your pull request.

## CI and releases

GitHub Actions runs checks on pull requests and pushes to main. Tests cover Python
3.12–3.14. A tag push also creates a GitHub Release with the wheel and source
distribution after checks pass. Use a version tag such as `v1.2.3`; setuptools-scm
derives the package version from Git. The workflow does not publish to PyPI.

## Updating the template

This project uses the [Diamond Light Source Python Copier template](https://github.com/DiamondLightSource/python-copier-template).
From a clean branch, run `uvx copier update`, review the diff, and rerun the checks.
Keep the MIT license, Python minimum, converter commands, and NXxps test dependencies.
