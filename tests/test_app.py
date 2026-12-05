from fastapi.testclient import TestClient

from rec_tracing.main import create_app


def test_web_flow_saves_and_safely_renders_markdown(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.post(
            "/items",
            data={"title": "Engine", "kind": "component", "parent_id": ""},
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
        response = client.post(
            "/items",
            data={"title": "Unparented", "kind": "requirement", "parent_id": ""},
        )

    assert response.status_code == 400
    assert "Requirements must belong to a component." in response.text


def test_component_metadata_can_be_created_and_updated(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        response = client.post(
            "/items",
            data={
                "title": "System guide",
                "kind": "component",
                "short_name": "GUIDE",
                "subtype": "documentation",
                "focus": "design",
                "parent_id": "",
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
            "/items",
            headers={"Origin": "https://example.invalid"},
            data={"title": "Engine", "kind": "component", "parent_id": ""},
        )

    assert response.status_code == 403
