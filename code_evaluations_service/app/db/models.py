import enum

from sqlalchemy import Column, DateTime, Enum, Integer, String, Text, func

from .session import Base


class UserProblemStatusEnum(enum.Enum):
    solved = "solved"
    attempted = "attempted"
    not_attempted = "not_attempted"


class HiddenTestcase(Base):
    __tablename__ = "hidden_testcases"
    id = Column(Integer, primary_key=True, autoincrement=True)
    problem_id = Column(Integer, nullable=False, index=True)
    input_data = Column(Text, nullable=False)
    expected_output = Column(Text, nullable=False)


class Submission(Base):
    """This service owns the submissions table; no other service defines it."""

    __tablename__ = "submissions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    problem_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    code = Column(Text, nullable=False)
    language = Column(String, nullable=False)
    status = Column(String, nullable=False)
    runtime = Column(String, nullable=True)
    test_cases_passed = Column(Integer, nullable=True)
    total_test_cases = Column(Integer, nullable=True)
    submitted_at = Column(DateTime(timezone=True), server_default=func.now())


class UserProblemStatus(Base):
    """Owned by get_service (it creates the table); written here on submit."""

    __tablename__ = "user_problem_status"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    problem_id = Column(Integer, index=True)
    status = Column(Enum(UserProblemStatusEnum, name="problem_status"), nullable=False)
    last_updated = Column(DateTime, server_default=func.now(), onupdate=func.now())


OWNED_TABLES = [HiddenTestcase.__table__, Submission.__table__]
