from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.api.routes.auth import CurrentUser
from app.core.interest_preferences import QUIZ_FEATURE_VALUES, QUIZ_TAG_CODES
from app.db.session import get_db
from app.models import Tag, User, UserFeaturePreference, UserTagPreference
from app.schemas.interests import (
    InterestPreferenceFeature,
    InterestPreferencesRead,
    InterestPreferencesUpdate,
    InterestsUpdate,
    TagRead,
)

router = APIRouter(tags=["interests"])
DB = Annotated[Session, Depends(get_db)]


def _read_interest_preferences(
    db: Session,
    user_id: UUID,
) -> InterestPreferencesRead:
    tags = db.scalars(
        select(Tag)
        .join(UserTagPreference, UserTagPreference.tag_id == Tag.id)
        .where(
            UserTagPreference.user_id == user_id,
            Tag.code.in_(QUIZ_TAG_CODES),
        )
        .order_by(Tag.code)
    )
    preferences = db.scalars(
        select(UserFeaturePreference)
        .where(UserFeaturePreference.user_id == user_id)
        .order_by(UserFeaturePreference.kind, UserFeaturePreference.value)
    )
    features = [
        InterestPreferenceFeature(kind="tag", value=tag.code)
        for tag in tags
    ]
    features.extend(
        InterestPreferenceFeature(kind=preference.kind, value=preference.value)
        for preference in preferences
    )
    return InterestPreferencesRead(
        features=sorted(features, key=lambda feature: (feature.kind, feature.value)),
    )


@router.get("/tags", response_model=list[TagRead])
def list_tags(user: CurrentUser, db: DB) -> list[Tag]:
    return list(db.scalars(select(Tag).order_by(Tag.code)))


@router.get("/users/me/interests", response_model=list[TagRead])
def get_interests(user: CurrentUser, db: DB) -> list[Tag]:
    return list(db.scalars(
        select(Tag)
        .join(UserTagPreference, UserTagPreference.tag_id == Tag.id)
        .where(UserTagPreference.user_id == user.id)
        .order_by(Tag.code)
    ))


@router.put("/users/me/interests", response_model=list[TagRead])
def replace_interests(payload: InterestsUpdate, user: CurrentUser, db: DB) -> list[TagRead]:
    requested_ids = set(payload.tag_ids)
    tags = (
        list(db.scalars(select(Tag).where(Tag.id.in_(requested_ids)).order_by(Tag.code)))
        if requested_ids else []
    )
    if len(tags) != len(requested_ids):
        raise HTTPException(422, "One or more tag IDs do not exist.")

    # Serialize full replacements for the same account on PostgreSQL.
    db.execute(select(User.id).where(User.id == user.id).with_for_update()).scalar_one()
    current_ids = set(db.scalars(
        select(UserTagPreference.tag_id).where(UserTagPreference.user_id == user.id)
    ))
    removed_ids = current_ids - requested_ids
    if removed_ids:
        db.execute(delete(UserTagPreference).where(
            UserTagPreference.user_id == user.id,
            UserTagPreference.tag_id.in_(removed_ids),
        ))
    db.add_all(
        UserTagPreference(user_id=user.id, tag_id=tag_id)
        for tag_id in sorted(requested_ids - current_ids)
    )
    result = [TagRead.model_validate(tag) for tag in tags]
    user.interests_onboarding_completed = True
    db.commit()
    return result


@router.get(
    "/users/me/interest-preferences",
    response_model=InterestPreferencesRead,
)
def get_interest_preferences(user: CurrentUser, db: DB) -> InterestPreferencesRead:
    return _read_interest_preferences(db, user.id)


@router.put(
    "/users/me/interest-preferences",
    response_model=InterestPreferencesRead,
)
def replace_interest_preferences(
    payload: InterestPreferencesUpdate,
    user: CurrentUser,
    db: DB,
) -> InterestPreferencesRead:
    if payload.features is None:
        db.execute(
            select(User.id).where(User.id == user.id).with_for_update()
        ).scalar_one()
        user.interests_onboarding_completed = True
        db.commit()
        return _read_interest_preferences(db, user.id)

    requested_tags = {
        feature.value for feature in payload.features if feature.kind == "tag"
    }
    for feature in payload.features:
        if feature.kind == "tag":
            if feature.value not in QUIZ_TAG_CODES:
                raise HTTPException(422, "One or more preference tags are not quiz options.")
        elif feature.value not in QUIZ_FEATURE_VALUES[feature.kind]:
            raise HTTPException(422, f"Invalid {feature.kind} preference value.")

    tags = (
        list(db.scalars(select(Tag).where(Tag.code.in_(requested_tags))))
        if requested_tags else []
    )
    tags_by_code = {tag.code: tag for tag in tags}
    if set(tags_by_code) != requested_tags:
        raise HTTPException(422, "One or more preference tags do not exist.")

    db.execute(
        select(User.id).where(User.id == user.id).with_for_update()
    ).scalar_one()
    current_quiz_preferences = list(
        db.scalars(
            select(UserTagPreference)
            .join(Tag, Tag.id == UserTagPreference.tag_id)
            .where(
                UserTagPreference.user_id == user.id,
                Tag.code.in_(QUIZ_TAG_CODES),
            )
        )
    )
    current_tag_ids = {preference.tag_id for preference in current_quiz_preferences}
    requested_tag_ids = {tag.id for tag in tags}
    removed_tag_ids = current_tag_ids - requested_tag_ids
    if removed_tag_ids:
        db.execute(
            delete(UserTagPreference).where(
                UserTagPreference.user_id == user.id,
                UserTagPreference.tag_id.in_(removed_tag_ids),
            )
        )
    db.add_all(
        UserTagPreference(user_id=user.id, tag_id=tag_id)
        for tag_id in sorted(requested_tag_ids - current_tag_ids)
    )

    replaceable_features = [
        (UserFeaturePreference.kind == kind)
        & (UserFeaturePreference.value.in_(values))
        for kind, values in QUIZ_FEATURE_VALUES.items()
    ]
    db.execute(
        delete(UserFeaturePreference).where(
            UserFeaturePreference.user_id == user.id,
            or_(*replaceable_features),
        )
    )
    db.add_all(
        UserFeaturePreference(
            user_id=user.id,
            kind=feature.kind,
            value=feature.value,
        )
        for feature in payload.features
        if feature.kind != "tag"
    )
    user.interests_onboarding_completed = True
    db.commit()
    return _read_interest_preferences(db, user.id)
