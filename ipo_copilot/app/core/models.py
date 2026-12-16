"""Core records (UC2 spec section 5). Money/ratios use Decimal and are never rounded in storage."""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from enum import Enum
from pydantic import BaseModel, Field


class Confidentiality(str, Enum):
    PUBLIC = "public"; INTERNAL = "internal"; CONFIDENTIAL = "confidential"


class Role(str, Enum):
    ANALYST = "analyst"; REVIEWER = "reviewer"; APPROVER = "approver"


class ValidationStatus(str, Enum):
    VERIFIED = "verified"; LOW_CONFIDENCE = "low_confidence"; CONFLICT = "conflict"
    MISSING = "missing"; CORRECTED = "corrected"
    NOT_APPLICABLE = "not_applicable"      # the document states the item does not apply (e.g. fresh issue in a 100% OFS)


class Label(str, Enum):
    FACT = "extracted_fact"; CALC = "system_calculation"; NARRATIVE = "ai_narrative"
    PENDING = "pending_reviewer"      # a placeholder a human must fill in: not AI-generated, not a fact


class CheckStatus(str, Enum):
    PASS = "pass"; FAIL = "fail"; CONDITIONAL = "conditional"
    MANUAL_REVIEW = "manual_review"; MONITORING = "monitoring"
    NOT_VERIFIABLE = "not_verifiable"      # the rule's clause is redacted/unknown in the supplied policy: no pass/fail is offered


class Document(BaseModel):
    doc_id: str; file_name: str; doc_type: str; version: str | None = None
    source_owner: str; confidentiality: Confidentiality; checksum: str
    ingested_at: datetime; retrieved_at: datetime | None = None  # retrieved_at for market snapshots


class ExtractedField(BaseModel):
    name: str; value: Decimal | str | None = None; unit: str | None = None
    period: str | None = None; doc_id: str | None = None; page: int | None = None
    excerpt: str | None = None; confidence: float = 0.0
    status: ValidationStatus = ValidationStatus.MISSING
    critical: bool = False
    confidentiality: Confidentiality = Confidentiality.PUBLIC
    citation_ack: str | None = None   # reviewer acknowledgement of an unverified citation
    source_unit: str | None = None    # unit the document states for this value (INR_mn, INR_cr ...), when detected
    unit_note: str | None = None      # why the unit could not be confirmed / that a conversion was applied
    candidates: list[dict] = Field(default_factory=list)  # raw table/LLM candidates, kept for reviewer
    period_months: int | None = None  # length of the financial period the value covers (12 = full year), when known
    period_basis: str | None = None   # "header" (read from the column header) | "label" (implied by the FY label)


class CalculatedMetric(BaseModel):
    metric: str; result: Decimal | None; formula: str
    inputs: dict[str, Decimal | None]; unit: str; period: str | None = None
    exception: str | None = None  # e.g. "input missing", "division by zero"
    # Trust in the result, from the source status of every input it depends on (see app/calc/provenance.py).
    # None = provenance not assessed. "verified" | "unverified" | "not_calculated". The number itself is never altered by this.
    status: str | None = None
    status_reason: str | None = None
    unverified_inputs: list[str] = []      # e.g. ["pat <- restated_pat_fy26 (low confidence)"]
    # Source of every root input the result depends on (through any chain of calculations):
    # {input: {"status", "fields": [{"field","doc_id","page","period","period_months","status"}]}}
    lineage: dict[str, dict] = {}


class ComplianceTest(BaseModel):
    rule_id: str; clause: str; threshold: str; actual: str | None
    status: CheckStatus; note: str = ""; scenario: str | None = None


class AuditEvent(BaseModel):
    actor: str; action: str; timestamp: datetime; field: str | None = None
    role: str | None = None            # role the actor used for this action (None for system/AI events)
    before: str | None = None; after: str | None = None
    reason: str | None = None; version: int = 1
    doc_id: str | None = None; page: int | None = None   # source cited for the field at the time of the event
