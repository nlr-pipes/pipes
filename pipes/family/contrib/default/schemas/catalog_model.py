from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from pipes.family.common.schemas import Author, LogoMixin


class CatalogModelSchema(LogoMixin):
    """Schema for a standalone catalog model entry."""

    catalog_schema: str = Field(
        description="The schema identifier this entry conforms to.",
    )
    schema_version: Optional[str] = Field(
        default=None,
        description="Schema version this entry was authored against (e.g. '1.0').",
    )
    name: str = Field(
        min_length=1,
        description="Short unique name for the model (e.g. 'reeds').",
    )
    display_name: Optional[str] = Field(
        default=None,
        description="Human-readable display name.",
    )
    type: str = Field(
        description="Model type category (e.g. 'Capacity Expansion', 'Production Cost').",
    )
    description: str = Field(
        description="Full description of the model.",
    )
    requirements: dict = Field(
        default={},
        description="Model-specific computational or data requirements.",
    )
    authors: list[Author] = Field(
        default=[],
        description="Author(s) of this catalog entry (first name, last name, email, organization — all required per author).",
    )
    other: dict = Field(
        default={},
        description="Additional metadata (contacts, documentation URLs, language, etc.).",
    )

    model_config = ConfigDict(protected_namespaces=())
