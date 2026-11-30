from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    status: Literal["UP"]
    service: str
    timestamp: datetime


class Ready(BaseModel):
    status: Literal["READY"]
    service: str
    dependencies: dict[str, str]
