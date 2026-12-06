from __future__ import annotations

import hashlib
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from starlette.middleware.trustedhost import TrustedHostMiddleware

from rec_tracing.store import CatalogStore, Item, Product


PACKAGE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(PACKAGE_DIR / "templates"))
STATIC_ASSET_VERSION = hashlib.sha256(
    b"".join(
        (PACKAGE_DIR / "static" / asset_name).read_bytes()
        for asset_name in ("styles.css", "products.js")
    )
).hexdigest()[:12]
templates.env.globals["asset_version"] = STATIC_ASSET_VERSION
markdown = MarkdownIt("commonmark", {"html": False, "linkify": False})


def create_app(data_dir: Path | None = None) -> FastAPI:
    if data_dir is None:
        configured_dir = os.environ.get("REC_TRACING_DATA_DIR")
        data_dir = (
            Path(configured_dir).expanduser()
            if configured_dir
            else Path.home() / ".local" / "share" / "rec-tracing"
        )
    store = CatalogStore(data_dir)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        store.initialize()
        yield

    app = FastAPI(title="Requirement Tracing", lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost"],
    )
    app.mount(
        "/static",
        StaticFiles(directory=str(PACKAGE_DIR / "static")),
        name="static",
    )

    def navigation_context(
        active_product_id: str | None = None,
        active_item: Item | None = None,
    ) -> dict[str, object]:
        products = store.list_products()
        components_by_product = {
            product.id: [
                item
                for item in store.list_items(product_id=product.id)
                if item.kind == "component"
            ]
            for product in products
        }
        component_parent_ids = {
            item.parent_id
            for components in components_by_product.values()
            for item in components
            if item.parent_id is not None
        }
        active_component_id = None
        if active_item is not None:
            active_product_id = active_item.product_id
            active_component_id = (
                active_item.id
                if active_item.kind == "component"
                else active_item.parent_id
            )
        open_component_ids: set[str] = set()
        if active_product_id is not None and active_component_id is not None:
            components_by_id = {
                item.id: item
                for item in components_by_product.get(active_product_id, [])
            }
            component_id: str | None = active_component_id
            while component_id is not None and component_id in components_by_id:
                open_component_ids.add(component_id)
                component_id = components_by_id[component_id].parent_id
        visible_products = (
            [product for product in products if product.id == active_product_id]
            if active_product_id is not None
            else products
        )
        return {
            "navigation_products": [
                {
                    "product": product,
                    "components": components_by_product[product.id],
                }
                for product in visible_products
            ],
            "active_product_id": active_product_id,
            "active_component_id": active_component_id,
            "component_parent_ids": component_parent_ids,
            "open_component_ids": open_component_ids,
        }

    def render_index(
        request: Request,
        error: str | None = None,
        status_code: int = 200,
        open_create_dialog: bool = False,
        create_product_name: str = "",
        create_product_description: str = "",
        rename_error: str | None = None,
        open_rename_dialog: bool = False,
        rename_action_url: str = "",
        rename_product_name: str = "",
        rename_product_description: str = "",
    ) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                **navigation_context(),
                "products": store.list_products(),
                "error": error,
                "open_create_dialog": open_create_dialog,
                "create_product_name": create_product_name,
                "create_product_description": create_product_description,
                "rename_error": rename_error,
                "open_rename_dialog": open_rename_dialog,
                "rename_action_url": rename_action_url,
                "rename_product_name": rename_product_name,
                "rename_product_description": rename_product_description,
            },
            status_code=status_code,
        )

    def render_product(
        request: Request,
        product: Product,
        error: str | None = None,
        status_code: int = 200,
        open_create_item_dialog: bool = False,
        details_error: str | None = None,
        open_edit_component_dialog: bool = False,
        edit_component_url: str = "",
        edit_component_title: str = "",
        edit_component_short_name: str = "",
        edit_component_subtype: str = "software",
        edit_component_focus: str = "requirements",
        edit_component_parent_id: str = "",
    ) -> HTMLResponse:
        items = store.list_items(product_id=product.id)
        items_by_id = {item.id: item for item in items}
        subcomponents: list[tuple[Item, Item]] = []
        for item in items:
            if item.kind != "component" or item.parent_id is None:
                continue
            parent = items_by_id.get(item.parent_id)
            if parent is None or parent.kind != "component":
                raise RuntimeError(f"Component {item.id} has an invalid parent.")
            if parent.parent_id is None:
                subcomponents.append((item, parent))
        return templates.TemplateResponse(
            request=request,
            name="product.html",
            context={
                **navigation_context(product.id),
                "product": product,
                "top_level_components": [
                    item
                    for item in items
                    if item.kind == "component" and item.parent_id is None
                ],
                "subcomponents": subcomponents,
                "components": [item for item in items if item.kind == "component"],
                "error": error,
                "open_create_item_dialog": open_create_item_dialog,
                "details_error": details_error,
                "open_edit_component_dialog": open_edit_component_dialog,
                "edit_component_url": edit_component_url,
                "edit_component_title": edit_component_title,
                "edit_component_short_name": edit_component_short_name,
                "edit_component_subtype": edit_component_subtype,
                "edit_component_focus": edit_component_focus,
                "edit_component_parent_id": edit_component_parent_id,
            },
            status_code=status_code,
        )

    def render_item(
        request: Request,
        item: Item,
        error: str | None = None,
        status_code: int = 200,
        open_create_requirement_dialog: bool = False,
        create_child_kind: str = "requirement",
        create_child_title: str = "",
        create_child_short_name: str = "",
        create_child_subtype: str = "software",
        create_child_focus: str = "requirements",
        create_child_function_name: str = "",
        create_child_allocated_to: str = "",
        create_child_verification_method: str = "",
        create_child_result: str = "",
        details_error: str | None = None,
        open_edit_component_dialog: bool = False,
        edit_component_url: str = "",
        edit_component_title: str = "",
        edit_component_short_name: str = "",
        edit_component_subtype: str = "software",
        edit_component_focus: str = "requirements",
        edit_component_parent_id: str = "",
        requirement_details_error: str | None = None,
        open_edit_requirement_dialog: bool = False,
        edit_requirement_url: str = "",
        edit_requirement_function_name: str = "",
        edit_requirement_allocated_to: str = "",
        edit_requirement_verification_method: str = "",
        edit_requirement_result: str = "",
        edit_requirement_id: str = "",
        edit_requirement_trace_target_ids: list[str] | None = None,
    ) -> HTMLResponse:
        product = store.get_product(item.product_id or "")
        if product is None:
            raise HTTPException(
                status_code=500, detail="The item's product is missing."
            )
        try:
            document = store.read_markdown(item.id)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=500, detail="The Markdown document is missing."
            ) from exc
        requirements_by_function: dict[str | None, list[tuple[Item, str]]] = {}
        traceable_requirements: list[Item] = []
        requirement_trace_targets_by_id: dict[str, list[Item]] = {}
        requirement_trace_sources_by_id: dict[str, list[Item]] = {}
        subcomponents: list[Item] = []
        components: list[Item] = []
        if item.kind == "component":
            traceable_requirements = store.list_traceable_requirements(item.id)
            components = [
                child
                for child in store.list_items(product_id=product.id)
                if child.kind == "component"
            ]
            subcomponents = [
                child
                for child in components
                if child.parent_id == item.id
            ]
            for requirement in store.list_component_requirements(item.id):
                if requirement.requirement_identifier is None:
                    raise RuntimeError(
                        f"Requirement {requirement.id} is missing its identifier."
                    )
                requirements_by_function.setdefault(
                    requirement.function_name, []
                ).append((requirement, requirement.requirement_identifier))
                requirement_trace_targets_by_id[requirement.id] = (
                    store.list_requirement_traces(requirement.id)
                )
                requirement_trace_sources_by_id[requirement.id] = (
                    store.list_requirements_tracing_to(requirement.id)
                )
        return templates.TemplateResponse(
            request=request,
            name="item.html",
            context={
                **navigation_context(product.id, item),
                "item": item,
                "product": product,
                "document": document,
                "rendered_markdown": markdown.render(document),
                "error": error,
                "requirements_by_function": requirements_by_function,
                "traceable_requirements": traceable_requirements,
                "requirement_trace_targets_by_id": requirement_trace_targets_by_id,
                "requirement_trace_sources_by_id": requirement_trace_sources_by_id,
                "subcomponents": subcomponents,
                "components": components,
                "open_create_requirement_dialog": open_create_requirement_dialog,
                "create_child_kind": create_child_kind,
                "create_child_title": create_child_title,
                "create_child_short_name": create_child_short_name,
                "create_child_subtype": create_child_subtype,
                "create_child_focus": create_child_focus,
                "create_child_function_name": create_child_function_name,
                "create_child_allocated_to": create_child_allocated_to,
                "create_child_verification_method": create_child_verification_method,
                "create_child_result": create_child_result,
                "details_error": details_error,
                "open_edit_component_dialog": open_edit_component_dialog,
                "edit_component_url": edit_component_url,
                "edit_component_title": edit_component_title,
                "edit_component_short_name": edit_component_short_name,
                "edit_component_subtype": edit_component_subtype,
                "edit_component_focus": edit_component_focus,
                "edit_component_parent_id": edit_component_parent_id,
                "requirement_details_error": requirement_details_error,
                "open_edit_requirement_dialog": open_edit_requirement_dialog,
                "edit_requirement_url": edit_requirement_url,
                "edit_requirement_function_name": edit_requirement_function_name,
                "edit_requirement_allocated_to": edit_requirement_allocated_to,
                "edit_requirement_verification_method": edit_requirement_verification_method,
                "edit_requirement_result": edit_requirement_result,
                "edit_requirement_id": edit_requirement_id,
                "edit_requirement_trace_target_ids": (
                    edit_requirement_trace_target_ids or []
                ),
            },
            status_code=status_code,
        )

    def check_same_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin is not None:
            expected_origin = f"{request.url.scheme}://{request.headers.get('host')}"
            if origin != expected_origin:
                raise HTTPException(
                    status_code=403,
                    detail="Cross-origin form submissions are not allowed.",
                )

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return render_index(request)

    @app.post("/products", response_class=HTMLResponse)
    async def create_product(request: Request) -> Response:
        check_same_origin(request)
        form = await request.form()
        name = str(form.get("name", ""))
        description = str(form.get("description", ""))
        try:
            product = store.create_product(name, description)
        except ValueError as exc:
            return render_index(
                request,
                error=str(exc),
                status_code=400,
                open_create_dialog=True,
                create_product_name=name,
                create_product_description=description,
            )
        return RedirectResponse(url=f"/products/{product.id}", status_code=303)

    @app.get("/products/{product_id}", response_class=HTMLResponse)
    async def show_product(request: Request, product_id: str) -> HTMLResponse:
        product = store.get_product(product_id)
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found.")
        return render_product(request, product)

    @app.post("/products/{product_id}/rename", response_class=HTMLResponse)
    async def rename_product(request: Request, product_id: str) -> Response:
        check_same_origin(request)
        product = store.get_product(product_id)
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found.")
        form = await request.form()
        name = str(form.get("name", ""))
        submitted_description = form.get("description")
        description = (
            str(submitted_description)
            if submitted_description is not None
            else product.description
        )
        try:
            product = store.rename_product(product_id, name, description)
        except ValueError as exc:
            return render_index(
                request,
                rename_error=str(exc),
                status_code=400,
                open_rename_dialog=True,
                rename_action_url=f"/products/{product.id}/rename",
                rename_product_name=name,
                rename_product_description=description,
            )
        return RedirectResponse(url="/", status_code=303)

    @app.post("/products/{product_id}/delete")
    async def delete_product(request: Request, product_id: str) -> Response:
        check_same_origin(request)
        if not store.delete_product(product_id):
            raise HTTPException(status_code=404, detail="Product not found.")
        return RedirectResponse(url="/", status_code=303)

    @app.post("/items/{item_id}/delete", response_class=HTMLResponse)
    async def delete_requirement(request: Request, item_id: str) -> Response:
        check_same_origin(request)
        item = store.get_item(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Requirement not found.")
        if item.kind != "requirement":
            raise HTTPException(
                status_code=400, detail="Only requirements can be deleted this way."
            )
        if not store.delete_requirement(item_id):
            raise HTTPException(status_code=404, detail="Requirement not found.")
        return RedirectResponse(url=f"/items/{item.parent_id}", status_code=303)

    @app.post("/components/{item_id}/delete")
    async def delete_component(request: Request, item_id: str) -> Response:
        check_same_origin(request)
        item = store.get_item(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Component not found.")
        if item.kind != "component":
            raise HTTPException(
                status_code=400, detail="Only components can be deleted this way."
            )
        product_id = item.product_id
        parent_id = item.parent_id
        if not store.delete_component(item_id):
            raise HTTPException(status_code=404, detail="Component not found.")
        if parent_id is not None:
            return RedirectResponse(url=f"/items/{parent_id}", status_code=303)
        return RedirectResponse(url=f"/products/{product_id}", status_code=303)

    @app.post("/items", response_class=HTMLResponse)
    async def create_item(request: Request) -> Response:
        check_same_origin(request)
        form = await request.form()
        product_id = str(form.get("product_id", "")).strip()
        kind = str(form.get("kind", ""))
        parent_id = str(form.get("parent_id", "")).strip() or None
        title = str(form.get("title", ""))
        short_name = str(form.get("short_name", "")).strip() or None
        subtype = str(form.get("subtype", "")).strip() or "software"
        focus = str(form.get("focus", "")).strip() or "requirements"
        function_name = str(form.get("function_name", "")).strip() or None
        allocated_to = str(form.get("allocated_to", "")).strip() or None
        verification_method = (
            str(form.get("verification_method", "")).strip() or None
        )
        result = str(form.get("result", "")).strip() or None
        return_to_parent = str(form.get("return_to_parent", "")) == "true"
        product = store.get_product(product_id)
        if product is None:
            raise HTTPException(status_code=400, detail="Choose a valid product.")
        try:
            item = store.create_item(
                title=title,
                kind=kind,
                parent_id=parent_id,
                short_name=short_name,
                subtype=subtype,
                focus=focus,
                product_id=product_id,
                function_name=function_name,
                allocated_to=allocated_to,
                verification_method=verification_method,
                result=result,
            )
        except ValueError as exc:
            if kind in {"component", "requirement"} and parent_id is not None:
                parent = store.get_item(parent_id)
                if (
                    parent is not None
                    and parent.kind == "component"
                    and parent.product_id == product_id
                ):
                    return render_item(
                        request,
                        parent,
                        error=str(exc),
                        status_code=400,
                        open_create_requirement_dialog=True,
                        create_child_kind=kind,
                        create_child_title=title,
                        create_child_short_name=short_name or "",
                        create_child_subtype=subtype,
                        create_child_focus=focus,
                        create_child_function_name=function_name or "",
                        create_child_allocated_to=allocated_to or "",
                        create_child_verification_method=verification_method or "",
                        create_child_result=result or "",
                    )
            return render_product(
                request,
                product,
                error=str(exc),
                status_code=400,
                open_create_item_dialog=kind == "component",
            )
        if item.kind == "component" and return_to_parent and item.parent_id is not None:
            return RedirectResponse(url=f"/items/{item.parent_id}", status_code=303)
        return RedirectResponse(url=f"/items/{item.id}", status_code=303)

    @app.get("/items/{item_id}", response_class=HTMLResponse)
    async def show_item(request: Request, item_id: str) -> HTMLResponse:
        item = store.get_item(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Item not found.")
        return render_item(request, item)

    @app.post("/items/{item_id}/details", response_class=HTMLResponse)
    async def update_item_details(request: Request, item_id: str) -> Response:
        check_same_origin(request)
        item = store.get_item(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Item not found.")
        if item.kind != "component":
            raise HTTPException(
                status_code=400, detail="Only components have component details."
            )
        form = await request.form()
        title = str(form.get("title", "")).strip()
        short_name = str(form.get("short_name", "")).strip()
        subtype = str(form.get("subtype", "")).strip() or item.subtype or "software"
        focus = str(form.get("focus", "")).strip() or item.focus or "requirements"
        parent_id = str(form.get("parent_id", item.parent_id or "")).strip() or None
        try:
            updated_item = store.update_component_details(
                item_id=item_id,
                short_name=short_name or None,
                subtype=subtype,
                focus=focus,
                title=title,
                parent_id=parent_id,
            )
        except ValueError as exc:
            if item.parent_id is not None:
                parent = store.get_item(item.parent_id)
                if parent is None or parent.kind != "component":
                    raise HTTPException(
                        status_code=500, detail="The component's parent is missing."
                    ) from exc
                return render_item(
                    request,
                    parent,
                    details_error=str(exc),
                    status_code=400,
                    open_edit_component_dialog=True,
                    edit_component_url=f"/items/{item.id}/details",
                    edit_component_title=title,
                    edit_component_short_name=short_name,
                    edit_component_subtype=subtype,
                    edit_component_focus=focus,
                    edit_component_parent_id=parent_id or "",
                )
            product = store.get_product(item.product_id or "")
            if product is None:
                raise HTTPException(
                    status_code=500, detail="The component's product is missing."
                ) from exc
            return render_product(
                request,
                product,
                details_error=str(exc),
                status_code=400,
                open_edit_component_dialog=True,
                edit_component_url=f"/items/{item.id}/details",
                edit_component_title=title,
                edit_component_short_name=short_name,
                edit_component_subtype=subtype,
                edit_component_focus=focus,
                edit_component_parent_id=parent_id or "",
            )
        if updated_item.parent_id is not None:
            return RedirectResponse(
                url=f"/items/{updated_item.parent_id}", status_code=303
            )
        return RedirectResponse(
            url=f"/products/{updated_item.product_id}", status_code=303
        )

    @app.post("/items/{item_id}/requirement-details", response_class=HTMLResponse)
    async def update_requirement_details(request: Request, item_id: str) -> Response:
        check_same_origin(request)
        item = store.get_item(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Item not found.")
        if item.kind != "requirement":
            raise HTTPException(
                status_code=400, detail="Only requirements can be assigned a function."
            )
        form = await request.form()
        function_name = str(form.get("function_name", "")).strip() or None
        allocated_to = str(form.get("allocated_to", "")).strip() or None
        verification_method = (
            str(form.get("verification_method", "")).strip() or None
        )
        result = str(form.get("result", "")).strip() or None
        return_to_parent = str(form.get("return_to_parent", "")) == "true"
        trace_target_ids = [
            str(target_id) for target_id in form.getlist("trace_target_ids")
        ]
        try:
            store.update_requirement_details(
                item_id,
                function_name,
                allocated_to,
                verification_method,
                result,
                trace_target_ids,
            )
        except ValueError as exc:
            if return_to_parent and item.parent_id is not None:
                parent = store.get_item(item.parent_id)
                if parent is None or parent.kind != "component":
                    raise HTTPException(
                        status_code=500, detail="The requirement's parent is missing."
                    ) from exc
                return render_item(
                    request,
                    parent,
                    requirement_details_error=str(exc),
                    status_code=400,
                    open_edit_requirement_dialog=True,
                    edit_requirement_url=f"/items/{item.id}/requirement-details",
                    edit_requirement_function_name=function_name or "",
                    edit_requirement_allocated_to=allocated_to or "",
                    edit_requirement_verification_method=verification_method or "",
                    edit_requirement_result=result or "",
                    edit_requirement_id=item.id,
                    edit_requirement_trace_target_ids=trace_target_ids,
                )
            return render_item(request, item, error=str(exc), status_code=400)
        if return_to_parent and item.parent_id is not None:
            return RedirectResponse(url=f"/items/{item.parent_id}", status_code=303)
        return RedirectResponse(url=f"/items/{item.id}", status_code=303)

    @app.post("/items/{item_id}/document", response_class=HTMLResponse)
    async def update_document(request: Request, item_id: str) -> Response:
        check_same_origin(request)
        item = store.get_item(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Item not found.")
        form = await request.form()
        document = str(form.get("document", ""))
        try:
            store.save_markdown(item_id, document)
        except ValueError as exc:
            return render_item(request, item, error=str(exc), status_code=400)
        return RedirectResponse(url=f"/items/{item.id}", status_code=303)

    return app


app = create_app()
