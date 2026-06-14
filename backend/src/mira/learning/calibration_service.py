"""Calibration tooling: sample export, label intake, agreement report.

Produces the *measurement* data for the evidence-extractor calibration loop
(`.scratch/Fable_review.md` P4). The pure agreement math lives in
``calibration_report``; this service joins it to the database — sampling
completed conversations, emitting blind hand-labelling packages, importing the
filled sheets, and rendering the Markdown agreement report.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from collections import defaultdict
from dataclasses import dataclass

import aiosqlite

from ..storage.calibration_repository import CalibrationLabelRepository
from ..storage.evidence_repository import EvidenceRepository
from ..storage.exercise_repository import ExerciseRepository
from ..storage.course_repository import CourseRepository
from ..storage.pipeline_audit_repository import PipelineAuditRepository
from ..summarization.summarizer import LEARNING_EVIDENCE_PIPELINE_NAME
from .calibration_report import STATUS_LABELS, CalibrationRecord, render_markdown_report

# Statuses a human may assign on the label sheet (= extractor statuses + the
# calibration-only no_evidence bucket).
LABEL_SET = set(STATUS_LABELS)

_LABEL_CSV_COLUMNS = [
    "conv_id",
    "objective_id",
    "objective_slug",
    "kind",
    "human_status",
]


@dataclass(frozen=True)
class _SampledConv:
    conv_id: str
    kind: str
    exercise_id: int | None


@dataclass(frozen=True)
class CalibrationUnit:
    """One (conversation x objective) unit to be labelled."""

    conv_id: str
    kind: str
    objective_id: int | None
    objective_slug: str
    objective_label: str
    extractor_status: str
    extractor_confidence: str | None
    event_ids: list[int]
    evidence_excerpt: str | None


def _decode_slug_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return []
    return [str(item) for item in decoded] if isinstance(decoded, list) else []


class CalibrationService:
    def __init__(
        self,
        *,
        conn: aiosqlite.Connection,
        audit_repo: PipelineAuditRepository,
        evidence_repo: EvidenceRepository,
        exercise_repo: ExerciseRepository,
        course_repo: CourseRepository,
        calibration_repo: CalibrationLabelRepository,
    ) -> None:
        self._conn = conn
        self._audit_repo = audit_repo
        self._evidence_repo = evidence_repo
        self._exercise_repo = exercise_repo
        self._course_repo = course_repo
        self._calibration_repo = calibration_repo

    # ------------------------------------------------------------------
    # Deliverable 1: sample export
    # ------------------------------------------------------------------

    async def build_sample_zip(self, *, n: int = 20) -> bytes:
        convs = await self._sample_convs(n)
        label_rows: list[dict] = []
        answer_rows: list[dict] = []

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for conv in convs:
                units = await self._units_for_conv(conv)
                latest_audit = await self._latest_extraction_audit(conv.conv_id)
                conv_dir = f"conversations/{conv.kind}__{conv.conv_id}"
                zf.writestr(
                    f"{conv_dir}/transcript.md",
                    self._render_transcript(conv, latest_audit),
                )
                zf.writestr(
                    f"{conv_dir}/context.md",
                    self._render_context(conv, latest_audit),
                )
                for unit in units:
                    label_rows.append(
                        {
                            "conv_id": unit.conv_id,
                            "objective_id": unit.objective_id
                            if unit.objective_id is not None
                            else "",
                            "objective_slug": unit.objective_slug,
                            "kind": unit.kind,
                            "human_status": "",  # blind — instructor fills this in
                        }
                    )
                    answer_rows.append(
                        {
                            "conv_id": unit.conv_id,
                            "objective_id": unit.objective_id,
                            "objective_slug": unit.objective_slug,
                            "objective_label": unit.objective_label,
                            "kind": unit.kind,
                            "extractor_status": unit.extractor_status,
                            "extractor_confidence": unit.extractor_confidence,
                            "event_ids": unit.event_ids,
                            "evidence_excerpt": unit.evidence_excerpt,
                        }
                    )

            zf.writestr("labels.csv", self._render_labels_csv(label_rows))
            zf.writestr("answers.json", json.dumps(answer_rows, indent=2, sort_keys=True))
            zf.writestr("README.md", self._render_readme(len(convs), len(label_rows)))

        return buf.getvalue()

    async def _sample_convs(self, n: int) -> list[_SampledConv]:
        """Up to ``n`` completed conversations, stratified across kinds.

        Eligible = at least one *succeeded* learning-evidence extraction has run.
        Deterministic (ordered by conv_id, round-robin across kinds) so repeated
        exports of an unchanged DB diff cleanly.
        """
        async with self._conn.execute(
            "SELECT s.conv_id, s.kind, s.exercise_id FROM sessions s"
            " WHERE s.archived = 0 AND EXISTS ("
            "   SELECT 1 FROM pipeline_audit_logs p"
            "   WHERE p.conv_id = s.conv_id AND p.pipeline_name = ?"
            "   AND p.status = 'succeeded')"
            " ORDER BY s.conv_id",
            (LEARNING_EVIDENCE_PIPELINE_NAME,),
        ) as cur:
            rows = await cur.fetchall()

        by_kind: dict[str, list[_SampledConv]] = defaultdict(list)
        for conv_id, kind, exercise_id in rows:
            by_kind[kind or "unknown"].append(
                _SampledConv(conv_id=conv_id, kind=kind or "unknown", exercise_id=exercise_id)
            )

        # Round-robin across kinds for an even stratified spread.
        chosen: list[_SampledConv] = []
        kinds = sorted(by_kind)
        cursors = {kind: 0 for kind in kinds}
        while len(chosen) < n:
            advanced = False
            for kind in kinds:
                if cursors[kind] < len(by_kind[kind]):
                    chosen.append(by_kind[kind][cursors[kind]])
                    cursors[kind] += 1
                    advanced = True
                    if len(chosen) >= n:
                        break
            if not advanced:
                break
        return chosen

    async def _latest_extraction_audit(self, conv_id: str):
        logs = await self._audit_repo.list_logs(
            pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME, conv_id=conv_id
        )
        succeeded = [log for log in logs if log.status == "succeeded"]
        return succeeded[-1] if succeeded else (logs[-1] if logs else None)

    async def _units_for_conv(self, conv: _SampledConv) -> list[CalibrationUnit]:
        events = await self._evidence_repo.list_events(conv_id=conv.conv_id)
        by_slug: dict[str, list] = defaultdict(list)
        for event in events:
            source = event.source_json if isinstance(event.source_json, dict) else {}
            slug = source.get("objective_slug")
            if not slug:
                slug = (
                    f"objective-{event.objective_id}"
                    if event.objective_id is not None
                    else "unmapped"
                )
            by_slug[slug].append(event)

        slug_meta: dict[str, tuple[int | None, str]] = {}
        targeted_slugs: list[str] = []
        exercise = (
            await self._exercise_repo.get(conv.exercise_id)
            if conv.exercise_id is not None
            else None
        )
        if exercise is not None:
            targeted_slugs = _decode_slug_list(exercise.objective_ids_json)
            if exercise.course_run_id is not None:
                for obj in await self._course_repo.list_objectives(exercise.course_run_id):
                    slug_meta[obj.slug] = (obj.id, obj.label)

        units: list[CalibrationUnit] = []
        ordered_slugs = list(dict.fromkeys([*targeted_slugs, *by_slug.keys()]))
        for slug in ordered_slugs:
            obj_id, label = slug_meta.get(slug, (None, slug))
            slug_events = by_slug.get(slug, [])
            if slug_events:
                latest = max(slug_events, key=lambda e: e.id)
                units.append(
                    CalibrationUnit(
                        conv_id=conv.conv_id,
                        kind=conv.kind,
                        objective_id=latest.objective_id if latest.objective_id is not None else obj_id,
                        objective_slug=slug,
                        objective_label=label,
                        extractor_status=latest.status,
                        extractor_confidence=latest.confidence,
                        event_ids=sorted(e.id for e in slug_events),
                        evidence_excerpt=latest.evidence_excerpt,
                    )
                )
            else:
                units.append(
                    CalibrationUnit(
                        conv_id=conv.conv_id,
                        kind=conv.kind,
                        objective_id=obj_id,
                        objective_slug=slug,
                        objective_label=label,
                        extractor_status="no_evidence",
                        extractor_confidence=None,
                        event_ids=[],
                        evidence_excerpt=None,
                    )
                )
        return units

    @staticmethod
    def _render_labels_csv(rows: list[dict]) -> str:
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=_LABEL_CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return out.getvalue()

    @staticmethod
    def _render_transcript(conv: _SampledConv, audit) -> str:
        transcript = None
        if audit is not None and isinstance(audit.input_json, dict):
            transcript = audit.input_json.get("transcript")
        body = transcript or "_No transcript captured in the extraction audit log._"
        return (
            f"# Transcript — {conv.conv_id}\n\n"
            f"Kind: {conv.kind}\n\n---\n\n{body}\n"
        )

    @staticmethod
    def _render_context(conv: _SampledConv, audit) -> str:
        lines = [f"# Exercise & Objectives — {conv.conv_id}", ""]
        input_json = audit.input_json if audit is not None and isinstance(audit.input_json, dict) else {}
        exercise = input_json.get("exercise") or {}
        if exercise:
            lines.extend(
                [
                    f"- Title: {exercise.get('title')}",
                    f"- Kind: {exercise.get('kind')}",
                    f"- Description: {exercise.get('description')}",
                    f"- Completion criteria: {exercise.get('completion_criteria')}",
                    "",
                ]
            )
        lines.append("## Objectives")
        lines.append("")
        objectives = input_json.get("objectives") or []
        if not objectives:
            lines.append("_No objective definitions captured._")
        for obj in objectives:
            lines.append(f"### `{obj.get('slug')}` — {obj.get('label')}")
            if obj.get("description"):
                lines.append(f"{obj['description']}")
            approved = obj.get("approved_success_criteria") or []
            exercise_criteria = obj.get("exercise_success_criteria") or []
            if approved:
                lines.append("- Approved success criteria:")
                lines.extend(f"  - {c}" for c in approved)
            if exercise_criteria:
                lines.append("- Exercise success criteria:")
                lines.extend(f"  - {c}" for c in exercise_criteria)
            lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _render_readme(conv_count: int, unit_count: int) -> str:
        statuses = ", ".join(f"`{s}`" for s in STATUS_LABELS)
        return (
            "# Evidence Calibration Sample\n\n"
            f"This package contains {conv_count} conversation(s) and "
            f"{unit_count} (conversation x objective) units to hand-label.\n\n"
            "## How to label\n\n"
            "1. For each conversation, read `transcript.md` (exactly what the "
            "extractor saw) and `context.md` (exercise + objective definitions "
            "with success criteria).\n"
            "2. Open `labels.csv`. Each row is one objective in one conversation, "
            "with the extractor's verdict **withheld** (blind labelling).\n"
            "3. Fill the `human_status` column with the status you judge from the "
            "transcript, one of:\n"
            f"   {statuses}\n"
            "   Use `no_evidence` when the conversation gave you nothing to judge "
            "that objective on.\n"
            "4. Leave `human_status` blank for any unit you choose not to label "
            "(it is skipped on import).\n"
            "5. Upload the filled `labels.csv` to the label-import endpoint, then "
            "fetch the agreement report.\n\n"
            "`answers.json` holds the extractor's verdicts — do not read it until "
            "after you have labelled, so the sheet stays blind.\n"
        )

    # ------------------------------------------------------------------
    # Deliverable 2: label intake
    # ------------------------------------------------------------------

    async def import_labels_csv(self, *, csv_text: str, labeller: str) -> dict:
        reader = csv.DictReader(io.StringIO(csv_text))
        imported = 0
        skipped = 0
        errors: list[str] = []
        for line_no, row in enumerate(reader, start=2):
            conv_id = (row.get("conv_id") or "").strip()
            slug = (row.get("objective_slug") or "").strip()
            status = (row.get("human_status") or "").strip()
            if not status:
                skipped += 1
                continue
            if not conv_id or not slug:
                errors.append(f"line {line_no}: missing conv_id or objective_slug")
                continue
            if status not in LABEL_SET:
                errors.append(f"line {line_no}: invalid human_status '{status}'")
                continue
            objective_id = self._parse_optional_int(row.get("objective_id"))
            await self._calibration_repo.upsert(
                conv_id=conv_id,
                objective_id=objective_id,
                objective_slug=slug,
                labeller=labeller,
                human_status=status,
            )
            imported += 1
        return {"imported": imported, "skipped": skipped, "errors": errors}

    @staticmethod
    def _parse_optional_int(value) -> int | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None

    # ------------------------------------------------------------------
    # Deliverable 3: agreement report
    # ------------------------------------------------------------------

    async def build_report_markdown(self, *, labeller: str) -> str:
        records = await self._records_for_labeller(labeller)
        return render_markdown_report(
            records, title=f"Evidence Calibration Report — {labeller}"
        )

    async def _records_for_labeller(self, labeller: str) -> list[CalibrationRecord]:
        labels = await self._calibration_repo.list_for_labeller(labeller)
        records: list[CalibrationRecord] = []
        kind_cache: dict[str, str] = {}
        for label in labels:
            kind = kind_cache.get(label.conv_id)
            if kind is None:
                kind = await self._conv_kind(label.conv_id)
                kind_cache[label.conv_id] = kind
            verdict, confidence, excerpt = await self._extractor_verdict(
                label.conv_id, label.objective_slug
            )
            records.append(
                CalibrationRecord(
                    conv_id=label.conv_id,
                    objective_id=label.objective_id,
                    objective_slug=label.objective_slug,
                    exercise_kind=kind,
                    extractor_status=verdict,
                    extractor_confidence=confidence,
                    human_status=label.human_status,
                    evidence_excerpt=excerpt,
                )
            )
        return records

    async def _conv_kind(self, conv_id: str) -> str:
        async with self._conn.execute(
            "SELECT kind FROM sessions WHERE conv_id = ?", (conv_id,)
        ) as cur:
            row = await cur.fetchone()
        return (row[0] if row and row[0] else "unknown")

    async def _extractor_verdict(
        self, conv_id: str, slug: str
    ) -> tuple[str, str | None, str | None]:
        """The extractor's live verdict for one (conv, objective slug) unit.

        Authoritative source of truth (events are immutable). Reduces multiple
        events for the same objective to the most recent one; returns
        ``no_evidence`` when the extractor stayed silent.
        """
        events = await self._evidence_repo.list_events(conv_id=conv_id)
        matching = []
        for event in events:
            source = event.source_json if isinstance(event.source_json, dict) else {}
            event_slug = source.get("objective_slug") or (
                f"objective-{event.objective_id}" if event.objective_id is not None else "unmapped"
            )
            if event_slug == slug:
                matching.append(event)
        if not matching:
            return "no_evidence", None, None
        latest = max(matching, key=lambda e: e.id)
        return latest.status, latest.confidence, latest.evidence_excerpt
