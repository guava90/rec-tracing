# Requirement Tracing

A local-first tool for organizing software components and requirements in a
tree, with Markdown documentation attached to each item.

## Run locally

Requires Python 3.10 or newer and Firefox.

```sh
./launch.sh
```

The launcher creates or updates the local `.venv`, starts the app on
<http://127.0.0.1:8000>, and opens Firefox with a dedicated profile, separate
from your regular Firefox profile. The profile persists between launches and
does not inherit your regular profile's extensions or their tabs. Close the
app's Firefox instance to stop the server; the profile and its settings are
kept. Firefox system-level extensions may still be present. The server binds
to the local machine only, accepts local hostnames, and rejects cross-origin
form submissions.

Set `REC_TRACING_PORT` to choose another port, or set `REC_TRACING_HEADLESS=1`
to launch Firefox without a window. The `PYTHON` and `FIREFOX_BIN`
environment variables can select alternate executable commands. By default,
the Firefox profile is stored at
`${XDG_CONFIG_HOME:-~/.config}/rec-tracing/firefox-profile`; set
`REC_TRACING_FIREFOX_PROFILE_DIR` to use a different profile directory.

## Data

The default data directory is `~/.local/share/rec-tracing`. It contains the
SQLite catalog and one Markdown file per component or requirement. Set
`REC_TRACING_DATA_DIR` to use another directory. Back up this directory to
preserve the catalog and its documents.

The first page lists products. Select a product to view and manage its component
tree or rename it; components and requirements are kept within that product.
Requirements must be children of components, and components can be nested
beneath other components. Components have an optional short name, a subtype
(software or documentation), and a primary focus (requirements, design, or
code). These details can be changed from the component page. Each item has a
Markdown document that can be edited in the browser. Existing components from
earlier versions are grouped under an "Imported components" product.

## Tests

```sh
python -m pytest
```

This MVP does not yet connect to code repositories or provide source-code
traceability; those are planned for a later phase.
