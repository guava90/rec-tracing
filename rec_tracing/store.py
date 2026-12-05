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


@dataclass
class Item:
    id: str
    title: str
    kind: str
    parent_id: str | None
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
                CREATE TABLE IF NOT EXISTS items (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
                    kind TEXT NOT NULL CHECK(kind IN ('component', 'requirement')),
                    parent_id TEXT REFERENCES items(id) ON DELETE CASCADE,
                    CHECK(kind != 'requirement' OR parent_id IS NOT NULL)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS items_parent_id_idx ON items(parent_id)"
            )

    def create_item(
        self, title: str, kind: str, parent_id: str | None = None
    ) -> Item:
        title = title.strip()
        if not title:
            raise ValueError("Enter a title.")
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"Titles must be {MAX_TITLE_LENGTH} characters or fewer.")
        if kind not in {"component", "requirement"}:
            raise ValueError("Choose a component or requirement.")
        if kind == "requirement" and parent_id is None:
            raise ValueError("Requirements must belong to a component.")
        if parent_id is not None:
            parent = self.get_item(parent_id)
            if parent is None:
                raise ValueError("The selected parent does not exist.")
            if parent.kind != "component":
                raise ValueError("Items can only be placed under a component.")

        item = Item(
            id=str(uuid.uuid4()),
            title=title,
            kind=kind,
            parent_id=parent_id,
        )
        document_path = self._document_path(item.id)
        document_path.write_text("", encoding="utf-8")
        try:
            with self._connection() as connection:
                connection.execute(
                    "INSERT INTO items (id, title, kind, parent_id) VALUES (?, ?, ?, ?)",
                    (item.id, item.title, item.kind, item.parent_id),
                )
        except sqlite3.Error:
            document_path.unlink(missing_ok=True)
            raise
        return item

    def get_item(self, item_id: str) -> Item | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id, title, kind, parent_id FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()
        if row is None:
            return None
        return Item(
            id=row["id"],
            title=row["title"],
            kind=row["kind"],
            parent_id=row["parent_id"],
        )

    def list_items(self) -> list[Item]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, title, kind, parent_id FROM items "
                "ORDER BY title COLLATE NOCASE, id"
            ).fetchall()
        return [
            Item(
                id=row["id"],
                title=row["title"],
                kind=row["kind"],
                parent_id=row["parent_id"],
            )
            for row in rows
        ]

    def list_tree(self) -> list[Item]:
        items = {item.id: item for item in self.list_items()}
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
