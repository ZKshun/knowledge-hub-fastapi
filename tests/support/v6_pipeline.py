"""Strict identity and timestamp correspondence for the v6 original workflow."""

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from knowledge_hub.modules.documents.storage_models import DocumentRow
from knowledge_hub.modules.reviews.storage_models import ReviewRow


def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def iso(value):
    return utc(value).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Correspondence:
    def __init__(self):
        self.ids = {}
        self.times = {}
        self.rows = {}

    def replace_ids(self, value):
        for original, actual in self.ids.items():
            value = value.replace(original, actual)
        return value

    def bind(self, original, actual):
        key, value = str(original), str(actual)
        assert self.ids.setdefault(key, value) == value

    def date(self, actual, original, key, started, finished):
        if original is None:
            assert actual is None, key
            return
        assert isinstance(actual, datetime), key
        original = original["$date"]
        datetime.fromisoformat(original)
        actual = utc(actual)
        previous = self.times.get(key)
        if previous is not None and previous[0] == original:
            assert previous[1] == actual, key
        else:
            assert started - timedelta(milliseconds=2) <= actual <= finished, (key, actual)
        self.times[key] = original, actual

    def row(self, actual, original, label, started, finished):
        assert set(actual) == set(original), label
        for name, expected in original.items():
            value = actual[name]
            if isinstance(expected, dict) and "$date" in expected:
                self.date(value, expected, (label, name), started, finished)
            elif name in {"id", "document_id", "content_id"}:
                assert str(value) == self.ids[str(expected)], (label, name)
            else:
                assert value == expected, (label, name, value, expected)

    async def storage(self, storage, identity, step, started, finished):
        async with storage.postgres.sessions() as session:
            doc = await session.scalar(select(DocumentRow).where(DocumentRow.id == int(identity)))
            reviews = list(
                (
                    await session.scalars(
                        select(ReviewRow)
                        .where(ReviewRow.document_id == int(identity))
                        .order_by(ReviewRow.id)
                    )
                ).all()
            )
        assert doc is not None
        self.bind(step["postgres"]["content_id"], doc.content_id)
        assert len(reviews) == len(step["reviews"])
        for actual, original in zip(reviews, step["reviews"], strict=True):
            self.bind(original["id"], actual.id)
        doc_row = {
            column.name: getattr(doc, column.name) for column in DocumentRow.__table__.columns
        }
        self.row(doc_row, step["postgres"], (identity, "document"), started, finished)
        self.rows[str(doc.id)] = doc_row
        for actual, original in zip(reviews, step["reviews"], strict=True):
            row = {
                column.name: getattr(actual, column.name) for column in ReviewRow.__table__.columns
            }
            self.row(row, original, (str(actual.id), "review"), started, finished)
            self.rows[str(actual.id)] = row
        mongo = await storage.collection.find_one({"documentId": identity})
        assert mongo is not None
        expected = step["mongo"]
        assert str(mongo["_id"]) == doc.content_id
        assert mongo["documentId"] == identity
        # These are the previously accepted v1 recovery bookkeeping fields only.
        assert set(mongo) - {"operationId", "creationFence"} == set(expected)
        for key in expected:
            if key in {"_id", "documentId"}:
                continue
            if key in {"createdAt", "updatedAt"}:
                self.date(mongo[key], expected[key], (identity, "mongo", key), started, finished)
            else:
                assert mongo[key] == expected[key], key

    def response(self, actual, original, row=None):
        if isinstance(original, dict):
            assert isinstance(actual, dict) and set(actual) == set(original)
            row = self.rows.get(str(actual.get("id")), row)
            for key, expected in original.items():
                if (
                    key in {"createdAt", "updatedAt", "publishTime", "reviewedAt"}
                    and expected is not None
                ):
                    assert row is not None
                    column = re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()
                    assert actual[key] == iso(row[column]), key
                else:
                    self.response(actual[key], expected, row)
        elif isinstance(original, list):
            assert isinstance(actual, list) and len(actual) == len(original)
            for value, expected in zip(actual, original, strict=True):
                self.response(value, expected)
        elif isinstance(original, str):
            assert actual == self.replace_ids(original), (actual, original)
        else:
            assert type(actual) is type(original) and actual == original
