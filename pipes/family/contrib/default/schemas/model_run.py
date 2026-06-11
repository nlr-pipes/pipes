from pydantic import BaseModel, Field

from pipes.family.common.schemas import SourceCode

__all__ = ["ModelRunSchemaV1"]


class ModelRunSchemaV1(BaseModel):
    """Model Run Schema.

    Attributes:
        name: Model run name.
        description: The description of the model run.
        version: The version of model code.
        assumptions: List of model run assumptions.
        notes: Model run notes.
        source_code: The source code of the model run.
        config: Model run config.
        env_deps: Model run environment dependencies.
        datasets: Output datasets for handoff.
    """

    name: str = Field(
        title="name",
        min_length=1,
        description="Model run name",
    )
    description: str = Field(
        title="description",
        default="The description of the model run",
    )
    version: str = Field(
        title="version",
        description="The version of model code",
    )
    assumptions: list[str] = Field(
        title="assumptions",
        description="List of model run assumptions",
        default=[],
    )
    notes: str = Field(
        title="notes",
        description="Model run notes",
        default="",
    )
    source_code: SourceCode | None = Field(
        title="source_code",
        default=None,
        description="The source code of the model run",
    )
    config: dict = Field(
        title="config",
        description="Model run config",
        default={},
    )
    env_deps: dict = Field(
        title="env_deps",
        description="Model run environment dependencies",
        default={},
    )
    # TODO:
    # datasets: list[DatasetSchedule] = Field(
    #     title="datasets",
    #     default=[],
    #     description="Output datasets for handoff",
    # )
    # handoffs =
