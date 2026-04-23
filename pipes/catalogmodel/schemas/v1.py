from pydantic import BaseModel, Field


class CatalogModelSchemaV1(BaseModel):
    """Schema for Catalog Model V1."""

    name: str = Field(..., description="Name of the catalog model")
    description: str = Field(default="", description="Description of the catalog model")
    version: str = Field(..., description="Version of the catalog model")
