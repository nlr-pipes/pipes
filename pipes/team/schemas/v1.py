from pydantic import BaseModel


class TeamSchemaV1(BaseModel):
    name: str
    description: str | None = None
