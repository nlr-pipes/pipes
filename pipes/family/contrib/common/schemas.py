from pydantic import BaseModel, Field, EmailStr


class PersonSchemaV1(BaseModel):
    first_name: str = Field(
        title="first_name",
        description="person's first name",
    )
    last_name: str = Field(
        title="last_name",
        description="person's last name",
    )
    email: EmailStr = Field(
        title="email",
        description="person's email address",
    )
    organization: str = Field(
        title="organization",
        default="",
        description="person's organization name",
    )
