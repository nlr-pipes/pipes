from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pipes.family.common.utils import parse_datetime

__all__ = ["ModelSchemaV1", "ScenarioMapping"]


class ScenarioMapping(BaseModel):
    """Mapping model scenario to project scenarios.

    Attributes:
        model_scenario: The model scenario name.
        project_scenarios: List of project scenario names that the model scenario maps to.
        description: Model scenario description.
        other: Other metadata info about the model scenario mapping in dictionary.
    """

    model_scenario: str = Field(
        title="model_scenario",
        description="The model scenario name",
    )
    project_scenarios: list[str] = Field(
        title="project_scenarios",
        description="List of project scenario names that the model scenario maps to",
    )
    description: Optional[str] = Field(
        title="description",
        default="",
        description="Model scenario mapping description",
    )
    other: dict = Field(
        title="other",
        default={},
        description="other metadata info about the model scenario mapping in dictionary",
    )

    model_config = ConfigDict(protected_namespaces=())


class ModelSchemaV1(BaseModel):
    """Model schema.

    Attributes:
        name: The model name.
        display_name: Display name for this model.
        type: Type of model to use in graphic headers (e.g, 'Capacity Expansion').
        description: Description of the model.
        modeling_team: Which modeling team to link this model to.
        assumptions: List of model assumptions.
        requirements: Model specific requirements (if different from Project and Project-Run).
        scheduled_start: Schedule model start date in YYYY-MM-DD format.
        scheduled_end: Schedule model end date in YYYY-MM-DD format.
        expected_scenarios: List of expected model scenarios.
        scenario_mappings: Model scenarios (if different) and how they map to the project scenarios.
        other: Other metadata info about the model in dictionary.
    """

    name: str = Field(
        title="model",
        min_length=1,
        description="the model name",
    )
    display_name: str | None = Field(
        title="display_name",
        default=None,
        description="Display name for this model.",
    )
    type: str = Field(
        title="type",
        description="Type of model to use in graphic headers (e.g, 'Capacity Expansion')",
    )
    description: str = Field(
        title="description",
        description="Description of the model",
    )
    modeling_team: str = Field(
        title="modeling_team",
        description="Which modeling team to link this model to.",
    )
    assumptions: list[str] = Field(
        title="assumptions",
        description="List of model assumptions",
        default=[],
    )
    requirements: dict = Field(
        title="requirements",
        default={},
        description="Model specific requirements (if different from Project and Project-Run)",
    )
    scheduled_start: datetime = Field(
        title="scheduled_start",
        description="Schedule model start date in YYYY-MM-DD format",
    )
    scheduled_end: datetime = Field(
        title="scheduled_end",
        description="Schedule model end date in YYYY-MM-DD format",
    )
    # TODO: if missing from TOML, populate with project-run or project scenarios
    expected_scenarios: list[str] = Field(
        title="expected_scenarios",
        description="List of expected model scenarios",
        default=[],  # TODO: default to the list from project or project run
    )
    scenario_mappings: list[ScenarioMapping] = Field(
        title="scenario_mappings",
        description="Model scenarios (if different) and how they map to the project scenarios",
        default=[],
    )
    other: dict = Field(
        title="other",
        default={},
        description="other metadata info about the model in dictionary",
    )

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
