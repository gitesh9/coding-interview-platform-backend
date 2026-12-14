"""Problem search: semantic (Weaviate + OpenAI) when configured, else keyword."""
import os
from typing import List

from sqlalchemy import or_
from sqlalchemy.orm import Session

from .db.models.models import Problem

# Empty disables semantic search (e.g. on AWS Lambda, where there is no Weaviate).
WEAVIATE_HOST = os.getenv("WEAVIATE_HOST", "weaviate")
COLLECTION = "ProblemIndex"
LIMIT = 10


def keyword_search(db: Session, query: str) -> List[Problem]:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    return (
        db.query(Problem)
        .filter(or_(
            Problem.title.ilike(pattern, escape="\\"),
            Problem.tags.ilike(pattern, escape="\\"),
            Problem.description.ilike(pattern, escape="\\"),
        ))
        # Title matches first.
        .order_by(Problem.title.ilike(pattern, escape="\\").desc(), Problem.id)
        .limit(LIMIT)
        .all()
    )


def semantic_search(db: Session, query: str) -> List[Problem]:
    """Raises if Weaviate or OpenAI is unavailable."""
    import weaviate
    from weaviate.classes.config import Configure, DataType, Property

    api_key = os.getenv("OPENAI_API_KEY", "")
    with weaviate.connect_to_local(
        host=WEAVIATE_HOST, port=8080, headers={"X-OpenAI-Api-Key": api_key}
    ) as client:
        if not client.collections.exists(COLLECTION):
            client.collections.create(
                name=COLLECTION,
                vectorizer_config=Configure.Vectorizer.text2vec_openai(),
                properties=[
                    Property(name="db_id", data_type=DataType.INT, skip_vectorization=True),
                    Property(name="title", data_type=DataType.TEXT),
                    Property(name="description", data_type=DataType.TEXT),
                    Property(name="tags", data_type=DataType.TEXT),
                ],
            )
        collection = client.collections.get(COLLECTION)
        _index_missing(db, collection)
        hits = collection.query.near_text(query=query, limit=LIMIT)
        ids = [int(hit.properties["db_id"]) for hit in hits.objects]

    by_id = {p.id: p for p in db.query(Problem).filter(Problem.id.in_(ids)).all()}
    return [by_id[i] for i in ids if i in by_id]


def _index_missing(db: Session, collection) -> None:
    from weaviate.util import generate_uuid5

    total = collection.aggregate.over_all(total_count=True).total_count or 0
    if total >= db.query(Problem).count():
        return
    for p in db.query(Problem).all():
        uuid = generate_uuid5(p.id)
        if not collection.data.exists(uuid):
            collection.data.insert(
                uuid=uuid,
                properties={
                    "db_id": p.id,
                    "title": p.title,
                    "description": p.description,
                    "tags": p.tags or "",
                },
            )
