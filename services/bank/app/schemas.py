from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AttributeInput(StrictSchema):
    enumName: StrictStr = Field(min_length=1, max_length=80)
    value: StrictStr | None


class CreateDocumentInput(StrictSchema):
    docType: Literal["PAYDOCBY"]
    serviceType: Literal["MOBILE_CLIENT", "INTERNET_CLIENT"]
    customerCreatorId: StrictInt = Field(gt=0)
    minBalance: StrictStr | None = Field(default=None, max_length=32)


class PatchDocumentInput(StrictSchema):
    attributes: list[AttributeInput] = Field(min_length=1, max_length=32)
    isFavorite: StrictBool | None = None


class SignDocumentInput(StrictSchema):
    signerId: StrictInt = Field(gt=0)
    postClientSignerId: StrictInt | None = Field(default=None, gt=0)
    signType: Literal["OTP_SMS", "GOS_ECP"]
    signature: StrictStr = Field(min_length=1, max_length=4096)
    certificateSerial: StrictStr | None = Field(default=None, max_length=128)


class OtpIssueInput(StrictSchema):
    signerId: StrictInt = Field(gt=0)


class ClockInput(StrictSchema):
    today: date


class FaultInput(StrictSchema):
    operation: StrictStr = Field(min_length=1, max_length=80)
    statusCode: Literal[500, 502, 503, 504] = 503
    count: StrictInt = Field(default=1, ge=1, le=100)
    message: StrictStr = Field(default="Injected mock-bank failure", max_length=250)


class ResetInput(StrictSchema):
    scenario: Literal[
        "archive",
        "S4",
        "S5_2000",
        "S5_1999",
        "S7_800",
    ] = "archive"


class StatusInput(StrictSchema):
    statusId: Literal[17041, 17042]
    businessDescription: StrictStr | None = None
    executionReference: StrictStr | None = Field(default=None, max_length=80)


class SignaturePolicyInput(StrictSchema):
    requiredSignatures: Literal[1, 2]


class ReviewInput(StrictSchema):
    approved: StrictBool
    evidence_type: Literal["contract", "invoice", "payment_basis"]
    reference: StrictStr = Field(pattern=r"^[a-zA-Z0-9А-Яа-яЁё._/-]{1,64}$")

