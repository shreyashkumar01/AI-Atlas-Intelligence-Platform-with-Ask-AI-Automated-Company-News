from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import AskRequest, AskResponse
from ..services.ask_service import ask as ask_service_ask

router = APIRouter(tags=["ask"])


@router.post("/ask", response_model=AskResponse)
def ask(payload: AskRequest, db: Session = Depends(get_db)):
    result = ask_service_ask(db, payload.question)
    return AskResponse(**result)
