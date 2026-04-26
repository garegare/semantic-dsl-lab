from pydantic import BaseModel


class Link(BaseModel):
    """Rule と concept / result の関連。"""

    link_id: str
    from_type: str
    from_id: str
    to_type: str
    to_id: str
    role: str
