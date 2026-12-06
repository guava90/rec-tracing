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
MAX_PRODUCT_DESCRIPTION_LENGTH = 2_000
MAX_SHORT_NAME_LENGTH = 32
MAX_FUNCTION_NAME_LENGTH = 100
MAX_REQUIREMENT_TEXT_LENGTH = 500
COMPONENT_SUBTYPES = {"software", "documentation", "container"}
COMPONENT_FOCI = {"requirements", "design", "code"}


@dataclass
class Product:
    id: str
    name: str
    description: str = ""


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
    function_name: str | None = None
    allocated_to: str | None = None
    verification_method: str | None = None
    result: str | None = None
    requirement_serial: int | None = None
    requirement_identifier: str | None = None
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
                    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 200),
                    description TEXT NOT NULL DEFAULT ''
                )
                """
            )
            product_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(products)")
            }
            if "description" not in product_columns:
                connection.execute(
                    "ALTER TABLE products ADD COLUMN description TEXT NOT NULL DEFAULT ''"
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
                        subtype IS NULL OR
                        subtype IN ('software', 'documentation', 'container')
                    ),
                    focus TEXT CHECK(
                        focus IS NULL OR focus IN ('requirements', 'design', 'code')
                    ),
                    function_name TEXT CHECK(
                        function_name IS NULL OR
                        length(function_name) BETWEEN 1 AND 100
                    ),
                    allocated_to TEXT CHECK(
                        allocated_to IS NULL OR
                        length(allocated_to) BETWEEN 1 AND 500
                    ),
                    verification_method TEXT CHECK(
                        verification_method IS NULL OR
                        length(verification_method) BETWEEN 1 AND 500
                    ),
                    result TEXT CHECK(result IS NULL OR length(result) BETWEEN 1 AND 500),
                    requirement_serial INTEGER CHECK(
                        requirement_serial IS NULL OR requirement_serial > 0
                    ),
                    requirement_identifier TEXT,
                    CHECK(kind != 'requirement' OR parent_id IS NOT NULL)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS requirement_counters (
                    component_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
                    next_serial INTEGER NOT NULL CHECK(next_serial > 0)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS requirement_traces (
                    source_requirement_id TEXT NOT NULL
                        REFERENCES items(id) ON DELETE CASCADE,
                    target_requirement_id TEXT NOT NULL
                        REFERENCES items(id) ON DELETE CASCADE,
                    PRIMARY KEY (source_requirement_id, target_requirement_id),
                    CHECK(source_requirement_id != target_requirement_id)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS requirement_traces_target_id_idx "
                "ON requirement_traces(target_requirement_id)"
            )
            existing_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(items)")
            }
            if "short_name" not in existing_columns:
                connection.execute("ALTER TABLE items ADD COLUMN short_name TEXT")
            if "subtype" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN subtype TEXT "
                    "CHECK(subtype IS NULL OR "
                    "subtype IN ('software', 'documentation', 'container'))"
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
            if "function_name" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN function_name TEXT "
                    "CHECK(function_name IS NULL OR length(function_name) BETWEEN 1 AND 100)"
                )
            if "allocated_to" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN allocated_to TEXT "
                    "CHECK(allocated_to IS NULL OR length(allocated_to) BETWEEN 1 AND 500)"
                )
            if "verification_method" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN verification_method TEXT "
                    "CHECK(verification_method IS NULL OR "
                    "length(verification_method) BETWEEN 1 AND 500)"
                )
            if "result" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN result TEXT "
                    "CHECK(result IS NULL OR length(result) BETWEEN 1 AND 500)"
                )
            if "requirement_serial" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN requirement_serial INTEGER "
                    "CHECK(requirement_serial IS NULL OR requirement_serial > 0)"
                )
            if "requirement_identifier" not in existing_columns:
                connection.execute(
                    "ALTER TABLE items ADD COLUMN requirement_identifier TEXT"
                )
            missing_identifiers = connection.execute(
                "SELECT id, parent_id, requirement_serial, requirement_identifier "
                "FROM items WHERE kind = 'requirement' AND "
                "(requirement_serial IS NULL OR requirement_identifier IS NULL) "
                "ORDER BY parent_id, id"
            ).fetchall()
            serials_by_component: dict[str, int] = {}
            for row in connection.execute(
                "SELECT parent_id, MAX(requirement_serial) AS max_serial "
                "FROM items WHERE kind = 'requirement' AND requirement_serial IS NOT NULL "
                "GROUP BY parent_id"
            ):
                serials_by_component[row["parent_id"]] = row["max_serial"]
            component_names: dict[str, str] = {}
            for row in missing_identifiers:
                component_id = row["parent_id"]
                component_name = component_names.get(component_id)
                if component_name is None:
                    parent = connection.execute(
                        "SELECT title, short_name FROM items WHERE id = ?",
                        (component_id,),
                    ).fetchone()
                    if parent is None:
                        raise RuntimeError(
                            f"Requirement {row['id']} references a missing component."
                        )
                    component_name = parent["short_name"] or parent["title"]
                    component_names[component_id] = component_name
                serial = row["requirement_serial"]
                if serial is None:
                    serial = serials_by_component.get(component_id, 0) + 1
                identifier = row["requirement_identifier"] or (
                    self.format_requirement_identifier(component_name, serial)
                )
                connection.execute(
                    "UPDATE items SET requirement_serial = ?, "
                    "requirement_identifier = ? WHERE id = ?",
                    (serial, identifier, row["id"]),
                )
                serials_by_component[component_id] = max(
                    serials_by_component.get(component_id, 0), serial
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
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "items_requirement_serial_idx ON items(parent_id, requirement_serial) "
                "WHERE kind = 'requirement'"
            )
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "items_requirement_identifier_idx "
                "ON items(parent_id, requirement_identifier) "
                "WHERE kind = 'requirement'"
            )
            connection.execute(
                """
                INSERT INTO requirement_counters (component_id, next_serial)
                SELECT parent_id, MAX(requirement_serial) + 1
                FROM items
                WHERE kind = 'requirement'
                GROUP BY parent_id
                ON CONFLICT(component_id) DO UPDATE SET
                    next_serial = MAX(requirement_counters.next_serial, excluded.next_serial)
                """
            )
        self._migrate_component_subtypes()

    def _migrate_component_subtypes(self) -> None:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = OFF")
        try:
            connection.execute("BEGIN IMMEDIATE")
            schema = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'items'"
            ).fetchone()
            if schema is None or "'container'" in (schema["sql"] or "").lower():
                connection.commit()
                return

            connection.execute(
                """
                CREATE TABLE items_with_container (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
                    kind TEXT NOT NULL CHECK(kind IN ('component', 'requirement')),
                    parent_id TEXT REFERENCES items_with_container(id) ON DELETE CASCADE,
                    product_id TEXT REFERENCES products(id),
                    short_name TEXT,
                    subtype TEXT CHECK(
                        subtype IS NULL OR
                        subtype IN ('software', 'documentation', 'container')
                    ),
                    focus TEXT CHECK(
                        focus IS NULL OR focus IN ('requirements', 'design', 'code')
                    ),
                    function_name TEXT CHECK(
                        function_name IS NULL OR
                        length(function_name) BETWEEN 1 AND 100
                    ),
                    allocated_to TEXT CHECK(
                        allocated_to IS NULL OR
                        length(allocated_to) BETWEEN 1 AND 500
                    ),
                    verification_method TEXT CHECK(
                        verification_method IS NULL OR
                        length(verification_method) BETWEEN 1 AND 500
                    ),
                    result TEXT CHECK(
                        result IS NULL OR length(result) BETWEEN 1 AND 500
                    ),
                    requirement_serial INTEGER CHECK(
                        requirement_serial IS NULL OR requirement_serial > 0
                    ),
                    requirement_identifier TEXT,
                    CHECK(kind != 'requirement' OR parent_id IS NOT NULL)
                )
                """
            )
            connection.execute(
                """
                INSERT INTO items_with_container (
                    id, title, kind, parent_id, product_id, short_name, subtype,
                    focus, function_name, allocated_to, verification_method, result,
                    requirement_serial, requirement_identifier
                )
                SELECT
                    id, title, kind, parent_id, product_id, short_name, subtype,
                    focus, function_name, allocated_to, verification_method, result,
                    requirement_serial, requirement_identifier
                FROM items
                """
            )
            connection.execute("DROP TABLE items")
            connection.execute(
                "ALTER TABLE items_with_container RENAME TO items"
            )
            connection.execute("CREATE INDEX items_parent_id_idx ON items(parent_id)")
            connection.execute("CREATE INDEX items_product_id_idx ON items(product_id)")
            connection.execute(
                "CREATE UNIQUE INDEX items_requirement_serial_idx "
                "ON items(parent_id, requirement_serial) "
                "WHERE kind = 'requirement'"
            )
            connection.execute(
                "CREATE UNIQUE INDEX items_requirement_identifier_idx "
                "ON items(parent_id, requirement_identifier) "
                "WHERE kind = 'requirement'"
            )
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RuntimeError("The subtype migration found invalid references.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.close()

    def create_product(self, name: str, description: str = "") -> Product:
        name = self._validate_product_name(name)
        description = self._validate_product_description(description)
        product = Product(id=str(uuid.uuid4()), name=name, description=description)
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO products (id, name, description) VALUES (?, ?, ?)",
                (product.id, product.name, product.description),
            )
        return product

    def rename_product(
        self,
        product_id: str,
        name: str,
        description: str | None = None,
    ) -> Product:
        product = self.get_product(product_id)
        if product is None:
            raise KeyError(product_id)
        name = self._validate_product_name(name)
        if description is None:
            description = product.description
        else:
            description = self._validate_product_description(description)
        with self._connection() as connection:
            connection.execute(
                "UPDATE products SET name = ?, description = ? WHERE id = ?",
                (name, description, product_id),
            )
        return Product(id=product.id, name=name, description=description)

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

    def delete_requirement(self, item_id: str) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT kind FROM items WHERE id = ?", (item_id,)
            ).fetchone()
            if row is None:
                return False
            if row["kind"] != "requirement":
                raise ValueError("Only requirements can be deleted this way.")
            connection.execute("DELETE FROM items WHERE id = ?", (item_id,))
        self._document_path(item_id).unlink(missing_ok=True)
        return True

    def delete_component(self, item_id: str) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT kind FROM items WHERE id = ?", (item_id,)
            ).fetchone()
            if row is None:
                return False
            if row["kind"] != "component":
                raise ValueError("Only components can be deleted this way.")
            item_rows = connection.execute(
                """
                WITH RECURSIVE descendants(id) AS (
                    SELECT id FROM items WHERE id = ?
                    UNION ALL
                    SELECT items.id
                    FROM items JOIN descendants ON items.parent_id = descendants.id
                )
                SELECT id FROM descendants
                """,
                (item_id,),
            ).fetchall()
            connection.execute("DELETE FROM items WHERE id = ?", (item_id,))

        for item in item_rows:
            self._document_path(item["id"]).unlink(missing_ok=True)
        return True

    def get_product(self, product_id: str) -> Product | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id, name, description FROM products WHERE id = ?",
                (product_id,),
            ).fetchone()
        if row is None:
            return None
        return Product(
            id=row["id"],
            name=row["name"],
            description=row["description"],
        )

    def list_products(self) -> list[Product]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, name, description FROM products "
                "ORDER BY name COLLATE NOCASE, id"
            ).fetchall()
        return [
            Product(id=row["id"], name=row["name"], description=row["description"])
            for row in rows
        ]

    def create_item(
        self,
        title: str,
        kind: str,
        parent_id: str | None = None,
        short_name: str | None = None,
        subtype: str = "software",
        focus: str = "requirements",
        product_id: str | None = None,
        function_name: str | None = None,
        allocated_to: str | None = None,
        verification_method: str | None = None,
        result: str | None = None,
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
            if short_name is None:
                raise ValueError("Enter a short name for the component.")
            self._validate_component_details(subtype, focus)
            function_name = None
            allocated_to = None
            verification_method = None
            result = None
        else:
            function_name = self._validate_function_name(function_name)
            allocated_to = self._validate_requirement_text(
                allocated_to, "Allocated to"
            )
            verification_method = self._validate_requirement_text(
                verification_method, "Verification methods"
            )
            result = self._validate_requirement_text(result, "Results")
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
            function_name=function_name,
            allocated_to=allocated_to,
            verification_method=verification_method,
            result=result,
            requirement_serial=None,
            requirement_identifier=None,
        )
        document_path = self._document_path(item.id)
        document_path.write_text("", encoding="utf-8")
        try:
            with self._connection() as connection:
                if item.kind == "requirement":
                    connection.execute("BEGIN IMMEDIATE")
                    counter = connection.execute(
                        "SELECT next_serial FROM requirement_counters "
                        "WHERE component_id = ?",
                        (item.parent_id,),
                    ).fetchone()
                    if counter is None:
                        serial = connection.execute(
                            "SELECT COALESCE(MAX(requirement_serial), 0) + 1 "
                            "FROM items WHERE parent_id = ? AND kind = 'requirement'",
                            (item.parent_id,),
                        ).fetchone()[0]
                        connection.execute(
                            "INSERT INTO requirement_counters "
                            "(component_id, next_serial) VALUES (?, ?)",
                            (item.parent_id, serial + 1),
                        )
                    else:
                        serial = counter["next_serial"]
                        connection.execute(
                            "UPDATE requirement_counters SET next_serial = ? "
                            "WHERE component_id = ?",
                            (serial + 1, item.parent_id),
                        )
                    item.requirement_serial = serial
                    if parent is None:
                        raise RuntimeError(
                            f"Requirement {item.id} has no parent component."
                        )
                    item.requirement_identifier = self.format_requirement_identifier(
                        parent.short_name or parent.title,
                        item.requirement_serial,
                    )
                connection.execute(
                    "INSERT INTO items "
                    "(id, title, kind, parent_id, product_id, short_name, subtype, "
                    "focus, function_name, allocated_to, verification_method, result, "
                    "requirement_serial, requirement_identifier) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        item.id,
                        item.title,
                        item.kind,
                        item.parent_id,
                        item.product_id,
                        item.short_name,
                        item.subtype,
                        item.focus,
                        item.function_name,
                        item.allocated_to,
                        item.verification_method,
                        item.result,
                        item.requirement_serial,
                        item.requirement_identifier,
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
                "short_name, subtype, focus, function_name, allocated_to, "
                "verification_method, result, requirement_serial, "
                "requirement_identifier "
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
            function_name=row["function_name"],
            allocated_to=row["allocated_to"],
            verification_method=row["verification_method"],
            result=row["result"],
            requirement_serial=row["requirement_serial"],
            requirement_identifier=row["requirement_identifier"],
        )

    def list_items(self, product_id: str | None = None) -> list[Item]:
        with self._connection() as connection:
            if product_id is None:
                rows = connection.execute(
                    "SELECT id, title, kind, parent_id, product_id, "
                    "short_name, subtype, focus, function_name, allocated_to, "
                    "verification_method, result, requirement_serial, "
                    "requirement_identifier FROM items "
                    "ORDER BY title COLLATE NOCASE, id"
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT id, title, kind, parent_id, product_id, "
                    "short_name, subtype, focus, function_name, allocated_to, "
                    "verification_method, result, requirement_serial, "
                    "requirement_identifier FROM items "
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
                function_name=row["function_name"],
                allocated_to=row["allocated_to"],
                verification_method=row["verification_method"],
                result=row["result"],
                requirement_serial=row["requirement_serial"],
                requirement_identifier=row["requirement_identifier"],
            )
            for row in rows
        ]

    def list_component_requirements(self, component_id: str) -> list[Item]:
        component = self.get_item(component_id)
        if component is None:
            raise KeyError(component_id)
        if component.kind != "component":
            raise ValueError("Requirements can only be listed under a component.")
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, title, kind, parent_id,
                       items.product_id, items.short_name, items.subtype,
                       items.focus, items.function_name, items.allocated_to,
                       items.verification_method, items.result,
                       items.requirement_serial, items.requirement_identifier
                FROM items
                WHERE kind = 'requirement' AND parent_id = ?
                ORDER BY CASE WHEN function_name IS NULL THEN 1 ELSE 0 END,
                         function_name COLLATE NOCASE,
                         title COLLATE NOCASE, id
                """,
                (component_id,),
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
                function_name=row["function_name"],
                allocated_to=row["allocated_to"],
                verification_method=row["verification_method"],
                result=row["result"],
                requirement_serial=row["requirement_serial"],
                requirement_identifier=row["requirement_identifier"],
            )
            for row in rows
        ]

    @staticmethod
    def format_requirement_identifier(component_name: str, serial: int) -> str:
        component_code = CatalogStore._component_code(component_name)
        if not component_code:
            component_code = "COMPONENT"
        return f"R-{component_code}-{serial:03d}"

    def update_component_details(
        self,
        item_id: str,
        short_name: str | None,
        subtype: str,
        focus: str,
        title: str | None = None,
        parent_id: str | None = None,
    ) -> Item:
        item = self.get_item(item_id)
        if item is None:
            raise KeyError(item_id)
        if item.kind != "component":
            raise ValueError("Only components have component details.")
        title = item.title if title is None else title.strip()
        if not title:
            raise ValueError("Enter a title.")
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Titles must be {MAX_TITLE_LENGTH} characters or fewer.")
        short_name = short_name.strip() if short_name is not None else ""
        if not short_name:
            raise ValueError("Enter a short name for the component.")
        if len(short_name) > MAX_SHORT_NAME_LENGTH:
            raise ValueError(
                f"Short names must be {MAX_SHORT_NAME_LENGTH} characters or fewer."
            )
        self._validate_component_details(subtype, focus)
        with self._connection() as connection:
            if parent_id is not None:
                parent = connection.execute(
                    "SELECT kind, product_id FROM items WHERE id = ?",
                    (parent_id,),
                ).fetchone()
                if parent is None or parent["kind"] != "component":
                    raise ValueError("Choose an existing component as the parent.")
                if parent["product_id"] != item.product_id:
                    raise ValueError("The parent must belong to the same product.")
                if parent_id == item_id:
                    raise ValueError("A component cannot be its own parent.")
                is_descendant = connection.execute(
                    """
                    WITH RECURSIVE descendants(id) AS (
                        SELECT id FROM items WHERE parent_id = ?
                        UNION
                        SELECT items.id
                        FROM items
                        JOIN descendants ON items.parent_id = descendants.id
                    )
                    SELECT 1 FROM descendants WHERE id = ?
                    """,
                    (item_id, parent_id),
                ).fetchone()
                if is_descendant is not None:
                    raise ValueError(
                        "A component cannot be placed under one of its descendants."
                    )
            connection.execute(
                "UPDATE items SET title = ?, short_name = ?, subtype = ?, focus = ?, "
                "parent_id = ? "
                "WHERE id = ?",
                (title, short_name, subtype, focus, parent_id, item_id),
            )
            traced_requirements = connection.execute(
                """
                WITH RECURSIVE subtree(id) AS (
                    SELECT ?
                    UNION
                    SELECT items.id
                    FROM items
                    JOIN subtree ON items.parent_id = subtree.id
                    WHERE items.kind = 'component'
                )
                SELECT requirements.parent_id AS component_id,
                       requirement_traces.target_requirement_id
                FROM subtree
                JOIN items AS requirements
                    ON requirements.parent_id = subtree.id
                    AND requirements.kind = 'requirement'
                JOIN requirement_traces
                    ON requirement_traces.source_requirement_id = requirements.id
                """,
                (item_id,),
            ).fetchall()
            for trace in traced_requirements:
                available_ids = self._traceable_requirement_ids(
                    connection, trace["component_id"]
                )
                if trace["target_requirement_id"] not in available_ids:
                    raise ValueError(
                        "This change would make existing requirement traces invalid. "
                        "Update those traces first."
                    )
        updated = self.get_item(item_id)
        if updated is None:
            raise RuntimeError("The component disappeared while updating its details.")
        return updated

    @staticmethod
    def _traceable_requirement_ids(
        connection: sqlite3.Connection, component_id: str
    ) -> set[str]:
        return {
            row["id"]
            for row in connection.execute(
                """
                WITH RECURSIVE ancestors(id, parent_id) AS (
                    SELECT id, parent_id
                    FROM items
                    WHERE id = ? AND kind = 'component'
                    UNION ALL
                    SELECT parent.id, parent.parent_id
                    FROM items AS parent
                    JOIN ancestors ON parent.id = ancestors.parent_id
                    WHERE parent.kind = 'component'
                )
                SELECT requirements.id
                FROM ancestors
                JOIN items AS requirements
                    ON requirements.parent_id = ancestors.id
                    AND requirements.kind = 'requirement'
                """,
                (component_id,),
            )
        }

    def list_traceable_requirements(self, component_id: str) -> list[Item]:
        component = self.get_item(component_id)
        if component is None:
            raise KeyError(component_id)
        if component.kind != "component":
            raise ValueError("Requirements can only be traced from a component.")
        with self._connection() as connection:
            target_ids = self._traceable_requirement_ids(connection, component_id)
        requirements = [
            requirement
            for target_id in target_ids
            if (requirement := self.get_item(target_id)) is not None
        ]
        return sorted(
            requirements,
            key=lambda requirement: (
                requirement.requirement_identifier or "",
                requirement.id,
            ),
        )

    def list_requirement_traces(self, requirement_id: str) -> list[Item]:
        with self._connection() as connection:
            target_ids = [
                row["target_requirement_id"]
                for row in connection.execute(
                    "SELECT target_requirement_id FROM requirement_traces "
                    "WHERE source_requirement_id = ? "
                    "ORDER BY target_requirement_id",
                    (requirement_id,),
                )
            ]
        requirements = [
            requirement
            for target_id in target_ids
            if (requirement := self.get_item(target_id)) is not None
        ]
        return sorted(
            requirements,
            key=lambda requirement: (
                requirement.requirement_identifier or "",
                requirement.id,
            ),
        )

    def list_requirements_tracing_to(self, requirement_id: str) -> list[Item]:
        with self._connection() as connection:
            source_ids = [
                row["source_requirement_id"]
                for row in connection.execute(
                    "SELECT source_requirement_id FROM requirement_traces "
                    "WHERE target_requirement_id = ? "
                    "ORDER BY source_requirement_id",
                    (requirement_id,),
                )
            ]
        requirements = [
            requirement
            for source_id in source_ids
            if (requirement := self.get_item(source_id)) is not None
        ]
        return sorted(
            requirements,
            key=lambda requirement: (
                requirement.requirement_identifier or "",
                requirement.id,
            ),
        )

    def update_requirement_details(
        self,
        item_id: str,
        function_name: str | None,
        allocated_to: str | None,
        verification_method: str | None,
        result: str | None,
        trace_target_ids: list[str] | None = None,
    ) -> Item:
        item = self.get_item(item_id)
        if item is None:
            raise KeyError(item_id)
        if item.kind != "requirement":
            raise ValueError("Only requirements have requirement details.")
        function_name = self._validate_function_name(function_name)
        allocated_to = self._validate_requirement_text(allocated_to, "Allocated to")
        verification_method = self._validate_requirement_text(
            verification_method, "Verification methods"
        )
        result = self._validate_requirement_text(result, "Results")
        if trace_target_ids is not None:
            if item.parent_id is None:
                raise ValueError("Requirements must belong to a component.")
            available_ids = {
                requirement.id
                for requirement in self.list_traceable_requirements(item.parent_id)
                if requirement.id != item_id
            }
            invalid_targets = set(trace_target_ids) - available_ids
            if invalid_targets:
                raise ValueError(
                    "Trace links must target requirements in the same component "
                    "branch as the source requirement."
                )
        with self._connection() as connection:
            connection.execute(
                "UPDATE items SET function_name = ?, allocated_to = ?, "
                "verification_method = ?, result = ? WHERE id = ?",
                (function_name, allocated_to, verification_method, result, item_id),
            )
            if trace_target_ids is not None:
                connection.execute(
                    "DELETE FROM requirement_traces WHERE source_requirement_id = ?",
                    (item_id,),
                )
                connection.executemany(
                    "INSERT INTO requirement_traces "
                    "(source_requirement_id, target_requirement_id) VALUES (?, ?)",
                    [
                        (item_id, target_id)
                        for target_id in dict.fromkeys(trace_target_ids)
                    ],
                )
        updated = self.get_item(item_id)
        if updated is None:
            raise RuntimeError("The requirement disappeared while updating its details.")
        return updated

    def list_tree(
        self, product_id: str, *, components_only: bool = False
    ) -> list[Item]:
        items = {
            item.id: item
            for item in self.list_items(product_id=product_id)
            if not components_only or item.kind == "component"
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
    def _validate_product_description(description: str) -> str:
        description = description.strip()
        if len(description) > MAX_PRODUCT_DESCRIPTION_LENGTH:
            raise ValueError(
                "Product descriptions must be "
                f"{MAX_PRODUCT_DESCRIPTION_LENGTH} characters or fewer."
            )
        return description

    @staticmethod
    def _validate_component_details(subtype: str, focus: str) -> None:
        if subtype not in COMPONENT_SUBTYPES:
            raise ValueError("Choose a software, documentation, or container component.")
        if focus not in COMPONENT_FOCI:
            raise ValueError(
                "Choose requirements, design, or code as the component focus."
            )

    @staticmethod
    def _validate_function_name(function_name: str | None) -> str | None:
        if function_name is None:
            return None
        function_name = function_name.strip() or None
        if function_name is not None and len(function_name) > MAX_FUNCTION_NAME_LENGTH:
            raise ValueError(
                f"Function names must be {MAX_FUNCTION_NAME_LENGTH} characters or fewer."
            )
        return function_name

    @staticmethod
    def _validate_requirement_text(value: str | None, field_name: str) -> str | None:
        if value is None:
            return None
        value = value.strip() or None
        if value is not None and len(value) > MAX_REQUIREMENT_TEXT_LENGTH:
            raise ValueError(
                f"{field_name} must be {MAX_REQUIREMENT_TEXT_LENGTH} characters or fewer."
            )
        return value

    @staticmethod
    def _component_code(value: str) -> str:
        characters: list[str] = []
        for character in value:
            if character.isalnum():
                characters.append(character.upper())
            elif characters and characters[-1] != "-":
                characters.append("-")
        return "".join(characters).strip("-")
