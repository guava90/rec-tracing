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

    def render_index(
        request: Request,
        error: str | None = None,
        status_code: int = 200,
        open_create_dialog: bool = False,
        rename_error: str | None = None,
        open_rename_dialog: bool = False,
        rename_action_url: str = "",
        rename_product_name: str = "",
    ) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "products": store.list_products(),
                "error": error,
                "open_create_dialog": open_create_dialog,
                "rename_error": rename_error,
                "open_rename_dialog": open_rename_dialog,
                "rename_action_url": rename_action_url,
                "rename_product_name": rename_product_name,
            },
            status_code=status_code,
        )

    def render_product(
        request: Request,
        product: Product,
        error: str | None = None,
        status_code: int = 200,
        open_create_item_dialog: bool = False,
    ) -> HTMLResponse:
        items = store.list_items(product_id=product.id)
        return templates.TemplateResponse(
            request=request,
            name="product.html",
            context={
                "product": product,
                "tree": store.list_tree(product.id),
                "components": [item for item in items if item.kind == "component"],
                "error": error,
                "open_create_item_dialog": open_create_item_dialog,
            },
            status_code=status_code,
        )

    def render_item(
        request: Request,
        item: Item,
        error: str | None = None,
        status_code: int = 200,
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
        return templates.TemplateResponse(
            request=request,
            name="item.html",
            context={
                "item": item,
                "product": product,
                "document": document,
                "rendered_markdown": markdown.render(document),
                "error": error,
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
        try:
            product = store.create_product(str(form.get("name", "")))
        except ValueError as exc:
            return render_index(
                request,
                error=str(exc),
                status_code=400,
                open_create_dialog=True,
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
        try:
            product = store.rename_product(
                product_id,
                str(form.get("name", "")),
            )
        except ValueError as exc:
            return render_index(
                request,
                rename_error=str(exc),
                status_code=400,
                open_rename_dialog=True,
                rename_action_url=f"/products/{product.id}/rename",
                rename_product_name=product.name,
            )
        return RedirectResponse(url="/", status_code=303)

    @app.post("/products/{product_id}/delete")
    async def delete_product(request: Request, product_id: str) -> Response:
        check_same_origin(request)
        if not store.delete_product(product_id):
            raise HTTPException(status_code=404, detail="Product not found.")
        return RedirectResponse(url="/", status_code=303)

    @app.post("/items", response_class=HTMLResponse)
    async def create_item(request: Request) -> Response:
        check_same_origin(request)
        form = await request.form()
        product_id = str(form.get("product_id", "")).strip()
        product = store.get_product(product_id)
        if product is None:
            raise HTTPException(status_code=400, detail="Choose a valid product.")
        try:
            item = store.create_item(
                title=str(form.get("title", "")),
                kind=str(form.get("kind", "")),
                parent_id=str(form.get("parent_id", "")).strip() or None,
                short_name=str(form.get("short_name", "")).strip() or None,
                subtype=str(form.get("subtype", "")).strip() or "software",
                focus=str(form.get("focus", "")).strip() or "requirements",
                product_id=product_id,
            )
        except ValueError as exc:
            return render_product(
                request,
                product,
                error=str(exc),
                status_code=400,
                open_create_item_dialog=True,
            )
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
        try:
            store.update_component_details(
                item_id=item_id,
                short_name=str(form.get("short_name", "")).strip() or None,
                subtype=(
                    str(form.get("subtype", "")).strip()
                    or item.subtype
                    or "software"
                ),
                focus=(
                    str(form.get("focus", "")).strip()
                    or item.focus
                    or "requirements"
                ),
            )
        except ValueError as exc:
            return render_item(request, item, error=str(exc), status_code=400)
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
