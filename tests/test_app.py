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
    assert 'data-open-on-load="true"' in response.text
    assert "Requirements must belong to a component." in response.text


def test_product_page_uses_a_create_item_dialog(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        page = client.get(product_url)
        script = client.get("/static/products.js")

    assert page.status_code == 200
    assert 'data-open-create-item' in page.text
    assert 'data-create-item-dialog' in page.text
    assert 'data-cancel-create-item' in page.text
    assert 'action="/items"' in page.text
    assert "/static/products.js?v=" in page.text
    assert script.status_code == 200
    assert '"[data-create-item-dialog]"' in script.text


def test_component_tree_branches_render_as_collapsible_rows(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        product_id = product_url.rsplit("/", 1)[-1]
        component_response = client.post(
            "/items",
            data={
                "title": "Engine",
                "kind": "component",
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        component_id = component_response.headers["location"].rsplit("/", 1)[-1]
        client.post(
            "/items",
            data={
                "title": "Startup requirement",
                "kind": "requirement",
                "parent_id": component_id,
                "product_id": product_id,
            },
            follow_redirects=False,
        )
        page = client.get(product_url)
        script = client.get("/static/products.js")
        styles = client.get("/static/styles.css")

    assert 'aria-expanded="true"' in page.text
    assert f'aria-controls="tree-children-{component_id}"' in page.text
    assert 'data-tree-toggle' in page.text
    assert 'class="tree-children" id="tree-children-' in page.text
    assert 'children.hidden = expanded' in script.text
    assert ".tree-toggle::before" in styles.text
    assert '.tree-toggle[aria-expanded="true"]::before' in styles.text
    assert "border-left: 0.45rem solid currentColor" in styles.text


def test_component_metadata_can_be_created_and_updated(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client)
        response = client.post(
            "/items",
            data={
                "title": "System guide",
                "kind": "component",
                "short_name": "GUIDE",
                "subtype": "documentation",
                "focus": "design",
                "parent_id": "",
                "product_id": product_url.rsplit("/", 1)[-1],
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        component_url = response.headers["location"]

        page = client.get(component_url)
        assert "GUIDE" in page.text
        assert "documentation component · focus: design" in page.text

        response = client.post(
            f"{component_url}/details",
            data={
                "short_name": "ARCH",
                "subtype": "software",
                "focus": "code",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303

        page = client.get(component_url)
        assert "ARCH" in page.text
        assert "software component · focus: code" in page.text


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
    assert script.status_code == 200
    assert "dialog.showModal()" in script.text
    assert "dialog.close()" in script.text
    assert 'classList.toggle("modal-open", unavailable)' in script.text
    assert 'dialog.addEventListener("close"' in script.text
    assert styles.status_code == 200
    assert "rgb(23 43 77 / 40%)" in styles.text
    assert "body.modal-open > .page > :not(dialog)" in styles.text
    assert "filter: blur(5px)" in styles.text


def test_invalid_product_creation_reopens_dialog_with_error(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        response = client.post("/products", data={"name": "   "})

    assert response.status_code == 400
    assert 'data-open-on-load="true"' in response.text
    assert "Enter a product name." in response.text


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
                "parent_id": "",
                "product_id": first_product_id,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303

        landing_page = client.get("/")
        assert "First product" in landing_page.text
        assert "Second product" in landing_page.text
        assert "Visible component" not in landing_page.text

        first_page = client.get(first_product_url)
        second_page = client.get(second_product_url)
        assert "Visible component" in first_page.text
        assert "Visible component" not in second_page.text


def test_product_can_be_renamed_from_products_page(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client, "Old name")
        product_id = product_url.rsplit("/", 1)[-1]
        landing_page = client.get("/")
        component_page = client.get(product_url)
        response = client.post(
            f"{product_url}/rename",
            data={"name": "New name"},
            follow_redirects=False,
        )

        assert f'data-rename-url="/products/{product_id}/rename"' in landing_page.text
        assert "data-open-rename-product" in landing_page.text
        assert "Rename product" not in component_page.text
        assert response.status_code == 303
        assert response.headers["location"] == "/"
        assert "New name" in client.get("/").text


def test_blank_product_name_is_rejected_when_renaming(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        product_url = create_product(client, "Keep this name")
        response = client.post(
            f"{product_url}/rename",
            data={"name": "   "},
        )

        assert response.status_code == 400
        assert 'data-open-on-load="true"' in response.text
        assert 'data-product-name="Keep this name"' in response.text
        assert "Enter a product name." in response.text
        assert "Keep this name" in response.text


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
