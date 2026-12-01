from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

Name = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=150, pattern=r"^[^\x00]+$"
)]
NormalizedEmail = Annotated[EmailStr, AfterValidator(str.lower)]


class NamedForm(BaseModel):
    name: Name


class CatalogForm(NamedForm):
    brand_id: int | None = Field(default=None, gt=0, le=2**63 - 1)


class Credentials(BaseModel):
    email: NormalizedEmail
    password: str = Field(min_length=1, max_length=128)


class Registration(Credentials):
    name: Name
    company: Name
    password: str = Field(min_length=12, max_length=128)


class InvitationForm(BaseModel):
    email: NormalizedEmail
    role: Literal["admin", "member"]
