from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class QuotationForm(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    company: str = Field(default="", max_length=120)
    project_type: Literal["Residential", "Commercial", "Hospitality", "Other"] = "Residential"
    location: str = Field(default="", max_length=160)
    products: str = Field(default="", max_length=500)
    message: str = Field(min_length=10, max_length=3000)


class PartnershipForm(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    business_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    city: str = Field(min_length=2, max_length=120)
    business_type: Literal["Hardware / Depot", "Contractor / Builder", "Interior Design Firm", "Distributor", "Other"]
    message: str = Field(default="", max_length=3000)


class SubmissionReceipt(BaseModel):
    id: str
    message: str
