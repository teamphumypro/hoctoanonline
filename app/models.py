from sqlalchemy import Column, Integer, String, Text, Boolean, Float, DateTime
from sqlalchemy.sql import func
from .db import Base

class Exam(Base):
    __tablename__ = "exams"

    id = Column(Integer, primary_key=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, default="")
    duration_minutes = Column(Integer, default=45)
    document_html = Column(Text, default="")
    ast_json = Column(Text, default='{"type":"document","children":[]}')
    questions_json = Column(Text, default="[]")
    published = Column(Boolean, default=False)
    show_solutions = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class Submission(Base):
    __tablename__ = "submissions"

    id = Column(Integer, primary_key=True)
    exam_id = Column(Integer, nullable=False)
    student_name = Column(String(255), nullable=False)
    answers_json = Column(Text, default="{}")
    score = Column(Float, default=0)
    max_score = Column(Float, default=0)
    grading_json = Column(Text, default="{}")
    submitted_at = Column(DateTime(timezone=True), server_default=func.now())
