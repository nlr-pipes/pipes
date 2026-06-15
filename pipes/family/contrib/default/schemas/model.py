from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pipes.family.common.utils import parse_datetime

__all__ = ["ModelSchemaV1", "ScenarioMapping", "ModelHandoff", "ModelTopology"]


class ScenarioMapping(BaseModel):
    """Mapping model scenario to project scenarios."""

    model_scenario: str = Field(title="model_scenario", description="The model scenario name")
    project_scenarios: list[str] = Field(title="project_scenarios", description="List of project scenario names that the model scenario maps to")
    description: Optional[str] = Field(title="description", default="", description="Model scenario mapping description")
    other: dict = Field(title="other", default={}, description="other metadata info about the model scenario mapping in dictionary")

    model_config = ConfigDict(protected_namespaces=())


class ModelHandoff(BaseModel):
    """A single data handoff between two models."""

    description: str = Field(title="description", description="What data is being handed off")
    scheduled_start: Optional[str] = Field(title="scheduled_start", default="", description="Handoff scheduled start date (YYYY-MM-DD)")
    scheduled_end: str = Field(title="scheduled_end", description="Handoff scheduled end date (YYYY-MM-DD)")
    notes: str = Field(title="notes", default="", description="Additional notes")

    @field_validator("scheduled_end", mode="before")
    @classmethod
    def validate_scheduled_end(cls, value):
        if not value:
            raise ValueError("scheduled_end is required")
        try:
            parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_end value: {value}; Error: {e}")
        return value

    @field_validator("scheduled_start", mode="before")
    @classmethod
    def validate_scheduled_start(cls, value):
        if not value:
            return ""
        try:
            parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_start value: {value}; Error: {e}")
        return value


class ModelTopology(BaseModel):
    """Directed handoff relationship between two models in a project run."""

    from_model: str = Field(title="from_model", description="Name of the source model")
    to_model: str = Field(title="to_model", description="Name of the target model")
    handoffs: list[ModelHandoff] = Field(title="handoffs", default=[], description="List of data handoffs")


class ModelSchemaV1(BaseModel):
    """Model schema."""

    name: str = Field(title="model", min_length=1, description="the model name")
    display_name: str | None = Field(title="display_name", default=None, description="Display name for this model.")
    type: str = Field(title="type", description="Type of model to use in graphic headers (e.g, 'Capacity Expansion')")
    description: str = Field(title="description", description="Description of the model")
    modeling_team: str = Field(title="modeling_team", description="Which modeling team to link this model to.")
    assumptions: list[str] = Field(title="assumptions", description="List of model assumptions", default=[])
    requirements: dict = Field(title="requirements", default={}, description="Model specific requirements (if different from Project and Project-Run)")
    scheduled_start: datetime = Field(title="scheduled_start", description="Schedule model start date in YYYY-MM-DD format")
    scheduled_end: datetime = Field(title="scheduled_end", description="Schedule model end date in YYYY-MM-DD format")
    expected_scenarios: list[str] = Field(title="expected_scenarios", description="List of expected model scenarios", default=[])
    scenario_mappings: list[ScenarioMapping] = Field(title="scenario_mappings", description="Model scenarios (if different) and how they map to the project scenarios", default=[])
    other: dict = Field(title="other", default={}, description="other metadata info about the model in dictionary")

    @field_validator("scheduled_start", mode="before")
    @classmethod
    def validate_scheduled_start(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_start value: {value}; Error: {e}")
        return value

    @field_validator("scheduled_end", mode="before")
    @classmethod
    def validate_scheduled_end(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_end value: {value}; Error: {e}")
        return value
