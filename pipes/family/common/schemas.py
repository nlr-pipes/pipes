from typing import Optional

from pydantic import BaseModel, Field, EmailStr, field_validator

__all__ = ["Person", "Author", "SourceCode", "LogoMixin"]


class LogoMixin(BaseModel):
    """Optional logo URL shared by the catalog model and dataset schemas."""
    logo_url: Optional[str] = Field(
        default=None,
        max_length=2048,
        description="URL of a logo image (http or https).",
    )

    @field_validator("logo_url", mode="before")
    @classmethod
    def _blank_logo_url_is_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("logo_url")
    @classmethod
    def _logo_url_is_http(cls, value):
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return value


class Person(BaseModel):
    """Person Model Schema."""
    email: EmailStr = Field(
        title="email",
        description="person's email address",
    )
    first_name: str | None = Field(
        title="first_name",
        description="person's first name",
    )
    last_name: str | None = Field(
        title="last_name",
        default=None,
        description="person's last name",
    )
    organization: str | None = Field(
        title="organization",
        default=None,
        description="Organization name",
    )


class Author(BaseModel):
    """Author Model Schema. Every field is required — unlike Person, an
    author entry is never partial."""
    first_name: str = Field(
        title="first_name",
        description="Author's first name",
    )
    last_name: str = Field(
        title="last_name",
        description="Author's last name",
    )
    email: EmailStr = Field(
        title="email",
        description="Author's email address",
    )
    organization: str = Field(
        title="organization",
        description="Author's organization name",
    )


class SourceCode(BaseModel):
    """Source Model Schema.

    Attributes:
        location: The location of the source code.
        branch: The git branch of source code.
        tag: The git tag of source code.
        image: The location of container image.
    """

    location: str = Field(
        title="location",
        default="",
        description="The location of the source code",
    )
    branch: str | None = Field(
        title="branch",
        default="",
        description="The git branch of source code",
    )
    tag: str | None = Field(
        title="tag",
        default="",
        description="The git tag of source code",
    )
    image: str | None = Field(
        title="image",
        default="",
        description="The location of container image",
    )



class TemporalInfo(BaseModel):
    """Dataset temporal information.

    Attributes:
        extent: The temporal extent of the dataset.
        fidelity: The fidelity of the dataset in time.
        other: Other info about temporal characteristics of data.
    """

    extent: str = Field(
        title="extent",
        default="",
        description="The temporal extent of the dataset",
    )
    fidelity: str = Field(
        title="fidelity",
        default="",
        description="The fidelity of the dataset in time",
    )
    other: dict = Field(
        title="other",
        default={},
        description="other info about temporal characteristics of data",
    )


class SpatialInfo(BaseModel):
    """Dataset spatial information.

    Attributes:
        extent: The spatial extent of the dataset.
        fidelity: The fidelity of the dataset in space.
        other: Other info about spatial characteristics of data.
    """

    extent: str = Field(
        title="extent",
        default="",
        description="The spatial extent of the dataset",
    )
    fidelity: str = Field(
        title="fidelity",
        default="",
        description="The fidelity of the dataset in space",
    )
    other: dict = Field(
        title="other",
        default={},
        description="other info about spatial characteristics of data",
    )

