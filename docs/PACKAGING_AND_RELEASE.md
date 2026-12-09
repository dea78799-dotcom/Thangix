# Packaging and Release Engineering

## Distribution model

Thangix is distributed as a Python package named `thangix-lang`. Its import package
remains `thangix`, and its console command is `thangix`.

- Build backend: PEP 517 with setuptools.
- Runtime requirements: Python 3.10 or newer; no third-party runtime dependencies.
- Version source: `thangix.__version__` (currently `1.4.0`).
- Console entry point: `thangix.cli:main`.
- Included code: the `thangix` Python package only. Tests, examples, and website assets
  are repository resources, not installed package modules.
- Language imports remain restricted to the existing built-in allowlist. Installing
  this Python distribution does not enable external `.thx` modules or a language
  package manager.

The distribution name is a project-local metadata choice. Before publishing to a public
package index, verify name availability, ownership, license, and release policy. This
repository has not published a PyPI release.

## Install from a checkout

From the repository root:

```bash
python -m pip install .
thangix --version
thangix examples/hello.thx
```

For development, an editable installation is available:

```bash
python -m pip install -e .
```

## Build distributions

Install the build frontend and create both artifacts:

```bash
python -m pip install --upgrade build
python -m build --sdist --wheel
```

The output directory is `dist/` and contains:
- A wheel (`.whl`) for normal installation.
- A source distribution (`.tar.gz`) for rebuilding from source.

Install a wheel locally with:

```bash
python -m pip install --no-deps dist/thangix_lang-1.4.0-py3-none-any.whl
```

The exact wheel filename is generated from the distribution metadata and version. Use
the actual filename in `dist/` when the version changes.

## Continuous integration gates

The package job runs after the full existing test matrix succeeds. It:
1. Builds both wheel and source distribution using the PEP 517 frontend.
2. Installs the wheel without adding runtime dependencies.
3. Runs the installed `thangix --version` command from outside the repository.
4. Executes the checked-in hello example using the installed console command.
5. Runs `python -m thangix --version` from outside the repository.

The test workflow is triggered by changes to `pyproject.toml`, the interpreter, tests,
examples, README, or the workflow itself. The package build runs once on Ubuntu with
Python 3.12 after the Python 3.10/3.12 Linux and Python 3.12 Windows test matrix passes.

## Versioning and release procedure

- Keep the package version in `thangix/__init__.py`; do not duplicate a version literal
  in `pyproject.toml`.
- Update `CHANGELOG.md` for user-visible changes.
- Run the complete CI matrix and package smoke test on the exact release commit.
- Review the wheel and source distribution contents before publishing.
- Create a version tag only after the release commit is approved.
- Publishing to PyPI or creating a GitHub Release is a separate, explicitly authorized
  action. No publishing credentials or automated publishing workflow are configured.

## Current limitations

- This phase adds packaging metadata and CI validation; it does not publish a release.
- The project has not selected or declared an open-source license. Do not infer one from
  the repository's public visibility. Resolve the license before public package
  distribution.
- The package name has not been verified for public-index availability.
- No platform-specific native adapter or native compiler is included.
