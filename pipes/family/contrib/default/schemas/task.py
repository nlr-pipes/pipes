from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from pipes.family.common.schemas import SourceCode, Person


class ExecutionStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"


class TaskStep(BaseModel):
    """Task step schema.

    Attributes:
        name: Task step name.
        description: Description of task step.
    """

    name: str = Field(
        title="name",
        description="task step name",
    )
    description: str = Field(
        title="description",
        default="",
        description="Description of task step",
    )


class TaskSchema(BaseModel):
    """Task creation schema.
    """

    name: str = Field(
        title="name",
        description="task name, must be unique to this model run.",
    )
    label: str = Field(
        title="label",
        description="task label, like QAQC, Transformation, or Visualization",
    )
    description: str = Field(
        title="description",
        default="",
        description="description of task process",
    )
    assignee: Person | None = Field(
        title="assignee",
        default=None,
        description="The user who conducts this task",
    )
    status: ExecutionStatus = Field(
        title="status",
        default=ExecutionStatus.PENDING,
        description="The task status - PENDING, RUNNING, SUCCESS, or FAILURE",
    )
    steps: list[TaskStep] = Field(
        title="steps",
        default=[],
        description="List of steps under this task",
    )
    scheduled_start: datetime | None = Field(
        title="scheduled_start",
        description="scheduled start date",
        default=None,
    )
    scheduled_end: datetime | None = Field(
        title="scheduled_end",
        description="scheduled end date",
        default=None,
    )
    completion_date: datetime | None = Field(
        title="completion_date",
        description="task completion date",
        default=None,
    )
    source_code: SourceCode | None = Field(
        title="script",
        description="Scripts used to perform the task process",
        default=None,
    )
    input_datasets: list[str] = Field(
        title="input_datasets",
        description="List of datasets that the task applies to.",
        default=[],
    )
    input_parameters: dict = Field(
        title="input_parameters",
        description="Non-dataset inputs, i.e. parameters in dictionary",
        default={},
    )
    output_datasets: list[str] = Field(
        title="output_datasets",
        description="List of datasets produced from this task",
        default=[],
    )
    output_values: dict = Field(
        title="output_values",
        description="non-dataset outputs, i.e. values in dictionary",
        default={},
    )
    logs: str = Field(
        title="logs",
        description="task log location",
        default="",
    )
    notes: str = Field(
        title="notes",
        description="notes and additional information",
        default="",
    )
