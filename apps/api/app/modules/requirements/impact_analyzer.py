import uuid
from collections import deque

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.repo_intel.models import Component, ComponentDependency


class ImpactedComponentNode(BaseModel):
    id: str
    name: str
    file_path: str
    category: str


class ImpactAnalysisResult(BaseModel):
    directly_affected: list[ImpactedComponentNode]
    upstream_consumers: list[ImpactedComponentNode]
    downstream_dependencies: list[ImpactedComponentNode]
    shared_component_risks: list[str]
    affected_test_files: list[str]
    blast_radius_count: int
    regression_risk: str


def analyze_impact(
    db: Session,
    *,
    snapshot_id: uuid.UUID | None,
    target_component_names: list[str],
) -> ImpactAnalysisResult:
    """Traverse the component dependency graph for a snapshot to compute affected components and regression risks."""
    if not snapshot_id or not target_component_names:
        return ImpactAnalysisResult(
            directly_affected=[],
            upstream_consumers=[],
            downstream_dependencies=[],
            shared_component_risks=[],
            affected_test_files=[],
            blast_radius_count=0,
            regression_risk="unknown",
        )

    components = list(db.scalars(select(Component).where(Component.snapshot_id == snapshot_id)).all())
    edges = list(db.scalars(select(ComponentDependency).where(ComponentDependency.snapshot_id == snapshot_id)).all())

    by_id = {c.id: c for c in components}
    by_name_lower = {c.name.lower(): c for c in components}

    children_map: dict[uuid.UUID, list[uuid.UUID]] = {}
    parents_map: dict[uuid.UUID, list[uuid.UUID]] = {}
    for edge in edges:
        children_map.setdefault(edge.source_component_id, []).append(edge.target_component_id)
        parents_map.setdefault(edge.target_component_id, []).append(edge.source_component_id)

    direct_ids: list[uuid.UUID] = []
    for name in target_component_names:
        match = by_name_lower.get(name.lower())
        if match and match.id not in direct_ids:
            direct_ids.append(match.id)

    def _bfs(start_ids: list[uuid.UUID], adjacency: dict[uuid.UUID, list[uuid.UUID]]) -> list[uuid.UUID]:
        visited = set(start_ids)
        queue = deque(start_ids)
        discovered: list[uuid.UUID] = []
        while queue:
            curr = queue.popleft()
            for nxt in adjacency.get(curr, []):
                if nxt not in visited:
                    visited.add(nxt)
                    discovered.append(nxt)
                    queue.append(nxt)
        return discovered

    upstream_ids = _bfs(direct_ids, parents_map)
    downstream_ids = _bfs(direct_ids, children_map)

    def _to_node(cid: uuid.UUID) -> ImpactedComponentNode:
        c = by_id[cid]
        return ImpactedComponentNode(id=str(c.id), name=c.name, file_path=c.file_path, category=c.category)

    shared_risks: list[str] = []
    affected_tests: set[str] = set()
    for cid in [*direct_ids, *upstream_ids]:
        c = by_id[cid]
        for tf in c.test_files:
            affected_tests.add(tf)
        consumer_count = len(parents_map.get(cid, []))
        if consumer_count > 1:
            shared_risks.append(f"{c.name} has {consumer_count} parent consumers; prop changes may cause regressions.")

    blast_count = len(set([*direct_ids, *upstream_ids, *downstream_ids]))
    regression_risk = "high" if shared_risks or len(upstream_ids) >= 3 else "medium" if upstream_ids else "low"

    return ImpactAnalysisResult(
        directly_affected=[_to_node(cid) for cid in direct_ids],
        upstream_consumers=[_to_node(cid) for cid in upstream_ids],
        downstream_dependencies=[_to_node(cid) for cid in downstream_ids],
        shared_component_risks=shared_risks,
        affected_test_files=sorted(affected_tests),
        blast_radius_count=blast_count,
        regression_risk=regression_risk,
    )
