from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from ...db.session import SessionLocal
from ...db.models.models import Problem, UserProblemStatus, UserProblemStatusEnum
from ...db.schemas.schemas import ProblemListItemSchema
from ...search import WEAVIATE_HOST, keyword_search, semantic_search
from ...security import optional_user_id
from typing import List, Optional, Set


def _get_solved_problem_ids(db: Session, user_id: int) -> Set[int]:
    rows = (
        db.query(UserProblemStatus.problem_id)
        .filter(
            UserProblemStatus.user_id == user_id,
            UserProblemStatus.status == UserProblemStatusEnum.solved,
        )
        .all()
    )
    return {r[0] for r in rows}


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

router: APIRouter = APIRouter()

def _to_list_item(p: Problem, solved_ids: Set[int]) -> ProblemListItemSchema:
    difficulty = p.difficulty.value if hasattr(p.difficulty, 'value') else str(p.difficulty)
    return ProblemListItemSchema(
        id=p.id,
        slug=p.slug,
        title=p.title,
        difficulty=difficulty.capitalize(),
        tags=p.tags,
        constraints=p.constraints,
        description=p.description,
        isSolved=p.id in solved_ids,
    )

@router.get('/problems-set/', response_model=List[ProblemListItemSchema])
def get_all_problems(
    db: Session = Depends(get_db),
    user_id: Optional[int] = Depends(optional_user_id),
) -> List[ProblemListItemSchema]:
    solved_ids = _get_solved_problem_ids(db, user_id) if user_id else set()
    problems = db.query(Problem).order_by(Problem.id).all()
    return [_to_list_item(p, solved_ids) for p in problems]


@router.get('/problems', response_model=List[ProblemListItemSchema])
def get_search_query(
    value: str = Query(..., min_length=1, max_length=200, description="Search query string"),
    db: Session = Depends(get_db),
    user_id: Optional[int] = Depends(optional_user_id),
) -> List[ProblemListItemSchema]:
    problems = []
    # Semantic search costs OpenAI credit, so anonymous visitors get keyword search.
    if user_id and WEAVIATE_HOST:
        try:
            problems = semantic_search(db, value)
        except Exception as e:
            print(f"Semantic search unavailable, using keyword search: {e}")
    problems = problems or keyword_search(db, value)
    solved_ids = _get_solved_problem_ids(db, user_id) if user_id else set()
    return [_to_list_item(p, solved_ids) for p in problems]
