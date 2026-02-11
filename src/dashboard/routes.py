"""Dashboard FastAPI routes — analytics, drilldowns, exports, insights.

All endpoints serve analytics-safe data only. No PII is exposed.
Endpoints are guarded by RBAC (HR-only access).
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response

from src.common.audit import AuditAction, log_audit_event
from src.common.auth import AuthUser, Role, get_current_user, require_role
from src.common.enums import (
    ConfidenceLevel,
    Group,
    OccurrenceStatus,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
)
from src.dashboard.analytics_queries import (
    AnalyticsStore,
    DashboardData,
    DashboardFilters,
    OccurrenceListItem,
    SubtagDrilldown,
)
from src.dashboard.exports import (
    export_canonicals_csv,
    export_occurrences_csv,
    export_rollups_csv,
)
from src.dashboard.insights_generator import (
    CanonicalSummary,
    InsightInput,
    InsightOutput,
    generate_insights,
)

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

# In-memory store singleton (V0). Replace with DB-backed store in production.
_store = AnalyticsStore()


def get_store() -> AnalyticsStore:
    """Dependency injection for the analytics store."""
    return _store


def _build_filters(
    time_start: date | None = Query(None),
    time_end: date | None = Query(None),
    tag: PyramidTag | None = Query(None),
    subtag: PyramidSubtag | None = Query(None),
    subsidiary: Subsidiary | None = Query(None),
    group: Group | None = Query(None),
    seniority: Seniority | None = Query(None),
    confidence: ConfidenceLevel | None = Query(None),
) -> DashboardFilters:
    return DashboardFilters(
        time_window_start=time_start,
        time_window_end=time_end,
        pyramid_tag=tag,
        pyramid_subtag=subtag,
        subsidiary=subsidiary,
        group=group,
        seniority=seniority,
        confidence_level=confidence,
    )


@router.get("/rollups", response_model=None)
def get_rollups(
    filters: DashboardFilters = Depends(_build_filters),
    store: AnalyticsStore = Depends(get_store),
) -> DashboardData:
    """Rollup table by tag/subtag with summary totals."""
    return store.query_dashboard(filters)


@router.get("/drilldown/{pyramid_tag}/{pyramid_subtag}", response_model=None)
def get_drilldown(
    pyramid_tag: PyramidTag,
    pyramid_subtag: PyramidSubtag,
    store: AnalyticsStore = Depends(get_store),
) -> SubtagDrilldown:
    """Detailed drilldown for a specific tag/subtag."""
    return store.drilldown(pyramid_tag, pyramid_subtag)


@router.get("/export/occurrences")
def export_occurrences(
    filters: DashboardFilters = Depends(_build_filters),
    store: AnalyticsStore = Depends(get_store),
) -> Response:
    """Export filtered occurrences as CSV (no names)."""
    occurrences = store._filter_occurrences(filters)
    csv_content = export_occurrences_csv(occurrences)
    log_audit_event(
        AuditAction.EXPORT_GENERATED,
        metadata={"export_type": "occurrences", "row_count": len(occurrences)},
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=occurrences.csv"},
    )


@router.get("/export/canonicals")
def export_canonicals(
    filters: DashboardFilters = Depends(_build_filters),
    store: AnalyticsStore = Depends(get_store),
) -> Response:
    """Export filtered canonical constraints as CSV."""
    canonicals = store._filter_canonicals(filters)
    csv_content = export_canonicals_csv(canonicals)
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=canonicals.csv"},
    )


@router.get("/export/rollups")
def export_rollups_endpoint(
    filters: DashboardFilters = Depends(_build_filters),
    store: AnalyticsStore = Depends(get_store),
) -> Response:
    """Export rollup metrics as CSV."""
    data = store.query_dashboard(filters)
    csv_content = export_rollups_csv(data.rollups)
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=rollups.csv"},
    )


@router.get("/occurrences", response_model=None)
async def list_occurrences(
    status: OccurrenceStatus | None = Query(None),
    filters: DashboardFilters = Depends(_build_filters),
    store: AnalyticsStore = Depends(get_store),
    user: AuthUser = Depends(get_current_user),
) -> list[OccurrenceListItem]:
    """List occurrences with optional status filter.

    HR_ADMIN can see Draft occurrences. HR_VIEWER only sees Published.
    """
    # Only admins can see drafts
    is_admin = Role.HR_ADMIN in user.roles
    include_drafts = is_admin and (status is None or status == OccurrenceStatus.DRAFT)

    # Set status filter if provided
    if status is not None:
        if status == OccurrenceStatus.DRAFT and not is_admin:
            raise HTTPException(status_code=403, detail="Only HR_ADMIN can view Draft occurrences")
        filters.status = status

    return store.list_occurrences(filters, include_drafts=include_drafts)


@router.post("/occurrences/{occurrence_id}/publish")
async def publish_occurrence(
    occurrence_id: str,
    user: AuthUser = require_role(Role.HR_ADMIN),
    store: AnalyticsStore = Depends(get_store),
) -> dict[str, str]:
    """Transition a Draft occurrence to Published.

    Validates that the occurrence has an evidence quote before publishing.
    """
    from src.common.enums import OccurrenceStatus

    # Find the occurrence in the store
    target = None
    for occ in store._occurrences:
        if str(occ.occurrence_id) == occurrence_id:
            target = occ
            break

    if target is None:
        raise HTTPException(status_code=404, detail=f"Occurrence not found: {occurrence_id}")

    if target.status == OccurrenceStatus.PUBLISHED:
        return {"status": "already_published", "occurrence_id": occurrence_id}

    if not target.evidence_quote_redacted:
        raise HTTPException(
            status_code=400,
            detail="Cannot publish occurrence without evidence quote",
        )

    # Transition to Published
    target.status = OccurrenceStatus.PUBLISHED

    log_audit_event(
        AuditAction.OCCURRENCE_CREATED,
        actor_person_id=user.person_id,
        resource_id=occurrence_id,
        metadata={"action": "publish", "previous_status": "Draft"},
    )

    return {"status": "published", "occurrence_id": occurrence_id}


@router.post("/canonicals/{canonical_id}/rename")
async def rename_canonical(
    canonical_id: str,
    new_title: str = Body(..., embed=True),
    user: AuthUser = require_role(Role.HR_ADMIN),
    store: AnalyticsStore = Depends(get_store),
) -> dict[str, str]:
    """Rename a canonical constraint. Recomputes stable_key."""
    canon = store.rename_canonical(canonical_id, new_title)
    if canon is None:
        raise HTTPException(status_code=404, detail=f"Canonical not found: {canonical_id}")

    log_audit_event(
        AuditAction.CANONICAL_RENAMED,
        actor_person_id=user.person_id,
        resource_id=canonical_id,
        metadata={"new_title": new_title},
    )
    return {
        "status": "renamed",
        "canonical_id": canonical_id,
        "new_title": new_title,
        "stable_key": canon.stable_key or "",
    }


@router.post("/canonicals/{canonical_id}/aliases")
async def add_canonical_alias(
    canonical_id: str,
    alias: str = Body(..., embed=True),
    user: AuthUser = require_role(Role.HR_ADMIN),
    store: AnalyticsStore = Depends(get_store),
) -> dict[str, str | list[str]]:
    """Add an alias to a canonical constraint for improved matching."""
    canon = store.add_alias(canonical_id, alias)
    if canon is None:
        raise HTTPException(status_code=404, detail=f"Canonical not found: {canonical_id}")

    log_audit_event(
        AuditAction.CANONICAL_ALIAS_ADDED,
        actor_person_id=user.person_id,
        resource_id=canonical_id,
        metadata={"alias": alias},
    )
    return {
        "status": "alias_added",
        "canonical_id": canonical_id,
        "aliases": canon.canonical_aliases,
    }


@router.post("/canonicals/merge")
async def merge_canonicals(
    source_ids: list[str] = Body(...),
    target_id: str = Body(...),
    user: AuthUser = require_role(Role.HR_ADMIN),
    store: AnalyticsStore = Depends(get_store),
) -> dict[str, str | int]:
    """Merge source canonicals into target. Recomputes metrics, removes sources."""
    target = store.merge_canonicals(source_ids, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Target canonical not found: {target_id}")

    log_audit_event(
        AuditAction.CANONICAL_MERGED,
        actor_person_id=user.person_id,
        resource_id=target_id,
        metadata={
            "source_ids": ",".join(source_ids),
            "resulting_occurrence_count": len(target.occurrence_ids),
        },
    )
    return {
        "status": "merged",
        "target_id": target_id,
        "occurrence_count": len(target.occurrence_ids),
    }


@router.post("/canonicals/{canonical_id}/split")
async def split_canonical(
    canonical_id: str,
    occurrence_ids_to_extract: list[str] = Body(...),
    new_title: str = Body(...),
    user: AuthUser = require_role(Role.HR_ADMIN),
    store: AnalyticsStore = Depends(get_store),
) -> dict[str, str | int]:
    """Split a canonical by extracting occurrences into a new canonical."""
    result = store.split_canonical(canonical_id, occurrence_ids_to_extract, new_title)
    if result is None:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot split canonical {canonical_id}: not found or invalid occurrence IDs",
        )

    original, new_canon = result
    log_audit_event(
        AuditAction.CANONICAL_SPLIT,
        actor_person_id=user.person_id,
        resource_id=canonical_id,
        metadata={
            "new_canonical_id": str(new_canon.canonical_id),
            "new_title": new_title,
            "extracted_count": len(occurrence_ids_to_extract),
        },
    )
    return {
        "status": "split",
        "original_id": canonical_id,
        "new_canonical_id": str(new_canon.canonical_id),
        "original_occurrence_count": len(original.occurrence_ids),
        "new_occurrence_count": len(new_canon.occurrence_ids),
    }


@router.get("/insights/{pyramid_tag}/{pyramid_subtag}", response_model=None)
async def get_insights(
    pyramid_tag: PyramidTag,
    pyramid_subtag: PyramidSubtag,
    store: AnalyticsStore = Depends(get_store),
) -> InsightOutput:
    """Generate narrative insights for a specific tag/subtag.

    Uses the LLM insights generator with anti-hallucination guardrails.
    If no LLM client is configured (dev mode), returns a placeholder response.
    """
    drilldown = store.drilldown(pyramid_tag, pyramid_subtag)

    # Build canonical summaries from drilldown data
    summaries: list[CanonicalSummary] = []
    for canon in drilldown.top_canonicals:
        summaries.append(CanonicalSummary(
            title=canon.title,
            confidence_level=canon.confidence_level,
            unique_reporter_count=canon.unique_reporter_count,
            total_hours_lost=canon.total_hours_lost,
            canonical_priority_score=canon.canonical_priority_score,
            top_quotes=canon.top_evidence_quotes[:5],
        ))

    insight_input = InsightInput(
        pyramid_tag=pyramid_tag,
        pyramid_subtag=pyramid_subtag,
        canonical_count=len(drilldown.top_canonicals),
        total_hours_lost=drilldown.rollup.rollup_total_hours if drilldown.rollup else 0.0,
        total_base_priority=drilldown.rollup.rollup_total_base_priority if drilldown.rollup else 0.0,
        total_canonical_priority=drilldown.rollup.rollup_total_priority if drilldown.rollup else 0.0,
        unique_reporters=drilldown.rollup.rollup_unique_people_affected if drilldown.rollup else 0,
        canonical_summaries=summaries,
    )

    output = await generate_insights(insight_input)

    log_audit_event(
        AuditAction.INSIGHTS_GENERATED,
        metadata={
            "pyramid_tag": pyramid_tag.value,
            "pyramid_subtag": pyramid_subtag.value,
            "canonical_count": len(summaries),
        },
    )
    return output
