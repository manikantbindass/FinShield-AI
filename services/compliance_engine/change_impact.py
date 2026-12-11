from sqlalchemy import and_, case, func, or_, select

from apps.api import schema_v1 as s
from apps.api.compliance_schema import control_profiles
from apps.api.regulatory_change_schema import change_reports, control_systems, systems
from apps.api.regulatory_schema_v1 import document_metadata
from services.compliance_engine.grounding import terms
from services.document_engine.change_diff import clause_key, compare_clauses, indexed_clauses

MAX_REPORTED_CHANGES = 100


def find_predecessor(db, org_id, document, classification, explicit_id, *, existing=False):
    regulations = s.regulations
    same_context = (
        regulations.c.org_id == org_id,
        regulations.c.synthetic == document["synthetic"],
    )
    if explicit_id is not None:
        published = regulations.c.published_on
        on = document["published_on"]
        previous = db.scalar(
            select(regulations.c.id).where(
                *same_context,
                regulations.c.id == explicit_id,
                published < on if existing else published <= on,
            )
        )
        if previous is None:
            ordering = "earlier than" if existing else "no later than"
            raise ValueError(
                f"Select an indexed predecessor in this workspace dated {ordering} the upload, "
                "with the same synthetic status"
            )
        return previous, "EXPLICIT"

    number = classification["document_number"]
    known_number = document_metadata.c.document_number
    same_number = func.lower(known_number) == number.lower() if number else None
    same_title = func.lower(regulations.c.title) == document["title"].lower()
    match = or_(same_number, and_(same_title, known_number.is_(None))) if number else same_title
    identity_rank = case((same_number, 1), else_=0) if number else regulations.c.synthetic
    candidates = db.execute(
        select(regulations.c.id, regulations.c.published_on, identity_rank.label("identity_rank"))
        .outerjoin(document_metadata, document_metadata.c.regulation_id == regulations.c.id)
        .where(
            *same_context,
            func.lower(regulations.c.publisher) == document["publisher"].lower(),
            regulations.c.published_on < document["published_on"],
            or_(
                document_metadata.c.document_kind == classification["document_kind"],
                document_metadata.c.document_kind.is_(None),
            ),
            match,
        )
        .order_by(identity_rank.desc(), regulations.c.published_on.desc(), regulations.c.id)
        .limit(2)
    ).all()
    if len(candidates) == 2 and candidates[0][1:] == candidates[1][1:]:
        return None, "AMBIGUOUS"
    return (candidates[0].id, "AUTOMATIC") if candidates else (None, "NO_PREDECESSOR")


def edition_passages(db, org_id, edition):
    chunk = s.chunks
    return db.execute(
        select(chunk.c.id, chunk.c.page, chunk.c.position, chunk.c.content)
        .where(chunk.c.org_id == org_id, chunk.c.regulation_id == edition)
        .order_by(chunk.c.position)
    ).mappings()


def linked_requirement(statement, possible_keys):
    exact = clause_key(statement)
    if exact in possible_keys:
        return exact
    words = terms(statement) - {"require"}
    ranked = []
    for key in possible_keys:
        shared = len(words & terms(key))
        if shared >= 3 and shared / len(words) >= 0.7:
            ranked.append((shared, key))
    ranked.sort(reverse=True)
    if ranked and (len(ranked) == 1 or ranked[0][0] > ranked[1][0]):
        return ranked[0][1]
    return None


def approved_impacts(db, org_id, previous, old_clauses, old_chunks, changes):
    changed = {key: index for index, (key, _, before, _) in enumerate(changes, 1) if before}
    requirement = s.requirements
    mapping = s.control_mappings
    control = s.controls
    rows = db.execute(
        select(
            requirement.c.id,
            requirement.c.statement,
            requirement.c.chunk_id,
            mapping.c.id.label("mapping_id"),
            control.c.id.label("control_uuid"),
            control.c.code,
            control.c.title,
            control_profiles.c.owner,
            control_profiles.c.risk_if_missing,
        )
        .join(s.chunks, s.chunks.c.id == requirement.c.chunk_id)
        .outerjoin(mapping, mapping.c.requirement_id == requirement.c.id)
        .outerjoin(control, control.c.id == mapping.c.control_id)
        .outerjoin(control_profiles, control_profiles.c.control_uuid == control.c.id)
        .where(
            requirement.c.org_id == org_id,
            requirement.c.review_state == "APPROVED",
            s.chunks.c.regulation_id == previous,
        )
        .order_by(requirement.c.id, control.c.code)
    )
    requirements, controls = {}, {}
    matched = {}
    for row in rows:
        if row.id not in matched:
            keys = {key for key in old_chunks[str(row.chunk_id)] if old_clauses[key]["obligation"]}
            matched[row.id] = linked_requirement(row.statement, keys)
        key = matched[row.id]
        if key not in changed:
            continue
        affected = requirements.setdefault(
            row.id,
            {
                "id": str(row.id),
                "statement": row.statement,
                "source": old_clauses[key],
                "change_number": changed[key],
                "control_codes": [],
            },
        )
        if row.control_uuid is not None:
            affected["control_codes"].append(row.code)
            controls[row.control_uuid] = {
                "id": str(row.control_uuid),
                "code": row.code,
                "name": row.title,
                "owner": row.owner,
                "risk_if_missing": row.risk_if_missing,
            }
    affected_systems = []
    if controls:
        rows = db.execute(
            select(systems.c.id, systems.c.name, control.c.code)
            .join(control_systems, control_systems.c.system_id == systems.c.id)
            .join(control, control.c.id == control_systems.c.control_id)
            .where(control_systems.c.org_id == org_id, control.c.id.in_(controls))
            .order_by(systems.c.name, control.c.code)
        )
        by_system = {}
        for row in rows:
            item = by_system.setdefault(
                row.id, {"id": str(row.id), "name": row.name, "control_codes": []}
            )
            item["control_codes"].append(row.code)
        affected_systems = list(by_system.values())
    return (
        list(requirements.values()),
        sorted(controls.values(), key=lambda item: item["code"]),
        affected_systems,
    )


def build_impact(db, org_id, edition, previous, basis):
    report = {
        "comparison_basis": basis,
        "change_count": 0,
        "obligation_change_count": 0,
        "changes": [],
        "affected_requirements": [],
        "affected_controls": [],
        "affected_systems": [],
        "recommended_actions": [],
    }
    if previous is None:
        report["recommended_actions"] = [
            "Confirm the predecessor before treating this upload as a revision."
            if basis == "AMBIGUOUS"
            else "Review source requirements and record approved mappings for this baseline."
        ]
        return "BASELINE", "NONE", report
    before, chunks = indexed_clauses(edition_passages(db, org_id, previous))
    after, _ = indexed_clauses(edition_passages(db, org_id, edition))
    changes = compare_clauses(before, after)
    if not changes:
        return "UNCHANGED", "NONE", report
    entries = [
        {
            "number": index,
            "type": kind,
            "before": old,
            "after": new,
            "obligation_change": bool((old and old["obligation"]) or (new and new["obligation"])),
        }
        for index, (_, kind, old, new) in enumerate(changes, 1)
    ]
    obligation_count = sum(item["obligation_change"] for item in entries)
    requirements, controls, affected_systems = (
        approved_impacts(db, org_id, previous, before, chunks, changes)
        if obligation_count
        else ([], [], [])
    )
    actions = ["Review the quoted edition differences before adopting any changes."]
    if obligation_count:
        actions.append(
            "Confirm changed, added, and removed obligations and update approved requirement mappings."
        )
    if controls:
        actions.append(
            "Assign the affected control owners to review implementation guidance and evidence."
        )
    if affected_systems:
        actions.append(
            "Review the linked systems with their owners and validate control coverage before rollout."
        )
    if obligation_count and (not controls or not affected_systems):
        actions.append(
            "Complete missing requirement-to-control or control-to-system links during review."
        )
    if len(entries) > MAX_REPORTED_CHANGES:
        actions.append("Review both editions for changes beyond the excerpts shown here.")
    report.update(
        change_count=len(entries),
        obligation_change_count=obligation_count,
        changes=sorted(entries, key=lambda item: (not item["obligation_change"], item["number"]))[
            :MAX_REPORTED_CHANGES
        ],
        affected_requirements=requirements,
        affected_controls=controls,
        affected_systems=affected_systems,
        recommended_actions=actions,
    )
    severity = "LOW"
    if obligation_count:
        severity = "HIGH"
    if any(item["risk_if_missing"] == "CRITICAL" for item in controls):
        severity = "CRITICAL"
    return "CHANGED", severity, report


def record_impact(db, org_id, edition, previous, basis):
    status, severity, report = build_impact(db, org_id, edition, previous, basis)
    db.execute(
        change_reports.insert().values(
            org_id=org_id,
            regulation_id=edition,
            previous_regulation_id=previous,
            status=status,
            severity=severity,
            report=report,
        )
    )
