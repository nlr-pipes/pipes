from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from pipes.family.common.schemas import Author, SourceCode, TemporalInfo, SpatialInfo, LogoMixin


class CatalogDatasetSchema(LogoMixin):
    """Schema for a standalone catalog dataset entry."""

    name: str = Field(
        min_length=1,
        description="Short unique name for the dataset.",
    )
    display_name: Optional[str] = Field(
        default=None,
        description="Human-readable display name.",
    )
    description: str = Field(
        default="",
        description="Description of the dataset.",
    )
    version: str = Field(
        description="Dataset version string (e.g. '1.0.0').",
    )
    previous_version: Optional[str] = Field(
        default=None,
        description="Version string of the preceding version of this dataset.",
    )
    data_format: Optional[str] = Field(
        default=None,
        description="File format(s), e.g. 'parquet', 'csv'.",
    )
    location: dict = Field(
        default={},
        description="Storage location descriptor (system, path, etc.).",
    )
    weather_years: list[int] = Field(
        default=[],
        description="Weather year(s) the dataset represents.",
    )
    model_years: list[int] = Field(
        default=[],
        description="Model year(s) the dataset covers.",
    )
    units: list[str] = Field(
        default=[],
        description="Physical units of the dataset values.",
    )
    scenarios: list[str] = Field(
        default=[],
        description="Scenario names this dataset belongs to.",
    )
    sensitivities: list[str] = Field(
        default=[],
        description="Sensitivity cases represented in this dataset.",
    )
    temporal_info: TemporalInfo = Field(
        default_factory=TemporalInfo,
        description="Temporal extent and resolution metadata.",
    )
    spatial_info: SpatialInfo = Field(
        default_factory=SpatialInfo,
        description="Spatial extent and resolution metadata.",
    )
    source_code: SourceCode = Field(
        default_factory=SourceCode,
        description="Source code repository that produced this dataset.",
    )
    relevant_links: list[str] = Field(
        default=[],
        description="Related URLs (documentation, papers, dashboards).",
    )
    resource_url: str = Field(
        default="",
        description="Primary access URL for this dataset.",
    )
    schema_info: dict = Field(
        default={},
        description="Column/field schema description of the dataset.",
    )
    authors: list[Author] = Field(
        default=[],
        description="Author(s) of this catalog entry (first name, last name, email, organization — all required per author).",
    )
    other: dict = Field(
        default={},
        description="Additional metadata.",
    )

    model_config = ConfigDict(protected_namespaces=())
