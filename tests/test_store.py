import sqlite3

import pytest

from rec_tracing.store import CatalogStore


def create_component(store, title, product_id=None):
    if product_id is None:
        product_id = store.create_product("Product").id
    return store.create_item(title, "component", product_id=product_id)


def test_component_metadata_persists(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Guide")

    component = store.create_item(
        "System guide",
        "component",
        product_id=product.id,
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
        connection.execute(
            "INSERT INTO items (id, title, kind, parent_id) VALUES (?, ?, ?, ?)",
            ("legacy-requirement", "Legacy requirement", "requirement", "legacy-component"),
        )

    store = CatalogStore(tmp_path)
    store.initialize()
    item = store.get_item("legacy-component")
    requirement = store.get_item("legacy-requirement")

    assert item is not None
    assert item.short_name is None
    assert item.subtype == "software"
    assert item.focus == "requirements"
    assert requirement is not None
    assert requirement.product_id == item.product_id
    assert store.list_products()[0].name == "Imported components"


def test_component_tree_and_markdown_persist(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()

    product = store.create_product("Product")
    component = create_component(store, "Engine", product.id)
    requirement = store.create_item("Fast startup", "requirement", component.id)
    store.save_markdown(requirement.id, "# Startup\n\nLoads quickly.")

    reopened = CatalogStore(tmp_path)
    reopened.initialize()
    tree = reopened.list_tree(product.id)

    assert tree[0].title == "Engine"
    assert tree[0].children[0].title == "Fast startup"
    assert tree[0].children[0].subtype is None
    assert reopened.read_markdown(requirement.id) == "# Startup\n\nLoads quickly."


def test_requirement_cannot_be_a_parent(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    component = create_component(store, "Engine")
    requirement = store.create_item("Fast startup", "requirement", component.id)

    with pytest.raises(ValueError, match="only be placed under a component"):
        store.create_item("Child", "component", requirement.id)


def test_markdown_size_limit_is_reported(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    component = create_component(store, "Engine")

    with pytest.raises(ValueError, match="bytes or smaller"):
        store.save_markdown(component.id, "x" * 1_000_001)


def test_component_rejects_unknown_subtype_or_focus(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()

    with pytest.raises(ValueError, match="software or documentation"):
        store.create_item(
            "Engine",
            "component",
            product_id=store.create_product("Product").id,
            subtype="hardware",
        )

    with pytest.raises(ValueError, match="requirements, design, or code"):
        store.create_item(
            "Engine",
            "component",
            product_id=store.create_product("Other product").id,
            focus="tests",
        )


def test_products_isolate_component_trees(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    first_product = store.create_product("First")
    second_product = store.create_product("Second")
    create_component(store, "First component", first_product.id)
    create_component(store, "Second component", second_product.id)

    assert [item.title for item in store.list_tree(first_product.id)] == [
        "First component"
    ]


def test_product_can_be_renamed(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Old name")

    renamed = store.rename_product(product.id, "  New name  ")
    saved = store.get_product(product.id)

    assert renamed.name == "New name"
    assert saved is not None
    assert saved.name == "New name"


def test_deleting_product_removes_its_items_and_documents(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Delete me")
    other_product = store.create_product("Keep me")
    component = create_component(store, "Engine", product.id)
    requirement = store.create_item("Fast startup", "requirement", component.id)
    other_component = create_component(store, "Other engine", other_product.id)
    store.save_markdown(component.id, "Component document")
    store.save_markdown(requirement.id, "Requirement document")
    store.save_markdown(other_component.id, "Keep this document")

    assert store.delete_product(product.id)

    assert store.get_product(product.id) is None
    assert store.get_item(component.id) is None
    assert store.get_item(requirement.id) is None
    assert not (store.documents_dir / f"{component.id}.md").exists()
    assert not (store.documents_dir / f"{requirement.id}.md").exists()
    assert store.read_markdown(other_component.id) == "Keep this document"
    assert not store.delete_product(product.id)


def test_nested_component_cannot_belong_to_another_product(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    first_product = store.create_product("First")
    second_product = store.create_product("Second")
    parent = create_component(store, "Parent", first_product.id)

    with pytest.raises(ValueError, match="parent component's product"):
        store.create_item(
            "Child",
            "component",
            parent_id=parent.id,
            product_id=second_product.id,
        )
