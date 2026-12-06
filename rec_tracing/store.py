from __future__ import annotations

import os
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator


MAX_MARKDOWN_BYTES = 1_000_000
MAX_TITLE_LENGTH = 200
MAX_SHORT_NAME_LENGTH = 32
COMPONENT_SUBTYPES = {"software", "documentation"}
COMPONENT_FOCI = {"requirements", "design", "code"}


@dataclass
class Product:
    id: str
    name: str


@dataclass
class Item:
    id: str
    title: str
    kind: str
    parent_id: str | None
    product_id: str | None = None
    short_name: str | None = None
    subtype: str | None = None
    focus: str | None = None
    children: list[Item] = field(default_factory=list)


class CatalogStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.database_path = data_dir / "catalog.sqlite3"
        self.documents_dir = data_dir / "documents"

    def initialize(self) -> None:
        self.documents_dir.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 200)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS items (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
                    kind TEXT NOT NULL CHECK(kind IN ('component', 'requirement')),
                    parent_id TEXT REFERENCES items(id) ON DELETE CASCADE,
                    product_id TEXT REFERENCES products(id),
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
            existing_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(items)")
            }
            if "short_name" not in existing_columns:
                connection.execute("ALTER TABLE items ADD COLUMN short_name TEXT")
            if "subtype" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN subtype TEXT "
                    "CHECK(subtype IS NULL OR subtype IN ('software', 'documentation'))"
                )
                connection.execute(
                    "UPDATE items SET subtype = 'software' WHERE kind = 'component'"
                )
            if "focus" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN focus TEXT "
                    "CHECK(focus IS NULL OR focus IN ('requirements', 'design', 'code'))"
                )
                connection.execute(
                    "UPDATE items SET focus = 'requirements' WHERE kind = 'component'"
                )
            if "product_id" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN product_id TEXT "
                    "REFERENCES products(id)"
                )
            roots = connection.execute(
                "SELECT id FROM items "
                "WHERE kind = 'component' AND parent_id IS NULL AND product_id IS NULL"
            ).fetchall()
            if roots:
                imported_product = Product(
                    id=str(uuid.uuid4()),
                    name="Imported components",
                )
                connection.execute(
                    "INSERT INTO products (id, name) VALUES (?, ?)",
                    (imported_product.id, imported_product.name),
                )
                for root in roots:
                    connection.execute(
                        """
                        WITH RECURSIVE descendants(id) AS (
                            SELECT ?
                            UNION ALL
                            SELECT items.id
                            FROM items
                            JOIN descendants ON items.parent_id = descendants.id
                        )
                        UPDATE items
                        SET product_id = ?
                        WHERE id IN (SELECT id FROM descendants)
                        """,
                        (root["id"], imported_product.id),
                    )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS items_parent_id_idx ON items(parent_id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS items_product_id_idx ON items(product_id)"
            )

    def create_product(self, name: str) -> Product:
        name = self._validate_product_name(name)
        product = Product(id=str(uuid.uuid4()), name=name)
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO products (id, name) VALUES (?, ?)",
                (product.id, product.name),
            )
        return product

    def rename_product(self, product_id: str, name: str) -> Product:
        product = self.get_product(product_id)
        if product is None:
            raise KeyError(product_id)
        name = self._validate_product_name(name)
        with self._connection() as connection:
            connection.execute(
                "UPDATE products SET name = ? WHERE id = ?",
                (name, product_id),
            )
        return Product(id=product.id, name=name)

    def delete_product(self, product_id: str) -> bool:
        with self._connection() as connection:
            product = connection.execute(
                "SELECT id FROM products WHERE id = ?", (product_id,)
            ).fetchone()
            if product is None:
                return False
            item_rows = connection.execute(
                "SELECT id FROM items WHERE product_id = ?", (product_id,)
            ).fetchall()
            connection.execute("DELETE FROM items WHERE product_id = ?", (product_id,))
            connection.execute("DELETE FROM products WHERE id = ?", (product_id,))

        for item in item_rows:
            self._document_path(item["id"]).unlink(missing_ok=True)
        return True

    def get_product(self, product_id: str) -> Product | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id, name FROM products WHERE id = ?", (product_id,)
            ).fetchone()
        if row is None:
            return None
        return Product(id=row["id"], name=row["name"])

    def list_products(self) -> list[Product]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, name FROM products ORDER BY name COLLATE NOCASE, id"
            ).fetchall()
        return [Product(id=row["id"], name=row["name"]) for row in rows]

    def create_item(
        self,
        title: str,
        kind: str,
        parent_id: str | None = None,
        short_name: str | None = None,
        subtype: str = "software",
        focus: str = "requirements",
        product_id: str | None = None,
    ) -> Item:
        title = title.strip()
        if not title:
            raise ValueError("Enter a title.")
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Titles must be {MAX_TITLE_LENGTH} characters or fewer.")
        if kind not in {"component", "requirement"}:
            raise ValueError("Choose a component or requirement.")
        if short_name is not None:
            short_name = short_name.strip() or None
            if short_name is not None and len(short_name) > MAX_SHORT_NAME_LENGTH:
                raise ValueError(
                    f"Short names must be {MAX_SHORT_NAME_LENGTH} characters or fewer."
                )
        if kind == "component":
            self._validate_component_details(subtype, focus)
        if kind == "requirement" and parent_id is None:
            raise ValueError("Requirements must belong to a component.")
        parent: Item | None = None
        if parent_id is not None:
            parent = self.get_item(parent_id)
            if parent is None:
                raise ValueError("The selected parent does not exist.")
            if parent.kind != "component":
                raise ValueError("Items can only be placed under a component.")
            if product_id is not None and product_id != parent.product_id:
                raise ValueError("The item must belong to its parent component's product.")
            product_id = parent.product_id
        if product_id is None:
            raise ValueError("Choose a product for this component.")
        if self.get_product(product_id) is None:
            raise ValueError("The selected product does not exist.")

        item = Item(
            id=str(uuid.uuid4()),
            title=title,
            kind=kind,
            parent_id=parent_id,
            product_id=product_id,
            short_name=short_name if kind == "component" else None,
            subtype=subtype if kind == "component" else None,
            focus=focus if kind == "component" else None,
        )
        document_path = self._document_path(item.id)
        document_path.write_text("", encoding="utf-8")
        try:
            with self._connection() as connection:
                connection.execute(
                    "INSERT INTO items "
                    "(id, title, kind, parent_id, product_id, short_name, subtype, focus) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        item.id,
                        item.title,
                        item.kind,
                        item.parent_id,
                        item.product_id,
                        item.short_name,
                        item.subtype,
                        item.focus,
                    ),
                )
        except sqlite3.Error:
            document_path.unlink(missing_ok=True)
            raise
        return item

    def get_item(self, item_id: str) -> Item | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id, title, kind, parent_id, product_id, "
                "short_name, subtype, focus "
                "FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()
        if row is None:
            return None
        return Item(
            id=row["id"],
            title=row["title"],
            kind=row["kind"],
            parent_id=row["parent_id"],
            product_id=row["product_id"],
            short_name=row["short_name"],
            subtype=row["subtype"],
            focus=row["focus"],
        )

    def list_items(self, product_id: str | None = None) -> list[Item]:
        with self._connection() as connection:
            if product_id is None:
                rows = connection.execute(
                    "SELECT id, title, kind, parent_id, product_id, "
                    "short_name, subtype, focus FROM items "
                    "ORDER BY title COLLATE NOCASE, id"
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT id, title, kind, parent_id, product_id, "
                    "short_name, subtype, focus FROM items "
                    "WHERE product_id = ? ORDER BY title COLLATE NOCASE, id",
                    (product_id,),
                ).fetchall()
        return [
            Item(
                id=row["id"],
                title=row["title"],
                kind=row["kind"],
                parent_id=row["parent_id"],
                product_id=row["product_id"],
                short_name=row["short_name"],
                subtype=row["subtype"],
                focus=row["focus"],
            )
            for row in rows
        ]

    def update_component_details(
        self,
        item_id: str,
        short_name: str | None,
        subtype: str,
        focus: str,
    ) -> Item:
        item = self.get_item(item_id)
        if item is None:
            raise KeyError(item_id)
        if item.kind != "component":
            raise ValueError("Only components have component details.")
        if short_name is not None:
            short_name = short_name.strip() or None
            if short_name is not None and len(short_name) > MAX_SHORT_NAME_LENGTH:
                raise ValueError(
                    f"Short names must be {MAX_SHORT_NAME_LENGTH} characters or fewer."
                )
        self._validate_component_details(subtype, focus)
        with self._connection() as connection:
            connection.execute(
                "UPDATE items SET short_name = ?, subtype = ?, focus = ? WHERE id = ?",
                (short_name, subtype, focus, item_id),
            )
        updated = self.get_item(item_id)
        if updated is None:
            raise RuntimeError("The component disappeared while updating its details.")
        return updated

    def list_tree(self, product_id: str) -> list[Item]:
        items = {
            item.id: item for item in self.list_items(product_id=product_id)
        }
        roots: list[Item] = []
        for item in items.values():
            if item.parent_id is None:
                roots.append(item)
            else:
                parent = items.get(item.parent_id)
                if parent is not None:
                    parent.children.append(item)
        return roots

    def read_markdown(self, item_id: str) -> str:
        if self.get_item(item_id) is None:
            raise KeyError(item_id)
        return self._document_path(item_id).read_text(encoding="utf-8")

    def save_markdown(self, item_id: str, content: str) -> None:
        if self.get_item(item_id) is None:
            raise KeyError(item_id)
        if len(content.encode("utf-8")) > MAX_MARKDOWN_BYTES:
            raise ValueError(
                f"Markdown documents must be {MAX_MARKDOWN_BYTES} bytes or smaller."
            )

        destination = self._document_path(item_id)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.documents_dir,
            prefix=f".{item_id}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)
        try:
            os.replace(temporary_path, destination)
        except OSError:
            temporary_path.unlink(missing_ok=True)
            raise

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _document_path(self, item_id: str) -> Path:
        return self.documents_dir / f"{item_id}.md"

    @staticmethod
    def _validate_product_name(name: str) -> str:
        name = name.strip()
        if not name:
            raise ValueError("Enter a product name.")
        if len(name) > MAX_TITLE_LENGTH:
            raise ValueError(
                f"Product names must be {MAX_TITLE_LENGTH} characters or fewer."
            )
        return name

    @staticmethod
    def _validate_component_details(subtype: str, focus: str) -> None:
        if subtype not in COMPONENT_SUBTYPES:
            raise ValueError("Choose a software or documentation component.")
        if focus not in COMPONENT_FOCI:
            raise ValueError(
                "Choose requirements, design, or code as the component focus."
            )
