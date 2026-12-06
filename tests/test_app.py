import re

from fastapi.testclient import TestClient

from rec_tracing.main import create_app


def create_product(client, name="Product"):
    response = client.post(
        "/products",
        data={"name": name},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return response.headers["location"]


def test_web_flow_saves_and_safely_renders_markdown(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        response = client.post(
            "/items",
            data={
                "title": "Engine",
                "kind": "component",
                "short_name": "ENGINE",
                "parent_id": "",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        component_url = response.headers["location"]

        response = client.post(
            "/items",
            data={
                "title": "Fast startup",
                "kind": "requirement",
                "parent_id": component_url.rsplit("/", 1)[-1],
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        requirement_url = response.headers["location"]

        response = client.post(
            f"{requirement_url}/document",
            data={
                "document": (
                    "# Startup\n\n<script>alert(1)</script>\n\n"
                    "[unsafe link](javascript:alert(1))"
                )
            },
            follow_redirects=False,
        )
        assert response.status_code == 303

        page = client.get(requirement_url)
        assert "<h1>Startup</h1>" in page.text
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page.text
        assert 'href="javascript:' not in page.text


def test_requirement_requires_a_parent_component(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        response = client.post(
            "/items",
            data={
                "title": "Unparented",
                "kind": "requirement",
                "parent_id": "",
                "product_id": product_url.rsplit("/", 1)[-1],
            },
        )

    assert response.status_code == 400
    assert 'name="kind" value="component"' in response.text
    assert "data-create-item-dialog" in response.text
    assert "Requirements must belong to a component." in response.text


def test_product_page_uses_a_create_component_dialog(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        page = client.get(product_url)
        script = client.get("/static/products.js")

    assert page.status_code == 200
    assert 'data-open-create-item' in page.text
    assert 'data-create-item-dialog' in page.text
    assert 'data-cancel-create-item' in page.text
    assert 'action="/items"' in page.text
    assert 'name="kind" value="component"' in page.text
    assert 'name="short_name"' in page.text
    assert 'name="subtype"' in page.text
    assert 'name="focus"' in page.text
    assert 'name="parent_id"' in page.text
    assert 'option value="container">Container</option>' in page.text
    assert 'name="function_name"' not in page.text
    assert 'name="allocated_to"' not in page.text
    assert 'name="verification_method"' not in page.text
    assert 'name="result"' not in page.text
    assert "Item type" not in page.text
    assert "/static/products.js?v=" in page.text
    assert script.status_code == 200
    assert '"[data-create-item-dialog]"' in script.text


def test_component_creation_rejects_missing_short_name(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        response = client.post(
            "/items",
            data={
                "title": "Unnamed component",
                "kind": "component",
                "product_id": product_id,
            },
        )

    assert response.status_code == 400
    assert 'data-open-on-load="true"' in response.text
    assert "Enter a short name for the component." in response.text


def test_component_page_has_create_requirement_dialog(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        component_response = client.post(
            "/items",
            data={
                "title": "Platform",
                "kind": "component",
                "short_name": "PLAT",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        component_url = component_response.headers["location"]
        component_id = component_url.rsplit("/", 1)[-1]
        page = client.get(component_url)
        script = client.get("/static/products.js")
        invalid_response = client.post(
            "/items",
            data={
                "title": "",
                "kind": "requirement",
                "product_id": product_id,
                "parent_id": component_id,
            },
        )

    assert 'data-open-create-requirement' in page.text
    assert "Create item" in page.text
    assert not re.search(
        r'data-open-create-requirement>\s*Create req\s*</button>', page.text
    )
    assert 'for="child-title">Short text</label>' in page.text
    assert "Short text / title" not in page.text
    assert 'data-create-child-dialog' in page.text
    assert f'name="parent_id" value="{component_id}"' in page.text
    assert 'name="kind" data-child-kind' in page.text
    assert 'value="requirement"' in page.text
    assert 'value="component"' in page.text
    assert 'value="container"' in page.text
    assert 'data-child-fields="component" hidden' in page.text
    assert 'data-child-fields="requirement"' in page.text
    assert 'name="return_to_parent" value="true"' in page.text
    assert 'data-open-on-load="true"' in invalid_response.text
    assert "Enter a title." in invalid_response.text
    assert '"[data-create-child-dialog]"' in script.text
    assert 'data-create-child-dialog' in invalid_response.text


def test_component_navigation_tree_expands_active_path_and_highlights_current(
    tmp_path,
):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]

        def create_component(title, short_name, parent_id=""):
            response = client.post(
                "/items",
                data={
                    "title": title,
                    "kind": "component",
                    "short_name": short_name,
                    "parent_id": parent_id,
                    "product_id": product_id,
                },
                follow_redirects=False,
            )
            assert response.status_code == 303
            return response.headers["location"].rsplit("/", 1)[-1]

        root_id = create_component("Design", "DESIGN")
        container_id = create_component("Container", "CONTAINER", root_id)
        active_id = create_component("Implementation", "IMPL", container_id)
        page = client.get(f"/items/{active_id}")

    assert page.status_code == 200
    assert '<aside class="component-navigation panel"' in page.text
    assert f'href="/items/{active_id}"' in page.text
    assert re.search(
        rf'<a class="navigation-link is-current"\s+href="/items/{re.escape(active_id)}"'
        r'\s+title="Implementation"\s+aria-current="page">\s*IMPL\s*</a>',
        page.text,
    )
    assert page.text.count("<details open>") >= 3


def test_product_page_lists_top_level_and_nested_components_separately(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        component_response = client.post(
            "/items",
            data={
                "title": "Engine platform",
                "kind": "component",
                "short_name": "ENG",
                "focus": "requirements",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        component_id = component_response.headers["location"].rsplit("/", 1)[-1]
        nested_component_response = client.post(
            "/items",
            data={
                "title": "Nested drive",
                "kind": "component",
                "short_name": "DRIVE",
                "parent_id": component_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        nested_component_id = nested_component_response.headers["location"].rsplit(
            "/", 1
        )[-1]
        nested_component_url = nested_component_response.headers["location"]
        deeply_nested_response = client.post(
            "/items",
            data={
                "title": "Nested sensor",
                "kind": "component",
                "short_name": "SENSOR",
                "parent_id": nested_component_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        deeply_nested_id = deeply_nested_response.headers["location"].rsplit(
            "/", 1
        )[-1]
        client.post(
            "/items",
            data={
                "title": "Nested requirement",
                "kind": "requirement",
                "parent_id": nested_component_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        document_response = client.post(
            "/items",
            data={
                "title": "System design document",
                "kind": "component",
                "short_name": "SYS-DOC",
                "subtype": "documentation",
                "focus": "design",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        document_id = document_response.headers["location"].rsplit("/", 1)[-1]
        page = client.get(product_url)
        nested_page = client.get(nested_component_url)
        script = client.get("/static/products.js")
        styles = client.get("/static/styles.css")

    assert "<th scope=\"col\">Short name</th>" in page.text
    assert "<th scope=\"col\">Short text</th>" in page.text
    assert "<th scope=\"col\">Type</th>" in page.text
    assert "ENG" in page.text
    assert "<td>Engine platform</td>" in page.text
    assert "Requirements" in page.text
    assert "SYS-DOC" in page.text
    assert "System design document" in page.text
    assert "Design" in page.text
    top_level_table = page.text.split('<table class="components-table">', 1)[1].split(
        "</table>", 1
    )[0]
    subcomponents_table = page.text.split(
        '<table class="components-table subcomponents-table">', 1
    )[1].split("</table>", 1)[0]
    assert f'href="/items/{nested_component_id}"' not in top_level_table
    assert f'href="/items/{nested_component_id}"' in page.text
    assert "Nested drive" in page.text
    assert f'href="/items/{nested_component_id}"' in subcomponents_table
    assert f'href="/items/{deeply_nested_id}"' not in subcomponents_table
    assert "Nested sensor" not in subcomponents_table
    assert f'href="/items/{deeply_nested_id}"' in nested_page.text
    assert "Nested sensor" in nested_page.text
    assert "<th scope=\"col\">Parent</th>" in page.text
    assert f'data-delete-url="/components/{nested_component_id}/delete"' in page.text
    assert "Nested requirement" not in page.text
    assert f'data-delete-url="/components/{component_id}/delete"' in page.text
    assert f'data-delete-url="/components/{document_id}/delete"' in page.text
    assert page.text.index("data-open-edit-component") < page.text.index(
        "data-open-delete-component"
    )
    assert "data-delete-component-dialog" in page.text
    assert "data-cancel-delete-component" in page.text
    assert "all nested" in page.text
    assert "[data-delete-component-dialog]" in script.text
    assert ".components-table" in styles.text


def test_deleting_top_level_component_removes_nested_items_and_documents(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        component_response = client.post(
            "/items",
            data={
                "title": "System",
                "kind": "component",
                "short_name": "SYS",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        component_url = component_response.headers["location"]
        component_id = component_url.rsplit("/", 1)[-1]
        nested_response = client.post(
            "/items",
            data={
                "title": "Subsystem",
                "kind": "component",
                "short_name": "SUB",
                "parent_id": component_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        nested_id = nested_response.headers["location"].rsplit("/", 1)[-1]
        requirement_response = client.post(
            "/items",
            data={
                "title": "System requirement",
                "kind": "requirement",
                "parent_id": nested_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        requirement_id = requirement_response.headers["location"].rsplit("/", 1)[-1]
        product_page = client.get(product_url)
        nested_delete_response = client.post(
            f"/components/{nested_id}/delete",
            follow_redirects=False,
        )
        after_nested_delete_page = client.get(component_url)
        deleted_nested_page = client.get(f"/items/{nested_id}")
        deleted_requirement_page = client.get(
            requirement_response.headers["location"]
        )
        deletion_response = client.post(
            f"/components/{component_id}/delete",
            follow_redirects=False,
        )
        updated_page = client.get(product_url)
        deleted_component_page = client.get(component_url)

    assert "Subsystem" in product_page.text
    assert nested_delete_response.status_code == 303
    assert nested_delete_response.headers["location"] == component_url
    assert "System" in after_nested_delete_page.text
    assert "Subsystem" not in after_nested_delete_page.text
    assert deleted_nested_page.status_code == 404
    assert deleted_requirement_page.status_code == 404
    assert deletion_response.status_code == 303
    assert deletion_response.headers["location"] == product_url
    assert "System" not in updated_page.text
    assert deleted_component_page.status_code == 404
    assert not (tmp_path / "documents" / f"{component_id}.md").exists()
    assert not (tmp_path / "documents" / f"{nested_id}.md").exists()
    assert not (tmp_path / "documents" / f"{requirement_id}.md").exists()


def test_component_dialog_creates_lists_and_manages_subcomponents(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        parent_response = client.post(
            "/items",
            data={
                "title": "Platform",
                "kind": "component",
                "short_name": "PLAT",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        parent_url = parent_response.headers["location"]
        parent_id = parent_url.rsplit("/", 1)[-1]
        invalid_child_response = client.post(
            "/items",
            data={
                "title": "Child component",
                "kind": "component",
                "short_name": "",
                "parent_id": parent_id,
                "product_id": product_id,
                "return_to_parent": "true",
            },
        )
        child_response = client.post(
            "/items",
            data={
                "title": "Identity service",
                "kind": "component",
                "short_name": "IDENT",
                "subtype": "software",
                "focus": "code",
                "parent_id": parent_id,
                "product_id": product_id,
                "return_to_parent": "true",
            },
            follow_redirects=False,
        )
        parent_page = client.get(parent_url)
        edit_action = re.search(
            r'data-edit-url="(/items/[^"]+/details)"', parent_page.text
        ).group(1)
        child_url = edit_action.removesuffix("/details")
        child_id = child_url.rsplit("/", 1)[-1]
        invalid_edit_response = client.post(
            f"{child_url}/details",
            data={
                "title": "",
                "short_name": "",
                "subtype": "software",
                "focus": "code",
            },
        )
        edit_response = client.post(
            f"{child_url}/details",
            data={
                "title": "Identity",
                "short_name": "ID",
                "subtype": "software",
                "focus": "code",
            },
            follow_redirects=False,
        )
        delete_response = client.post(
            f"/components/{child_id}/delete",
            follow_redirects=False,
        )

    assert child_response.status_code == 303
    assert child_response.headers["location"] == parent_url
    assert child_id != parent_id
    assert invalid_child_response.status_code == 400
    assert "Enter a short name for the component." in invalid_child_response.text
    assert re.search(
        r'<option value="component" selected>Subcomponent</option>',
        invalid_child_response.text,
    )
    assert '<div data-child-fields="requirement" hidden>' in invalid_child_response.text
    assert 'id="subcomponents-heading">Subcomponents' in parent_page.text
    assert "Identity service" in parent_page.text
    assert f'data-edit-url="/items/{child_id}/details"' in parent_page.text
    assert f'data-delete-url="/components/{child_id}/delete"' in parent_page.text
    assert invalid_edit_response.status_code == 400
    assert 'data-open-on-load="true"' in invalid_edit_response.text
    assert "Enter a title." in invalid_edit_response.text
    assert edit_response.status_code == 303
    assert edit_response.headers["location"] == parent_url
    assert delete_response.status_code == 303
    assert delete_response.headers["location"] == parent_url


def test_component_metadata_can_be_created_and_updated(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        response = client.post(
            "/items",
            data={
                "title": "System guide",
                "kind": "component",
                "short_name": "GUIDE",
                "subtype": "documentation",
                "focus": "design",
                "parent_id": "",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        component_url = response.headers["location"]

        page = client.get(component_url)
        product_page = client.get(product_url)
        script = client.get("/static/products.js")
        assert "GUIDE" in page.text
        assert "documentation component · focus: design" in page.text
        assert "details-heading" not in page.text
        assert f'data-edit-url="{component_url}/details"' in product_page.text
        assert "data-edit-component-dialog" in product_page.text
        assert "[data-edit-component-dialog]" in script.text
        assert '<label for="edit-title">Short text</label>' in product_page.text

        invalid_response = client.post(
            f"{component_url}/details",
            data={
                "title": "",
                "short_name": "",
                "subtype": "software",
                "focus": "code",
            },
        )
        assert invalid_response.status_code == 400
        assert 'data-open-on-load="true"' in invalid_response.text
        assert "Enter a title." in invalid_response.text
        assert 'data-title=""' in invalid_response.text
        assert 'data-short-name=""' in invalid_response.text

        response = client.post(
            f"{component_url}/details",
            data={
                "title": "Software architecture",
                "short_name": "ARCH",
                "subtype": "software",
                "focus": "code",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == product_url

        page = client.get(component_url)
        product_page = client.get(product_url)
        assert "Software architecture" in page.text
        assert "ARCH" in page.text
        assert "software component · focus: code" in page.text
        assert "ARCH" in product_page.text
        assert "Software architecture" in product_page.text
        assert "Code" in product_page.text

        response = client.post(
            f"{component_url}/details",
            data={
                "title": "Container architecture",
                "short_name": "ARCH",
                "subtype": "container",
                "focus": "code",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == product_url

        page = client.get(component_url)
        product_page = client.get(product_url)
        assert "container component · focus: code" in page.text
        assert 'data-subtype="container"' in product_page.text


def test_subcomponent_parent_can_be_changed_in_the_edit_dialog(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        first_parent_response = client.post(
            "/items",
            data={
                "title": "First parent",
                "kind": "component",
                "short_name": "FIRST",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        first_parent_url = first_parent_response.headers["location"]
        first_parent_id = first_parent_url.rsplit("/", 1)[-1]
        second_parent_response = client.post(
            "/items",
            data={
                "title": "Second parent",
                "kind": "component",
                "short_name": "SECOND",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        second_parent_url = second_parent_response.headers["location"]
        second_parent_id = second_parent_url.rsplit("/", 1)[-1]
        child_response = client.post(
            "/items",
            data={
                "title": "Child component",
                "kind": "component",
                "short_name": "CHILD",
                "parent_id": first_parent_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        child_url = child_response.headers["location"]
        child_id = child_url.rsplit("/", 1)[-1]
        grandchild_response = client.post(
            "/items",
            data={
                "title": "Grandchild component",
                "kind": "component",
                "short_name": "GRANDCHILD",
                "parent_id": child_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        grandchild_id = grandchild_response.headers["location"].rsplit("/", 1)[-1]
        product_page = client.get(product_url)
        child_page = client.get(child_url)
        move_response = client.post(
            f"{child_url}/details",
            data={
                "title": "Child component",
                "short_name": "CHILD",
                "subtype": "software",
                "focus": "requirements",
                "parent_id": second_parent_id,
            },
            follow_redirects=False,
        )
        updated_second_parent_page = client.get(second_parent_url)
        invalid_move_response = client.post(
            f"{second_parent_url}/details",
            data={
                "title": "Second parent",
                "short_name": "SECOND",
                "subtype": "software",
                "focus": "requirements",
                "parent_id": grandchild_id,
            },
        )

    assert f'data-component-id="{child_id}"' in product_page.text
    assert f'data-parent-id="{first_parent_id}"' in product_page.text
    assert f'value="{second_parent_id}"' in product_page.text
    assert f'data-parent-id="{child_id}"' in child_page.text
    assert 'id="edit-parent-id"' in child_page.text
    assert f'value="{second_parent_id}"' in child_page.text
    assert move_response.status_code == 303
    assert move_response.headers["location"] == second_parent_url
    assert "Child component" in updated_second_parent_page.text
    assert f'data-parent-id="{second_parent_id}"' in updated_second_parent_page.text
    assert invalid_move_response.status_code == 400
    assert 'data-open-on-load="true"' in invalid_move_response.text
    assert "A component cannot be placed under one of its descendants." in invalid_move_response.text
    assert f'<option value="{grandchild_id}" selected>' in invalid_move_response.text


def test_component_page_groups_only_direct_requirements_by_function(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        root_response = client.post(
            "/items",
            data={
                "title": "Platform",
                "kind": "component",
                "short_name": "PLAT",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        root_url = root_response.headers["location"]
        root_id = root_url.rsplit("/", 1)[-1]
        nested_response = client.post(
            "/items",
            data={
                "title": "Identity",
                "kind": "component",
                "short_name": "ID",
                "parent_id": root_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        nested_id = nested_response.headers["location"].rsplit("/", 1)[-1]
        nested_url = nested_response.headers["location"]
        nested_requirement_response = client.post(
            "/items",
            data={
                "title": "Authenticate user",
                "kind": "requirement",
                "parent_id": nested_id,
                "product_id": product_id,
                "function_name": "Authentication",
            },
            follow_redirects=False,
        )
        nested_requirement_url = nested_requirement_response.headers["location"]
        direct_requirement_response = client.post(
            "/items",
            data={
                "title": "Expire session",
                "kind": "requirement",
                "parent_id": root_id,
                "product_id": product_id,
                "function_name": "Authentication",
            },
            follow_redirects=False,
        )
        unassigned_response = client.post(
            "/items",
            data={
                "title": "Display help",
                "kind": "requirement",
                "parent_id": root_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        component_page = client.get(root_url)
        nested_component_page = client.get(nested_url)
        requirement_page = client.get(nested_requirement_url)
        update_response = client.post(
            f"{nested_requirement_url}/requirement-details",
            data={
                "function_name": "Identity",
                "allocated_to": "QA team",
                "verification_method": "Automated integration test",
                "result": "Pass",
            },
            follow_redirects=False,
        )
        updated_component_page = client.get(nested_url)
        invalid_function_response = client.post(
            f"{nested_requirement_url}/requirement-details",
            data={"function_name": "f" * 101},
        )

    assert "<h3>Authentication</h3>" in component_page.text
    assert "Authenticate user" not in component_page.text
    assert (
        "Only requirements assigned directly to this component are listed."
        not in component_page.text
    )
    assert "Expire session" in component_page.text
    assert "Display help" in component_page.text
    assert "Unassigned" in component_page.text
    assert 'class="requirements-table"' in component_page.text
    assert "<th scope=\"col\">Id</th>" in component_page.text
    assert "<th scope=\"col\">Short text</th>" in component_page.text
    assert "<th scope=\"col\">Allocated to</th>" in component_page.text
    assert "<th scope=\"col\">Verification method</th>" in component_page.text
    assert "<th scope=\"col\">Result</th>" in component_page.text
    assert "R-PLAT-001" in component_page.text
    assert "R-PLAT-002" in component_page.text
    assert "<h3>Authentication</h3>" in nested_component_page.text
    assert "Authenticate user" in nested_component_page.text
    assert "R-ID-001" in nested_component_page.text
    assert "Requirement details" not in requirement_page.text
    assert (
        f'action="{nested_requirement_url}/requirement-details"'
        not in requirement_page.text
    )
    assert update_response.status_code == 303
    assert update_response.headers["location"] == nested_requirement_url
    assert "<h3>Identity</h3>" in updated_component_page.text
    assert "Authenticate user" in updated_component_page.text
    assert "QA team" in updated_component_page.text
    assert "Automated integration test" in updated_component_page.text
    assert "Pass" in updated_component_page.text
    assert invalid_function_response.status_code == 400
    assert (
        "Function names must be 100 characters or fewer."
        in invalid_function_response.text
    )
    assert direct_requirement_response.status_code == 303
    assert unassigned_response.status_code == 303


def test_requirement_details_can_be_edited_from_component_table(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        component_response = client.post(
            "/items",
            data={
                "title": "Platform",
                "kind": "component",
                "short_name": "PLAT",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        component_url = component_response.headers["location"]
        component_id = component_url.rsplit("/", 1)[-1]
        requirement_response = client.post(
            "/items",
            data={
                "title": "Authenticate user",
                "kind": "requirement",
                "parent_id": component_id,
                "product_id": product_id,
                "function_name": "Authentication",
                "allocated_to": "Current team",
                "verification_method": "Current test",
                "result": "Pending",
            },
            follow_redirects=False,
        )
        requirement_url = requirement_response.headers["location"]
        requirement_id = requirement_url.rsplit("/", 1)[-1]
        component_page = client.get(component_url)
        script = client.get("/static/products.js")
        invalid_response = client.post(
            f"{requirement_url}/requirement-details",
            data={
                "function_name": "f" * 101,
                "allocated_to": "Updated team",
                "verification_method": "Updated test",
                "result": "Pass",
                "return_to_parent": "true",
            },
        )
        update_response = client.post(
            f"{requirement_url}/requirement-details",
            data={
                "function_name": "Identity",
                "allocated_to": "QA team",
                "verification_method": "Integration test",
                "result": "Pass",
                "return_to_parent": "true",
            },
            follow_redirects=False,
        )
        updated_page = client.get(component_url)

    assert (
        f'data-edit-url="{requirement_url}/requirement-details"'
        in component_page.text
    )
    assert 'data-open-edit-requirement' in component_page.text
    assert 'data-function-name="Authentication"' in component_page.text
    assert 'data-allocated-to="Current team"' in component_page.text
    assert component_page.text.index(
        "data-open-edit-requirement"
    ) < component_page.text.index("data-open-delete-requirement")
    assert "[data-edit-requirement-dialog]" in script.text
    assert invalid_response.status_code == 400
    assert 'data-open-on-load="true"' in invalid_response.text
    assert "Function names must be 100 characters or fewer." in invalid_response.text
    assert (
        f'data-edit-url="/items/{requirement_id}/requirement-details"'
        in invalid_response.text
    )
    assert 'value="Updated team"' in invalid_response.text
    assert update_response.status_code == 303
    assert update_response.headers["location"] == component_url
    assert "<h3>Identity</h3>" in updated_page.text
    assert "QA team" in updated_page.text
    assert "Integration test" in updated_page.text
    assert "Pass" in updated_page.text


def test_requirement_trace_dialog_lists_targets_saves_links_and_preserves_selection(
    tmp_path,
):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]

        def create_item(title, kind, parent_id=None, **extra):
            response = client.post(
                "/items",
                data={
                    "title": title,
                    "kind": kind,
                    "parent_id": parent_id or "",
                    "product_id": product_id,
                    **extra,
                },
                follow_redirects=False,
            )
            assert response.status_code == 303
            return response.headers["location"].rsplit("/", 1)[-1]

        distant_documentation_id = create_item(
            "Distant documentation",
            "component",
            short_name="DISTANT",
            subtype="documentation",
            focus="requirements",
        )
        distant_target_id = create_item(
            "Distant target", "requirement", distant_documentation_id
        )
        sibling_component_id = create_item(
            "Sibling component",
            "component",
            distant_documentation_id,
            short_name="SIBLING",
        )
        sibling_target_id = create_item(
            "Sibling target", "requirement", sibling_component_id
        )
        documentation_id = create_item(
            "Nearest documentation",
            "component",
            distant_documentation_id,
            short_name="NEAREST",
            subtype="documentation",
            focus="requirements",
        )
        first_target_id = create_item("First target", "requirement", documentation_id)
        second_target_id = create_item("Second target", "requirement", documentation_id)
        implementation_id = create_item(
            "Implementation", "component", documentation_id, short_name="IMPL"
        )
        source_id = create_item("Source requirement", "requirement", implementation_id)
        component_url = f"/items/{implementation_id}"
        requirement_url = f"/items/{source_id}"

        component_page = client.get(component_url)
        invalid_response = client.post(
            f"{requirement_url}/requirement-details",
            data={
                "function_name": "Implementation",
                "return_to_parent": "true",
                "trace_target_ids": [first_target_id, sibling_target_id],
            },
        )
        update_response = client.post(
            f"{requirement_url}/requirement-details",
            data={
                "function_name": "Implementation",
                "return_to_parent": "true",
                "trace_target_ids": [first_target_id, second_target_id],
            },
            follow_redirects=False,
        )
        updated_page = client.get(component_url)
        documentation_page = client.get(f"/items/{documentation_id}")

    assert f'value="{first_target_id}" data-trace-target-option' in component_page.text
    assert f'value="{second_target_id}" data-trace-target-option' in component_page.text
    assert f'value="{distant_target_id}" data-trace-target-option' in component_page.text
    assert f'value="{sibling_target_id}" data-trace-target-option' not in component_page.text
    assert invalid_response.status_code == 400
    assert "Trace links must target requirements" in invalid_response.text
    assert f'data-trace-target-ids="{first_target_id},{sibling_target_id}"' in (
        invalid_response.text
    )
    assert f'value="{first_target_id}" data-trace-target-option' in (
        invalid_response.text
    )
    assert "checked>" in invalid_response.text
    assert update_response.status_code == 303
    assert update_response.headers["location"] == component_url
    assert "<th scope=\"col\">Traced to</th>" in updated_page.text
    assert "<th scope=\"col\">Traced from</th>" in updated_page.text
    assert f'href="/items/{first_target_id}"' in updated_page.text
    assert f'href="/items/{second_target_id}"' in updated_page.text
    assert (
        f'data-trace-target-ids="{first_target_id},{second_target_id}"'
        in updated_page.text
        or f'data-trace-target-ids="{second_target_id},{first_target_id}"'
        in updated_page.text
    )
    assert documentation_page.text.count(f'href="/items/{source_id}"') == 2
    assert f'R-IMPL-001' in documentation_page.text


def test_requirement_table_delete_button_confirms_and_deletes_requirement(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        component_response = client.post(
            "/items",
            data={
                "title": "Platform",
                "kind": "component",
                "short_name": "PLAT",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        component_url = component_response.headers["location"]
        component_id = component_url.rsplit("/", 1)[-1]
        requirement_response = client.post(
            "/items",
            data={
                "title": "Authenticate user",
                "kind": "requirement",
                "parent_id": component_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        requirement_url = requirement_response.headers["location"]
        requirement_id = requirement_url.rsplit("/", 1)[-1]
        component_page = client.get(component_url)
        script = client.get("/static/products.js")
        deletion_response = client.post(
            f"{requirement_url}/delete",
            follow_redirects=False,
        )
        updated_component_page = client.get(component_url)
        deleted_requirement_page = client.get(requirement_url)

    assert f'data-delete-url="/items/{requirement_id}/delete"' in component_page.text
    assert "data-delete-requirement-dialog" in component_page.text
    assert "data-cancel-delete-requirement" in component_page.text
    assert "This cannot be undone." in component_page.text
    assert 'data-open-delete-requirement' in component_page.text
    assert "[data-delete-requirement-dialog]" in script.text
    assert deletion_response.status_code == 303
    assert deletion_response.headers["location"] == component_url
    assert updated_component_page.status_code == 200
    assert "Authenticate user" not in updated_component_page.text
    assert deleted_requirement_page.status_code == 404


def test_cross_origin_form_submission_is_rejected(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        response = client.post(
            "/products",
            headers={"Origin": "https://example.invalid"},
            data={"name": "Product"},
        )

    assert response.status_code == 403


def test_product_creation_dialog_is_in_the_page_banner(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        page = client.get("/")
        script = client.get("/static/products.js")
        styles = client.get("/static/styles.css")

    assert page.status_code == 200
    assert "/static/styles.css?v=" in page.text
    assert "/static/products.js?v=" in page.text
    assert 'data-open-create-product' in page.text
    assert 'data-create-product-dialog' in page.text
    assert 'data-open-on-load="false"' in page.text
    assert 'data-cancel-create-product' in page.text
    assert 'name="description"' in page.text
    assert "maxlength=\"2000\"" in page.text
    assert script.status_code == 200
    assert "dialog.showModal()" in script.text
    assert "dialog.close()" in script.text
    assert 'classList.toggle("modal-open", unavailable)' in script.text
    assert 'dialog.addEventListener("close"' in script.text
    assert styles.status_code == 200
    assert "rgb(23 43 77 / 40%)" in styles.text
    assert "body.modal-open > .page > .component-navigation" in styles.text
    assert "body.modal-open > .page > .page-content > :not(dialog)" in styles.text
    assert "filter: blur(5px)" in styles.text


def test_product_description_is_rendered_in_product_and_products_pages(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        response = client.post(
            "/products",
            data={
                "name": "Platform",
                "description": "First line\nSecond line",
            },
            follow_redirects=False,
        )
        product_url = response.headers["location"]
        products_page = client.get("/")
        product_page = client.get(product_url)
        styles = client.get("/static/styles.css")

    assert response.status_code == 303
    assert (
        '<span class="product-row-description">First line\nSecond line</span>'
        in products_page.text
    )
    assert '<p class="product-description">First line\nSecond line</p>' in product_page.text
    assert "text-overflow: ellipsis" in styles.text
    assert "white-space: nowrap" in styles.text


def test_invalid_product_creation_reopens_dialog_with_error(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        response = client.post(
            "/products",
            data={"name": "   ", "description": "Retained description"},
        )

    assert response.status_code == 400
    assert 'data-open-on-load="true"' in response.text
    assert "Enter a product name." in response.text
    assert "Retained description" in response.text


def test_products_are_listed_before_scoped_component_trees(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        first_product_url = create_product(client, "First product")
        second_product_url = create_product(client, "Second product")
        first_product_id = first_product_url.rsplit("/", 1)[-1]

        response = client.post(
            "/items",
            data={
                "title": "Visible component",
                "kind": "component",
                "short_name": "VISIBLE",
                "parent_id": "",
                "product_id": first_product_id,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        component_url = response.headers["location"]

        landing_page = client.get("/")
        assert "First product" in landing_page.text
        assert "Second product" in landing_page.text
        assert f'href="{component_url}"' in landing_page.text
        assert 'title="Visible component"' in landing_page.text

        first_page = client.get(first_product_url)
        second_page = client.get(second_product_url)
        assert "Visible component" in first_page.text
        assert "Visible component" not in second_page.text


def test_product_can_be_edited_from_products_page(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        response = client.post(
            "/products",
            data={"name": "Old name", "description": "Original description"},
            follow_redirects=False,
        )
        product_url = response.headers["location"]
        product_id = product_url.rsplit("/", 1)[-1]
        landing_page = client.get("/")
        component_page = client.get(product_url)
        script = client.get("/static/products.js")
        response = client.post(
            f"{product_url}/rename",
            data={"name": "New name", "description": "Updated description"},
            follow_redirects=False,
        )

        assert f'data-edit-url="/products/{product_id}/rename"' in landing_page.text
        assert 'data-open-edit-product' in landing_page.text
        assert 'aria-label="Edit product: Old name"' in landing_page.text
        assert 'title="Edit product"' in landing_page.text
        assert 'data-product-description="Original description"' in landing_page.text
        assert "Edit product" in landing_page.text
        assert "data-cancel-edit-product" in landing_page.text
        assert "[data-edit-product-dialog]" in script.text
        assert "Rename product" not in component_page.text
        assert response.status_code == 303
        assert response.headers["location"] == "/"
        updated_page = client.get("/")
        assert "New name" in updated_page.text
        assert "Updated description" in updated_page.text
        assert "data-product-description=\"Updated description\"" in updated_page.text
        assert "Updated description" in client.get(product_url).text


def test_blank_product_name_is_rejected_when_editing(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = client.post(
            "/products",
            data={"name": "Keep this name", "description": "Keep this description"},
            follow_redirects=False,
        ).headers["location"]
        response = client.post(
            f"{product_url}/rename",
            data={"name": "   "},
        )

        assert response.status_code == 400
        assert 'data-open-on-load="true"' in response.text
        assert 'data-product-name="   "' in response.text
        assert 'data-product-description="Keep this description"' in response.text
        assert "Enter a product name." in response.text


def test_product_deletion_requires_confirmation_in_the_ui_and_removes_product(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client, "Delete me")
        product_id = product_url.rsplit("/", 1)[-1]
        landing_page = client.get("/")
        script = client.get("/static/products.js")
        response = client.post(
            f"{product_url}/delete",
            follow_redirects=False,
        )

        assert f'data-delete-url="/products/{product_id}/delete"' in landing_page.text
        assert f'aria-label="Delete product: Delete me"' in landing_page.text
        assert "data-delete-product-dialog" in landing_page.text
        assert "and all its components," in landing_page.text
        assert "data-cancel-delete-product" in landing_page.text
        assert "[data-delete-product-dialog]" in script.text
        assert response.status_code == 303
        assert response.headers["location"] == "/"
        assert "Delete me" not in client.get("/").text
        assert client.get(product_url).status_code == 404
