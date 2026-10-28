"""
Structured Claims Specification ("Intercom") for TenderWatch.
Every downstream validator (topology gate, OpenCV geometry, multi-temporal timeline,
and characteristics chart) reads this single normalized claims spec.
"""
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field

class CrossesSpec(BaseModel):
    kind: Literal["river", "rail", "road", "canal", "none"] = "none"
    name: Optional[str] = None

class DatesSpec(BaseModel):
    work_start: Optional[str] = None
    work_end: Optional[str] = None

class CostSpec(BaseModel):
    estimated_value: Optional[float] = None
    currency: str = "INR"

class ClaimsSpec(BaseModel):
    type: str = "other" # bridge, highway, building, dam, solar_farm, railway, etc.
    subtype: str = "general" # bridge, flyover, rob, rub, underpass, culvert, viaduct, etc.
    crosses: CrossesSpec = Field(default_factory=CrossesSpec)
    length_m: Optional[float] = None
    lanes: Optional[int] = None
    location_hints: List[str] = Field(default_factory=list)
    dates: DatesSpec = Field(default_factory=DatesSpec)
    cost: CostSpec = Field(default_factory=CostSpec)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type,
            "subtype": self.subtype,
            "crosses": {
                "kind": self.crosses.kind,
                "name": self.crosses.name
            },
            "length_m": self.length_m,
            "lanes": self.lanes,
            "location_hints": list(self.location_hints),
            "dates": {
                "work_start": self.dates.work_start,
                "work_end": self.dates.work_end
            },
            "cost": {
                "estimated_value": self.cost.estimated_value,
                "currency": self.cost.currency
            }
        }
