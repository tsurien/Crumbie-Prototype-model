"""/api/v1/pets. No delete endpoint: permanent deletion is P2 (FR-071)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, ErrorResponse
from app.core.security import CurrentPrincipal
from app.core.timeutil import Today
from app.pets import service
from app.pets.schemas import PetCreate, PetList, PetOut, PetUpdate

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(
    prefix="/api/v1/pets",
    tags=["pets"],
    responses={**ERROR_RESPONSES, 401: {"model": ErrorResponse, "description": "로그인 필요"}},
)
NOT_FOUND = {404: {"model": ErrorResponse, "description": "없거나 다른 사용자의 반려동물"}}


@router.get("", response_model=PetList)
def list_pets(principal: CurrentPrincipal, db: DbSession, today: Today) -> PetList:
    """내 반려동물 목록. P0~P2에서는 0마리 또는 1마리 (FR-004)."""
    pets = service.list_pets(db, principal.user_id)
    return PetList(items=[service.to_out(pet, today) for pet in pets])


@router.post(
    "",
    response_model=PetOut,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "이미 등록함 (계정당 1마리)"}},
)
def create_pet(body: PetCreate, principal: CurrentPrincipal, db: DbSession, today: Today) -> PetOut:
    """반려동물 등록 (FR-008). 이름·종류·나이(값+단위) 필수, 생년월일 선택.

    나이 입력 기준일은 오늘(Asia/Seoul)로 저장한다. 생년월일이 있으면 입력 나이와
    같은 단위에서 1 이내로 맞아야 한다.
    """
    pet = service.create_pet(db, principal.user_id, body, today)
    return service.to_out(pet, today)


@router.get("/{pet_id}", response_model=PetOut, responses=NOT_FOUND)
def get_pet(pet_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, today: Today) -> PetOut:
    """반려동물 조회. 다른 사용자의 반려동물은 404."""
    return service.to_out(service.get_pet(db, principal.user_id, pet_id), today)


@router.patch("/{pet_id}", response_model=PetOut, responses=NOT_FOUND)
def update_pet(
    pet_id: uuid.UUID, body: PetUpdate, principal: CurrentPrincipal, db: DbSession, today: Today
) -> PetOut:
    """반려동물 정보 수정. 보낸 항목만 바뀐다. 나이를 바꾸면 입력 기준일이 오늘이 된다."""
    pet = service.update_pet(db, principal.user_id, pet_id, body, today)
    return service.to_out(pet, today)
