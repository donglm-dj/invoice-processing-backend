from typing import List, Optional

from pydantic import BaseModel


class UserInfo(BaseModel):
    user_id: str
    username: str
    roles: List[str]
    is_authenticated: bool
    token: Optional[str] = None
