import sqlite3

import pytest

from rec_tracing.store import CatalogStore


def create_component(store, title, product_id=None):
    if product_id is None:
        product_id = store.create_product("Product").id
    return store.create_item(
        title,
        "component",
        product_id=product_id,
        short_name=title[:32].upper(),
    )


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


def test_components_require_short_names_on_create_and_update(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")

    with pytest.raises(ValueError, match="Enter a short name"):
        store.create_item("Unnamed", "component", product_id=product.id)
    with pytest.raises(ValueError, match="Enter a short name"):
        store.create_item("Blank", "component", product_id=product.id, short_name=" ")

    component = create_component(store, "Named", product.id)
    with pytest.raises(ValueError, match="Enter a short name"):
        store.update_component_details(component.id, "", "software", "requirements")
    assert store.get_item(component.id).short_name == "NAMED"


def test_component_parent_can_be_changed_without_creating_cycles(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    first_parent = create_component(store, "First parent", product.id)
    second_parent = create_component(store, "Second parent", product.id)
    child = store.create_item(
        "Child",
        "component",
        parent_id=first_parent.id,
        product_id=product.id,
        short_name="CHILD",
    )
    grandchild = store.create_item(
        "Grandchild",
        "component",
        parent_id=child.id,
        product_id=product.id,
        short_name="GRANDCHILD",
    )

    moved = store.update_component_details(
        child.id,
        "CHILD",
        "software",
        "requirements",
        parent_id=second_parent.id,
    )

    assert moved.parent_id == second_parent.id
    with pytest.raises(ValueError, match="descendants"):
        store.update_component_details(
            second_parent.id,
            second_parent.short_name,
            "software",
            "requirements",
            parent_id=grandchild.id,
        )
    with pytest.raises(ValueError, match="own parent"):
        store.update_component_details(
            child.id,
            "CHILD",
            "software",
            "requirements",
            parent_id=child.id,
        )

    promoted = store.update_component_details(
        child.id,
        "CHILD",
        "software",
        "requirements",
        parent_id=None,
    )
    assert promoted.parent_id is None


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
    assert item.function_name is None
    assert requirement is not None
    assert requirement.product_id == item.product_id
    assert requirement.requirement_serial == 1
    assert requirement.requirement_identifier == "R-LEGACY-001"
    assert requirement.allocated_to is None
    assert requirement.verification_method is None
    assert requirement.result is None
    assert store.list_products()[0].name == "Imported components"


def test_existing_subtype_constraint_migrates_to_allow_containers(tmp_path):
    database_path = tmp_path / "catalog.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE products (id TEXT PRIMARY KEY, name TEXT NOT NULL)"
        )
        connection.execute(
            """
            CREATE TABLE items (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
                kind TEXT NOT NULL CHECK(kind IN ('component', 'requirement')),
                parent_id TEXT REFERENCES items(id) ON DELETE CASCADE,
                short_name TEXT,
                subtype TEXT CHECK(
                    subtype IS NULL OR subtype IN ('software', 'documentation')
                ),
                focus TEXT CHECK(
                    focus IS NULL OR focus IN ('requirements', 'design', 'code')
                ),
                CHECK(kind != 'requirement' OR parent_id IS NOT NULL)
            )
            """
        )
        connection.execute(
            "INSERT INTO products (id, name) VALUES ('product', 'Product')"
        )
        connection.execute(
            "INSERT INTO items (id, title, kind, short_name, subtype, focus) "
            "VALUES ('root', 'Root', 'component', 'ROOT', 'software', 'requirements')"
        )
        connection.execute(
            "INSERT INTO items (id, title, kind, parent_id) "
            "VALUES ('requirement', 'Existing requirement', 'requirement', 'root')"
        )

    store = CatalogStore(tmp_path)
    store.initialize()
    root = store.get_item("root")
    requirement = store.get_item("requirement")
    assert root is not None
    assert requirement is not None
    container = store.create_item(
        "Container",
        "component",
        parent_id="root",
        short_name="CONTAINER",
        subtype="container",
        product_id=root.product_id,
    )
    reopened = CatalogStore(tmp_path)
    reopened.initialize()
    persisted_container = reopened.get_item(container.id)

    with sqlite3.connect(database_path) as connection:
        foreign_key_violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
        schema = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'items'"
        ).fetchone()[0]

    assert root.subtype == "software"
    assert requirement.requirement_identifier == "R-ROOT-001"
    assert container.subtype == "container"
    assert persisted_container is not None
    assert persisted_container.subtype == "container"
    assert "'container'" in schema
    assert foreign_key_violations == []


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


def test_component_lists_only_direct_requirements_by_function(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    component = create_component(store, "Platform", product.id)
    nested_component = store.create_item(
        "Identity",
        "component",
        short_name="IDENTITY",
        parent_id=component.id,
        product_id=product.id,
    )
    authentication_requirement = store.create_item(
        "Sign in",
        "requirement",
        parent_id=nested_component.id,
        product_id=product.id,
        function_name=" Authentication ",
        allocated_to=" QA ",
        verification_method=" integration test ",
        result=" pass ",
    )
    storage_requirement = store.create_item(
        "Persist profile",
        "requirement",
        parent_id=component.id,
        product_id=product.id,
        function_name="Storage",
    )
    unassigned_requirement = store.create_item(
        "Show help",
        "requirement",
        parent_id=component.id,
        product_id=product.id,
    )

    requirements = store.list_component_requirements(component.id)
    nested_requirements = store.list_component_requirements(nested_component.id)

    assert [requirement.id for requirement in requirements] == [
        storage_requirement.id,
        unassigned_requirement.id,
    ]
    assert [requirement.function_name for requirement in requirements] == [
        "Storage",
        None,
    ]
    assert [requirement.requirement_identifier for requirement in requirements] == [
        "R-PLATFORM-001",
        "R-PLATFORM-002",
    ]
    assert [requirement.id for requirement in nested_requirements] == [
        authentication_requirement.id
    ]
    assert nested_requirements[0].requirement_identifier == "R-IDENTITY-001"
    assert authentication_requirement.allocated_to == "QA"
    assert authentication_requirement.verification_method == "integration test"
    assert authentication_requirement.result == "pass"


def test_requirement_details_can_be_changed_or_cleared(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    component = create_component(store, "Engine")
    requirement = store.create_item("Fast startup", "requirement", component.id)

    updated = store.update_requirement_details(
        requirement.id,
        "Startup",
        "Engineering",
        "Manual review",
        "Pending",
    )
    cleared = store.update_requirement_details(requirement.id, " ", " ", " ", " ")

    assert updated.function_name == "Startup"
    assert updated.allocated_to == "Engineering"
    assert updated.verification_method == "Manual review"
    assert updated.result == "Pending"
    assert cleared.function_name is None
    assert cleared.allocated_to is None
    assert cleared.verification_method is None
    assert cleared.result is None
    with pytest.raises(
        ValueError, match="Function names must be 100 characters or fewer"
    ):
        store.update_requirement_details(requirement.id, "f" * 101, None, None, None)


def test_requirement_traces_include_ancestor_branch_but_not_siblings(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    root_component = store.create_item(
        "Root component",
        "component",
        product_id=product.id,
        short_name="ROOT",
        subtype="software",
        focus="code",
    )
    root_target = store.create_item(
        "Root target", "requirement", parent_id=root_component.id
    )
    middle_component = store.create_item(
        "Middle component",
        "component",
        parent_id=root_component.id,
        product_id=product.id,
        short_name="MIDDLE",
        subtype="documentation",
        focus="design",
    )
    middle_target = store.create_item(
        "Middle target", "requirement", parent_id=middle_component.id
    )
    source_component = store.create_item(
        "Implementation",
        "component",
        parent_id=middle_component.id,
        product_id=product.id,
        short_name="IMPL",
    )
    owner_target = store.create_item(
        "Owner target", "requirement", parent_id=source_component.id
    )
    source = store.create_item(
        "Implement behavior", "requirement", parent_id=source_component.id
    )
    sibling_component = store.create_item(
        "Sibling implementation",
        "component",
        parent_id=middle_component.id,
        product_id=product.id,
        short_name="SIBLING",
    )
    sibling_target = store.create_item(
        "Sibling target", "requirement", parent_id=sibling_component.id
    )

    traceable = store.list_traceable_requirements(source_component.id)
    updated = store.update_requirement_details(
        source.id,
        None,
        None,
        None,
        None,
        [middle_target.id, root_target.id, owner_target.id, owner_target.id],
    )
    saved_traces = CatalogStore(tmp_path).list_requirement_traces(source.id)

    assert {requirement.id for requirement in traceable} == {
        root_target.id,
        middle_target.id,
        owner_target.id,
        source.id,
    }
    assert updated.id == source.id
    assert {requirement.id for requirement in saved_traces} == {
        root_target.id,
        middle_target.id,
        owner_target.id,
    }
    assert [
        item.id for item in store.list_requirements_tracing_to(root_target.id)
    ] == [source.id]
    assert [
        item.id for item in store.list_requirements_tracing_to(middle_target.id)
    ] == [source.id]
    assert [
        item.id for item in store.list_requirements_tracing_to(owner_target.id)
    ] == [source.id]
    assert store.list_requirements_tracing_to(sibling_target.id) == []
    with pytest.raises(ValueError, match="same component branch"):
        store.update_requirement_details(
            source.id, None, None, None, None, [sibling_target.id]
        )
    with pytest.raises(ValueError, match="same component branch"):
        store.update_requirement_details(source.id, None, None, None, None, [source.id])


def test_requirement_traces_include_targets_above_empty_intermediate_component(
    tmp_path,
):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    root_component = store.create_item(
        "Root component",
        "component",
        product_id=product.id,
        short_name="ROOT",
        subtype="software",
        focus="code",
    )
    ancestor_target = store.create_item(
        "Ancestor target", "requirement", parent_id=root_component.id
    )
    middle_component = store.create_item(
        "Empty documentation",
        "component",
        parent_id=root_component.id,
        product_id=product.id,
        short_name="EMPTY",
        subtype="documentation",
        focus="requirements",
    )
    source_component = store.create_item(
        "Implementation",
        "component",
        parent_id=middle_component.id,
        product_id=product.id,
        short_name="IMPL",
    )
    source = store.create_item(
        "Implement behavior", "requirement", parent_id=source_component.id
    )

    assert {
        item.id for item in store.list_traceable_requirements(source_component.id)
    } == {ancestor_target.id, source.id}
    updated = store.update_requirement_details(
        source.id, None, None, None, None, [ancestor_target.id]
    )
    assert updated.id == source.id


def test_requirement_cannot_trace_to_itself(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    documentation = store.create_item(
        "Documentation",
        "component",
        product_id=product.id,
        short_name="DOC",
        subtype="documentation",
        focus="requirements",
    )
    source = store.create_item("Source", "requirement", parent_id=documentation.id)
    target = store.create_item("Target", "requirement", parent_id=documentation.id)

    assert {item.id for item in store.list_traceable_requirements(documentation.id)} == {
        source.id,
        target.id,
    }
    with pytest.raises(ValueError, match="same component branch"):
        store.update_requirement_details(
            source.id, None, None, None, None, [source.id]
        )


def test_component_changes_cannot_invalidate_existing_requirement_traces(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    documentation = store.create_item(
        "Documentation",
        "component",
        product_id=product.id,
        short_name="DOC",
        subtype="documentation",
        focus="requirements",
    )
    target = store.create_item("Target", "requirement", parent_id=documentation.id)
    implementation = store.create_item(
        "Implementation",
        "component",
        parent_id=documentation.id,
        product_id=product.id,
        short_name="IMPL",
    )
    source = store.create_item("Source", "requirement", parent_id=implementation.id)
    store.update_requirement_details(
        source.id, None, None, None, None, [target.id]
    )
    other_branch = store.create_item(
        "Other branch",
        "component",
        product_id=product.id,
        short_name="OTHER",
    )

    with pytest.raises(ValueError, match="existing requirement traces"):
        store.update_component_details(
            implementation.id,
            "IMPL",
            "software",
            "requirements",
            parent_id=other_branch.id,
        )

    saved_implementation = store.get_item(implementation.id)
    assert saved_implementation is not None
    assert saved_implementation.parent_id == documentation.id
    assert [item.id for item in store.list_requirement_traces(source.id)] == [
        target.id
    ]


def test_requirement_identifier_uses_component_short_name_and_remains_stable(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    component = store.create_item(
        "Application Programming Interface",
        "component",
        product_id=product.id,
        short_name="API",
    )
    requirement = store.create_item("Request routing", "requirement", component.id)

    updated_component = store.update_component_details(
        component.id, "SERVICE", "software", "code", title="Service API"
    )
    saved_requirement = store.get_item(requirement.id)

    assert updated_component.short_name == "SERVICE"
    assert updated_component.title == "Service API"
    assert saved_requirement is not None
    assert saved_requirement.requirement_serial == 1
    assert saved_requirement.requirement_identifier == "R-API-001"


def test_deleting_requirement_removes_document_without_reusing_its_serial(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    component = store.create_item(
        "Application",
        "component",
        product_id=product.id,
        short_name="APP",
    )
    requirement = store.create_item("First requirement", "requirement", component.id)
    store.save_markdown(requirement.id, "Requirement details")

    assert store.delete_requirement(requirement.id)
    next_requirement = store.create_item(
        "Next requirement", "requirement", component.id
    )

    assert store.get_item(requirement.id) is None
    assert not (store.documents_dir / f"{requirement.id}.md").exists()
    assert next_requirement.requirement_identifier == "R-APP-002"
    assert not store.delete_requirement(requirement.id)


def test_deleting_component_removes_descendants_and_documents(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    product = store.create_product("Product")
    component = store.create_item(
        "System", "component", product_id=product.id, short_name="SYSTEM"
    )
    nested_component = store.create_item(
        "Subsystem",
        "component",
        parent_id=component.id,
        product_id=product.id,
        short_name="SUBSYSTEM",
    )
    requirement = store.create_item(
        "System requirement", "requirement", parent_id=nested_component.id
    )
    for item in (component, nested_component, requirement):
        store.save_markdown(item.id, item.title)

    assert store.delete_component(component.id)
    assert all(store.get_item(item.id) is None for item in
               (component, nested_component, requirement))
    assert all(
        not (store.documents_dir / f"{item.id}.md").exists()
        for item in (component, nested_component, requirement)
    )
    assert not store.delete_component(component.id)


def test_requirement_cannot_be_a_parent(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    component = create_component(store, "Engine")
    requirement = store.create_item("Fast startup", "requirement", component.id)

    with pytest.raises(ValueError, match="only be placed under a component"):
        store.create_item(
            "Child", "component", requirement.id, short_name="CHILD"
        )


def test_markdown_size_limit_is_reported(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()
    component = create_component(store, "Engine")

    with pytest.raises(ValueError, match="bytes or smaller"):
        store.save_markdown(component.id, "x" * 1_000_001)


def test_component_rejects_unknown_subtype_or_focus(tmp_path):
    store = CatalogStore(tmp_path)
    store.initialize()

    with pytest.raises(ValueError, match="software, documentation, or container"):
        store.create_item(
            "Engine",
            "component",
            product_id=store.create_product("Product").id,
            short_name="COMPONENT",
            subtype="hardware",
        )

    with pytest.raises(ValueError, match="requirements, design, or code"):
        store.create_item(
            "Engine",
            "component",
            product_id=store.create_product("Other product").id,
            short_name="COMPONENT",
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


def test_product_description_persists_and_old_products_default_to_empty(tmp_path):
    database_path = tmp_path / "catalog.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE products (id TEXT PRIMARY KEY, name TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO products (id, name) VALUES (?, ?)",
            ("existing", "Existing product"),
        )

    store = CatalogStore(tmp_path)
    store.initialize()
    existing = store.get_product("existing")
    product = store.create_product("New product", "An example description.")
    renamed = store.rename_product(
        product.id, "Renamed product", "Updated description."
    )

    assert existing is not None
    assert existing.description == ""
    assert store.get_product(product.id).description == "Updated description."
    assert renamed.description == "Updated description."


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
            short_name="CHILD",
        )
