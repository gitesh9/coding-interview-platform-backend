from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict

# The API capitalises difficulty; the DB enum stores it lowercase.
ApiDifficulty = Literal["Easy", "Medium", "Hard"]


# ─── Frontend-compatible schemas ─────────────────────────────────────────────

class ExampleSchema(BaseModel):
    input: str
    output: str
    explanation: Optional[str] = None

class TestCaseSchema(BaseModel):
    id: int
    input: str
    expectedOutput: str

class ProblemListItemSchema(BaseModel):
    """Matches frontend ProblemListItem, whose difficulty is a plain string."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    difficulty: str
    tags: Optional[str] = None
    constraints: Optional[str] = None
    description: str
    isSolved: Optional[bool] = None


class ProblemDetailSchema(BaseModel):
    """Matches frontend Problem interface."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    difficulty: ApiDifficulty
    description: str
    examples: List[ExampleSchema] = []
    constraints: List[str] = []
    starterCode: Dict[str, str] = {}
    testCases: List[TestCaseSchema] = []
    isSolved: Optional[bool] = None