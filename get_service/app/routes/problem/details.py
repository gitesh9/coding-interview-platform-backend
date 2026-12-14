from fastapi import APIRouter
from fastapi.responses import JSONResponse
from fastapi import Depends
from sqlalchemy.orm import Session
from ...db.session import SessionLocal
from ...db.models.models import Problem, UserProblemStatus, UserProblemStatusEnum
from ...db.schemas.schemas import (
    ApiDifficulty,
    ProblemDetailSchema,
    ExampleSchema,
    TestCaseSchema,
)
from typing import Dict, List, Optional, cast
from ...security import optional_user_id
import json

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

router: APIRouter = APIRouter()

def _to_frontend_problem(problem: Problem, is_solved: Optional[bool] = None) -> ProblemDetailSchema:
    """Convert a DB Problem row to the frontend Problem interface shape."""
    # Map sample_testcases → examples
    examples = [
        ExampleSchema(
            input=tc.input_data or "",
            output=tc.expected_output or "",
            explanation=tc.explanation,
        )
        for tc in (problem.sample_testcases or [])
    ]

    # Map sample_testcases → testCases (frontend TestCase shape)
    test_cases = [
        TestCaseSchema(
            id=tc.id,
            input=tc.input_data or "",
            expectedOutput=tc.expected_output or "",
        )
        for tc in (problem.sample_testcases or [])
    ]

    # constraints: stored as a single string, split into list
    constraints_list: List[str] = []
    if problem.constraints:
        constraints_list = [c.strip() for c in problem.constraints.split("\n") if c.strip()]

    # starterCode: code_templates JSONB → dict
    starter_code: Dict[str, str] = {}
    if problem.code_templates:
        if isinstance(problem.code_templates, str):
            starter_code = json.loads(problem.code_templates)
        else:
            starter_code = problem.code_templates

    # Capitalize difficulty to match frontend ('Easy', 'Medium', 'Hard')
    difficulty = problem.difficulty.value if hasattr(problem.difficulty, 'value') else str(problem.difficulty)

    return ProblemDetailSchema(
        id=problem.id,
        title=problem.title,
        difficulty=cast(ApiDifficulty, difficulty.capitalize()),
        description=problem.description,
        examples=examples,
        constraints=constraints_list,
        starterCode=starter_code,
        testCases=test_cases,
        isSolved=is_solved,
    )


@router.get('/problems/{value}', response_model=ProblemDetailSchema)
def get_problem_details(
    value: str,
    db: Session = Depends(get_db),
    user_id: Optional[int] = Depends(optional_user_id),
):
    query = db.query(Problem)
    if value.isdigit():
        problem_data = query.filter(Problem.id == int(value)).first()
    else:
        problem_data = query.filter(Problem.slug.ilike(value)).first()

    if not problem_data:
        return JSONResponse(
            status_code=404,
            content={"error": 404, "message": "Problem not found"}
        )

    is_solved = None
    if user_id is not None:
        status_row = (
            db.query(UserProblemStatus)
            .filter(
                UserProblemStatus.user_id == user_id,
                UserProblemStatus.problem_id == problem_data.id,
                UserProblemStatus.status == UserProblemStatusEnum.solved,
            )
            .first()
        )
        is_solved = status_row is not None

    return _to_frontend_problem(problem_data, is_solved=is_solved)