from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from pipes.family.common.schemas import Person


class TeamSchemaV1(BaseModel):
    """Team creation schema.

    Attributes:
        name: The team name.
        description: The team description.
        members: List of users.
    """

    name: str = Field(
        title="name",
        description="The team name",
    )
    description: str | None = Field(
        title="description",
        default=None,
        description="The team description",
    )
    members: list[Person] = Field(
        title="members",
        default=[],
        description="List of users",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "name": "team1",
                    "description": "this is team one",
                    "members": [
                        {
                            "email": "user1@example.com",
                            "first_name": "User1",
                            "last_name": "Test",
                            "organization": "Org1",
                        },
                        {
                            "email": "user2@example.com",
                            "first_name": "User2",
                            "last_name": "Test",
                            "organization": "Org2",
                        },
                    ],
                },
            ],
        },
    }
