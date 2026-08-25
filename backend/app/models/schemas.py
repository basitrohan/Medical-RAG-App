# Pydantic Request/ response model
from pydantic import BaseModel

class QuestionRequest(BaseModel):
    question: str

class SourceChunk(BaseModel):
    source: str
    page: int

class AnswerResponse(BaseModel):
    answer: str
    sources: list[SourceChunk]
    grounded: bool = True
    unsupported_claims: list[str] = []
    risk_level: str = "routine"