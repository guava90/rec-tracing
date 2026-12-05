import pytest

from rec_tracing.store import CatalogStore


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
