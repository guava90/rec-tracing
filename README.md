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

The first page lists products with their descriptions, truncated in each row to
fit alongside the product name and actions. Use Edit to change a product's name
or description. Select a product to view its full description, top-level
components and documents, and a separate table of their one-level-down
subcomponents. Component rows show the short name, title, and primary focus.
The left navigation pane shows a collapsible component tree: all products on
the product list and the selected product's tree on its pages. The current
component is highlighted, and its path is expanded when opened.
Deleting a component also deletes
its nested components, requirements, and Markdown documents after confirmation.
Requirements are shown in tables on their parent component pages. Components
and requirements are kept within that product. Requirements must be children of components, and
components can be nested beneath other components. Components require a short
name and have a subtype (software, documentation, or container) and a primary
focus (requirements, design, or code). The short text, short name, subtype, and focus
can be changed from the component row's edit dialog on the product page.
Subcomponents can also be moved to another parent component there. Existing
imported components without a short name can be assigned one there.
Each item has a Markdown document that can be edited in the browser.
Existing components from earlier versions are grouped under an "Imported
components" product.
Component pages list requirements assigned directly to that component in tables
grouped by their optional function name, and show direct subcomponents in a
separate table. Use Create item to add either a requirement or a subcomponent.
Requirements under nested components are shown on those components' pages.
Requirement rows include an ID and short
text, allocation, verification method, and result. These fields can be set when
creating a requirement or updated with the row's Edit button. Requirement IDs
use `R-<component short name>-<serial>` (for example `R-API-001`), with the
component title used when it has no short name. Serials are numbered per
component, and the generated ID remains stable if the component short name
changes later. A requirement can trace to one or more other requirements
directly assigned to its owning component or any ancestor component in the same
branch. Requirements in sibling branches and the source requirement itself are
not available as targets. The requirements table shows both its traced-to
targets and the requirements traced to it. Existing traces must be updated
before changing the component hierarchy in a way that would make those links
invalid.

## Tests

```sh
python -m pytest
```

This MVP does not yet connect to code repositories or provide source-code
traceability; those are planned for a later phase.
