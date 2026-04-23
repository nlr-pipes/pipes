
from datetime import datetime

from pydantic import BaseModel, Field


class PhaseSchemaV1(BaseModel):
    name: str = Field(..., description="The name of the project phase.")
    description: str = Field(..., description="A detailed description of the project phase.")
    start_date: datetime = Field(..., description="The start date of the phase.")
    end_date: datetime = Field(..., description="The end date of the phase.")
