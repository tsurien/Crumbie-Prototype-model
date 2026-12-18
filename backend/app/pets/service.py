"""Pet registration rules (FR-004, FR-008, NFR-015, planning doc 1.2)."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User
from app.core.errors import AppError, ErrorDetail
from app.core.models import utcnow
from app.core.security import get_owned_or_404
from app.pets import age
from app.pets.models import Pet
from app.pets.schemas import DisplayAgeOut, PetCreate, PetOut, PetUpdate


def _already_registered() -> AppError:
    return AppError(409, "pet_already_registered", "반려동물은 한 마리만 등록할 수 있어요.")


def _field_error(field: str, code: str, message: str) -> AppError:
    return AppError(422, code, message, [ErrorDetail(field=field, message=message, type=code)])


def to_out(pet: Pet, today: date) -> PetOut:
    shown = age.display_age(
        birth_date=pet.birth_date,
        age_value=pet.age_value,
        age_unit=age.AgeUnit(pet.age_unit),
        reference_date=pet.age_reference_date,
        today=today,
    )
    return PetOut(
        id=pet.id,
        name=pet.name,
        species=pet.species,
        age_value=pet.age_value,
        age_unit=pet.age_unit,
        age_reference_date=pet.age_reference_date,
        birth_date=pet.birth_date,
        adoption_date=pet.adoption_date,
        display_age=DisplayAgeOut(value=shown.value, unit=shown.unit, text=shown.text),
    )


def pet_id_of(db: Session, user_id: uuid.UUID) -> uuid.UUID | None:
    """The account's pet id (0..1 in P0~P2). Used by /me and later domains."""
    return db.scalar(select(Pet.id).where(Pet.user_id == user_id))


def list_pets(db: Session, user_id: uuid.UUID) -> list[Pet]:
    return list(db.scalars(select(Pet).where(Pet.user_id == user_id)))


def get_pet(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID) -> Pet:
    return get_owned_or_404(db, Pet, pet_id, user_id)


def _validate_pet_dates(
    birth_date: date | None,
    adoption_date: date | None,
    age_value: int,
    age_unit: age.AgeUnit,
    reference_date: date,
    today: date,
) -> None:
    if birth_date is not None and birth_date > today:
        raise _field_error("birth_date", "birth_date_in_future", "생년월일이 오늘보다 늦어요.")
    if adoption_date is not None:
        if adoption_date >= today:
            raise _field_error("adoption_date", "adoption_date_not_past", "입양일은 오늘보다 이전 날짜여야 해요.")
        if birth_date is not None and adoption_date < birth_date:
            raise _field_error("adoption_date", "adoption_before_birth", "입양일은 생년월일보다 빠를 수 없어요.")
    if birth_date is None:
        return
    if not age.is_consistent(birth_date, age_value, age_unit, reference_date, today):
        computed = age.display_age(
            birth_date=birth_date,
            age_value=age_value,
            age_unit=age_unit,
            reference_date=reference_date,
            today=today,
        )
        raise _field_error(
            "birth_date",
            "age_birth_mismatch",
            f"생년월일로 계산한 나이는 {computed.text}예요. 입력한 나이를 확인해 주세요.",
        )


def create_pet(db: Session, user_id: uuid.UUID, data: PetCreate, today: date) -> Pet:
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise AppError(401, "unauthorized", "로그인이 필요해요.")
    if pet_id_of(db, user_id) is not None:
        raise _already_registered()
    if user.pet_registered_at is not None:
        # Pet was permanently deleted (P2): the account cannot register again (NFR-015).
        raise AppError(
            409, "pet_registration_closed", "이 계정에서는 반려동물을 다시 등록할 수 없어요."
        )

    _validate_pet_dates(data.birth_date, data.adoption_date, data.age_value, data.age_unit, today, today)
    pet = Pet(
        user_id=user_id,
        name=data.name,
        species=data.species,
        age_value=data.age_value,
        age_unit=data.age_unit,
        age_reference_date=today,
        birth_date=data.birth_date,
        adoption_date=data.adoption_date,
    )
    db.add(pet)
    user.pet_registered_at = utcnow()
    try:
        db.flush()
    except IntegrityError as exc:  # concurrent registration hit UNIQUE(user_id)
        db.rollback()
        raise _already_registered() from exc
    db.commit()
    return pet


def update_pet(
    db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, data: PetUpdate, today: date
) -> Pet:
    pet = get_pet(db, user_id, pet_id)
    sent = data.model_fields_set

    if data.name is not None:
        pet.name = data.name
    if data.species is not None:
        pet.species = data.species
    if data.age_value is not None and data.age_unit is not None:
        pet.age_value = data.age_value
        pet.age_unit = data.age_unit
        pet.age_reference_date = today  # a newly entered age is "as of today"
    if "birth_date" in sent:
        pet.birth_date = data.birth_date
    if "adoption_date" in sent:
        pet.adoption_date = data.adoption_date

    if sent & {"birth_date", "adoption_date", "age_value", "age_unit"}:
        _validate_pet_dates(
            pet.birth_date,
            pet.adoption_date,
            pet.age_value,
            age.AgeUnit(pet.age_unit),
            pet.age_reference_date,
            today,
        )
    db.commit()
    return pet
