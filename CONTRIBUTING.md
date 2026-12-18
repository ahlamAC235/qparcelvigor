# Contributing to QParcelVigor

Thanks for taking the time. Bug reports, questions, translations and code are
all welcome.

## Reporting a problem

Open an [issue](https://github.com/ahlamAC235/qparcelvigor/issues) with:

- what you ran (command line, or algorithm and parameters in QGIS);
- what you expected and what happened, with the full error message;
- your versions: `parcelvigor --version`, QGIS (*Help › About*), PostgreSQL
  and PostGIS (`SELECT postgis_full_version()`), operating system;
- if the problem is tied to some parcels, the commune code and the parcel
  identifiers. The cadastre is public data, so this is fine to share.

Never paste a connection string with its password, or a `.env` file.

## Proposing a change

For anything bigger than a small fix, open an issue first so we can agree on
the approach before you spend time on it.

1. Fork the repository and create a branch from `main`.
2. Set up the development environment as described in the
   [developer guide](docs/developer_guide.md), including `pre-commit install`.
3. Make your change, with tests. New behaviour needs a test that fails without
   it; a bug fix needs a test that reproduces the bug.
4. Run the checks:

   ```bash
   ruff check . && ruff format --check .
   pytest tests/unit tests/integration
   python scripts/update_translations.py --check
   ```

   and the plugin tests if you touched `plugin/`.
5. Update the documentation and add a line under *Unreleased* in
   [CHANGELOG.md](CHANGELOG.md) if users will notice the change.
6. Open a pull request describing what changed and why. CI must pass.

Commit messages follow `type(scope): summary`, for example
`fix(zonal): ignore parcels outside the raster`. The
[developer guide](docs/developer_guide.md#commit-messages) lists the types and
scopes.

## Translations

The plugin is available in English and French. To improve a translation or add
a language, see
[Update the translations](docs/developer_guide.md#update-the-translations).
Qt Linguist is the most comfortable tool, but any text editor will do.

## Licence

By contributing, you agree that your contribution is licensed under the
GNU General Public License, version 2 or later, like the rest of the project.
New files must start with the `SPDX-License-Identifier: GPL-2.0-or-later`
header.
