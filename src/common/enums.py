"""Controlled vocabularies for the constraint agent system.

Every enum here is authoritative. All persistence, scoring, and analytics layers
MUST validate against these enums at write-time. No freeform strings allowed for
tagged fields.
"""

from __future__ import annotations

from enum import StrEnum, unique


# ---------------------------------------------------------------------------
# Business tags
# ---------------------------------------------------------------------------

@unique
class Subsidiary(StrEnum):
    AVC = "AVC"
    DRAFTABLE = "Draftable"
    PATHFINDR = "Pathfindr"
    AFFINDA_PLATFORM = "Affinda Platform"


@unique
class Group(StrEnum):
    PRODUCT = "Product"
    SOFTWARE_ENG = "Software/Eng"
    SALES = "Sales"
    MARKETING = "Marketing"
    EXTERNAL_ADVISORY = "External Advisory"
    INTERNAL_EXPERT_ADVISORY = "Internal expert advisory"


@unique
class Seniority(StrEnum):
    IC = "IC"
    TEAM_LEADER = "Team Leader"
    BUSINESS_LEADER = "Business Leader"


# ---------------------------------------------------------------------------
# Org Constraints Pyramid taxonomy
# ---------------------------------------------------------------------------

@unique
class PyramidTag(StrEnum):
    STRATEGY = "Strategy"
    GOVERNANCE = "Governance"
    STRUCTURE = "Structure"
    CAPABILITY = "Capability"
    CAPACITY = "Capacity"
    WAYS_OF_WORKING = "WaysOfWorking"
    SYSTEMS = "Systems"
    POLICY = "Policy"


@unique
class PyramidSubtag(StrEnum):
    # Strategy
    PRIORITIES = "Priorities"
    CLARITY = "Clarity"
    ROADMAP_ALIGNMENT = "RoadmapAlignment"

    # Governance
    DECISION_RIGHTS = "DecisionRights"
    APPROVAL_LATENCY = "ApprovalLatency"
    ACCOUNTABILITY_ESCALATION = "AccountabilityEscalation"

    # Structure
    OWNERSHIP_GAPS_OVERLAP = "OwnershipGapsOverlap"
    SILOS_COLLABORATION = "SilosCollaboration"
    COORDINATION_OVERHEAD = "CoordinationOverhead"

    # Capability
    SKILLS_GAP = "SkillsGap"
    ROLE_CLARITY = "RoleClarity"
    ENABLEMENT_DOCS = "EnablementDocs"

    # Capacity
    WORKLOAD_LOAD = "WorkloadLoad"
    FOCUS_INTERRUPTIONS = "FocusInterruptions"
    SUSTAINABILITY = "Sustainability"

    # WaysOfWorking
    PLANNING_CADENCE = "PlanningCadence"
    HANDOFFS = "Handoffs"
    INTER_TEAM_COORDINATION = "InterTeamCoordination"
    REWORK_QUALITY_LOOPS = "ReworkQualityLoops"

    # Systems
    TOOL_FIT_ADOPTION = "ToolFitAdoption"
    AUTOMATION_MANUAL_WORK = "AutomationManualWork"
    RELIABILITY_ACCESS_DATA = "ReliabilityAccessData"

    # Policy
    COMPLIANCE_OVERHEAD = "ComplianceOverhead"
    POLICY_AMBIGUITY = "PolicyAmbiguity"
    GUARDRAIL_DESIGN = "GuardrailDesign"


# Tag → valid subtags mapping (enforced at write-time)
PYRAMID_TAXONOMY: dict[PyramidTag, frozenset[PyramidSubtag]] = {
    PyramidTag.STRATEGY: frozenset({
        PyramidSubtag.PRIORITIES,
        PyramidSubtag.CLARITY,
        PyramidSubtag.ROADMAP_ALIGNMENT,
    }),
    PyramidTag.GOVERNANCE: frozenset({
        PyramidSubtag.DECISION_RIGHTS,
        PyramidSubtag.APPROVAL_LATENCY,
        PyramidSubtag.ACCOUNTABILITY_ESCALATION,
    }),
    PyramidTag.STRUCTURE: frozenset({
        PyramidSubtag.OWNERSHIP_GAPS_OVERLAP,
        PyramidSubtag.SILOS_COLLABORATION,
        PyramidSubtag.COORDINATION_OVERHEAD,
    }),
    PyramidTag.CAPABILITY: frozenset({
        PyramidSubtag.SKILLS_GAP,
        PyramidSubtag.ROLE_CLARITY,
        PyramidSubtag.ENABLEMENT_DOCS,
    }),
    PyramidTag.CAPACITY: frozenset({
        PyramidSubtag.WORKLOAD_LOAD,
        PyramidSubtag.FOCUS_INTERRUPTIONS,
        PyramidSubtag.SUSTAINABILITY,
    }),
    PyramidTag.WAYS_OF_WORKING: frozenset({
        PyramidSubtag.PLANNING_CADENCE,
        PyramidSubtag.HANDOFFS,
        PyramidSubtag.INTER_TEAM_COORDINATION,
        PyramidSubtag.REWORK_QUALITY_LOOPS,
    }),
    PyramidTag.SYSTEMS: frozenset({
        PyramidSubtag.TOOL_FIT_ADOPTION,
        PyramidSubtag.AUTOMATION_MANUAL_WORK,
        PyramidSubtag.RELIABILITY_ACCESS_DATA,
    }),
    PyramidTag.POLICY: frozenset({
        PyramidSubtag.COMPLIANCE_OVERHEAD,
        PyramidSubtag.POLICY_AMBIGUITY,
        PyramidSubtag.GUARDRAIL_DESIGN,
    }),
}


def validate_pyramid_pair(tag: PyramidTag, subtag: PyramidSubtag) -> None:
    """Raise ValueError if subtag is not valid for the given tag."""
    valid = PYRAMID_TAXONOMY.get(tag)
    if valid is None:
        raise ValueError(f"Unknown pyramid tag: {tag}")
    if subtag not in valid:
        raise ValueError(
            f"Subtag {subtag!r} is not valid for tag {tag!r}. "
            f"Valid subtags: {sorted(s.value for s in valid)}"
        )


# ---------------------------------------------------------------------------
# Scoring enums
# ---------------------------------------------------------------------------

@unique
class TimeLostBand(StrEnum):
    FIFTEEN_MIN = "15m"
    ONE_HOUR = "1h"
    HALF_DAY = "HalfDay"
    FULL_DAY_PLUS = "FullDayPlus"
    UNKNOWN = "Unknown"


@unique
class FrequencyBand(StrEnum):
    MONTHLY = "Monthly"
    WEEKLY = "Weekly"
    SEVERAL_PER_WEEK = "SeveralPerWeek"
    DAILY = "Daily"
    UNKNOWN = "Unknown"


@unique
class UrgencyFlag(StrEnum):
    DELIVERY_BLOCKED = "DeliveryBlocked"
    MILESTONE_RISK = "MilestoneRisk"
    CUSTOMER_CHURN_RISK = "CustomerChurnRisk"
    SECURITY_COMPLIANCE_RISK = "SecurityComplianceRisk"
    NONE = "None"


@unique
class EstimateConfidence(StrEnum):
    LOW = "Low"
    MED = "Med"
    HIGH = "High"


@unique
class EvidenceStrength(StrEnum):
    QUOTE_ONLY = "QuoteOnly"
    QUOTE_PLUS_ARTIFACT = "QuotePlusArtifact"
    MULTI_ARTIFACT = "MultiArtifact"


@unique
class Misdiagnosis(StrEnum):
    YES = "Y"
    NO = "N"
    UNSURE = "Unsure"


# ---------------------------------------------------------------------------
# Meeting / approval enums
# ---------------------------------------------------------------------------

@unique
class OccurrenceStatus(StrEnum):
    DRAFT = "Draft"
    PUBLISHED = "Published"

@unique
class EligibilityStatus(StrEnum):
    ELIGIBLE = "Eligible"
    INELIGIBLE = "Ineligible"


@unique
class ApprovalStatus(StrEnum):
    PENDING = "Pending"
    APPROVED = "Approved"
    DISCARDED = "Discarded"
    EXPIRED = "Expired"


# ---------------------------------------------------------------------------
# Canonical constraint enums
# ---------------------------------------------------------------------------

@unique
class ConfidenceLevel(StrEnum):
    UNCONFIRMED = "Unconfirmed"
    CONFIRMED = "Confirmed"
    MULTI_SOURCE_CONFIRMED = "MultiSourceConfirmed"


@unique
class TrendLabel(StrEnum):
    UP = "Up"
    DOWN = "Down"
    FLAT = "Flat"


# ---------------------------------------------------------------------------
# Artifact type
# ---------------------------------------------------------------------------

@unique
class ArtifactType(StrEnum):
    NOTION = "Notion"
    ZENDESK = "Zendesk"
    OTHER = "Other"
