import sqlite3

import pytest

from rec_tracing.store import CatalogStore


def test_component_metadata_persists(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()

    component = store.create_item(
        "System guide",
        "component",
        short_name="GUIDE",
        subtype="documentation",
        focus="design",
    )

    reopened = CatalogStore(tmp_path)
    reopened.initialize()
    saved = reopened.get_item(component.id)

    assert saved is not None
    assert saved.short_name == "GUIDE"
    assert saved.subtype == "documentation"
    assert saved.focus == "design"


def test_legacy_components_receive_metadata_defaults(tmp_path):
    database_path = tmp_path / "catalog.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE items (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
                kind TEXT NOT NULL CHECK(kind IN ('component', 'requirement')),
                parent_id TEXT REFERENCES items(id) ON DELETE CASCADE,
                CHECK(kind != 'requirement' OR parent_id IS NOT NULL)
            )
            """
        )
        connection.execute(
            "INSERT INTO items (id, title, kind) VALUES (?, ?, ?)",
            ("legacy-component", "Legacy", "component"),
        )

    store = CatalogStore(tmp_path)
    store.initialize()
    item = store.get_item("legacy-component")

    assert item is not None
    assert item.short_name is None
    assert item.subtype == "software"
    assert item.focus == "requirements"


def test_component_tree_and_markdown_persist(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()

    component = store.create_item("Engine", "component")
    requirement = store.create_item("Fast startup", "requirement", component.id)
    store.save_markdown(requirement.id, "# Startup\n\nLoads quickly.")

    reopened = CatalogStore(tmp_path)
    reopened.initialize()
    tree = reopened.list_tree()

    assert tree[0].title == "Engine"
    assert tree[0].children[0].title == "Fast startup"
    assert tree[0].children[0].subtype is None
    assert reopened.read_markdown(requirement.id) == "# Startup\n\nLoads quickly."


def test_requirement_cannot_be_a_parent(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    component = store.create_item("Engine", "component")
    requirement = store.create_item("Fast startup", "requirement", component.id)

    with pytest.raises(ValueError, match="only be placed under a component"):
        store.create_item("Child", "component", requirement.id)


def test_markdown_size_limit_is_reported(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    component = store.create_item("Engine", "component")

    with pytest.raises(ValueError, match="bytes or smaller"):
        store.save_markdown(component.id, "x" * 1_000_001)


def test_component_rejects_unknown_subtype_or_focus(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()

    with pytest.raises(ValueError, match="software or documentation"):
        store.create_item("Engine", "component", subtype="hardware")

    with pytest.raises(ValueError, match="requirements, design, or code"):
        store.create_item("Engine", "component", focus="tests")
