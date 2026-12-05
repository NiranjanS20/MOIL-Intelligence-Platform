import asyncio
import uuid
from datetime import datetime, timezone
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from app.db.session import get_db_session
from app.api.v1.deps import require_role, get_current_user

# Reporting modules
from app.reporting.data_admin import fetch_admin_mine_data, fetch_admin_aggregate_data
from app.reporting.data_industry import fetch_industry_data
from app.reporting.charts import (
    render_production_chart, render_shortfall_chart, render_cause_chart,
    render_action_chart, render_ops_chart, render_blast_chart, render_supply_chart
)
from app.reporting.pdf_service import generate_pdf

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/reports", tags=["Reporting"])


async def _process_admin_mine_report(db: AsyncSession, report_id: str, mine_id: str, start: str, end: str, current_user: dict):
    try:
        data = await fetch_admin_mine_data(db, mine_id, start, end)

        dates = [d["date"] for d in data.get("production", [])]
        actual = [d["actual_tonnage"] for d in data.get("production", [])]
        target = [d["target_tonnage"] for d in data.get("production", [])]
        forecast = [d["forecast_tonnage"] for d in data.get("production", [])]
        prod_chart = render_production_chart(dates, actual, target, forecast)

        risk_levels = [d["risk_level"] for d in data.get("shortfall", [])]
        counts = [d["count"] for d in data.get("shortfall", [])]
        shortfall_chart = render_shortfall_chart(risk_levels, counts)

        features = [d["feature_name"] for d in data.get("causes", [])]
        shap_values = [float(d["avg_shap"]) for d in data.get("causes", [])]
        cause_chart = render_cause_chart(features, shap_values)

        statuses = [d["status"] for d in data.get("actions", [])]
        action_counts = [1 for _ in data.get("actions", [])]
        action_chart = render_action_chart(statuses, action_counts)

        ops_entries = data.get("ops_entries", [])
        ops_chart = render_ops_chart(list(range(len(ops_entries))), ops_entries)

        reasons = [d["reason_code"] for d in data.get("blast_delays", [])]
        freqs = [d["count"] for d in data.get("blast_delays", [])]
        blast_chart = render_blast_chart(reasons, freqs)

        context = {
            "report_id": report_id,
            "report_title": f"Admin Operations Report - {mine_id.upper()}",
            "mine": data.get("mine", {}),
            "period_start": start,
            "period_end": end,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generated_by": current_user.get("sub") or current_user.get("user_id") or "System",
            "model_versions": data.get("model_versions", "Unknown Versions"),
            "corrective_actions": data.get("actions", []),
            "prospectivity": data.get("prospectivity", []),
            "equipment": data.get("equipment", []),
            "value_forecast": data.get("value_forecast", []),
            "charts": {
                "production_chart": prod_chart,
                "shortfall_chart": shortfall_chart,
                "cause_chart": cause_chart,
                "action_chart": action_chart,
                "ops_chart": ops_chart,
                "blast_chart": blast_chart
            },
            "provenance": {
                "prod_real": sum(1 for d in data.get("production", []) if d.get("is_real_anchor")),
                "prod_synth": sum(1 for d in data.get("production", []) if d.get("is_synthetic")),
                "shortfall_real": sum(d.get("count", 0) for d in data.get("shortfall", []) if d.get("has_real")),
                "shortfall_synth": sum(d.get("count", 0) for d in data.get("shortfall", []) if not d.get("has_real"))
            }
        }

        filepath, content_hash = await generate_pdf(report_id, "admin_mine_report.html", context)

        await db.execute(text("""
            UPDATE generated_reports
            SET status = 'generated', file_path = :path, content_hash = :hash
            WHERE report_id = :id
        """), {"path": filepath, "hash": content_hash, "id": report_id})
        await db.commit()
    except Exception as e:
        logger.error(f"Error generating admin report {report_id}: {e}")
        await db.execute(text("UPDATE generated_reports SET status = 'failed' WHERE report_id = :id"), {"id": report_id})
        await db.commit()


async def _process_industry_report(db: AsyncSession, report_id: str, start: str, end: str, current_user: dict):
    try:
        data = await fetch_industry_data(db, start, end)

        dates = sorted(list(set(d["date"] for d in data.get("supply", []))))
        lines_by_mine = {}
        for row in data.get("supply", []):
            mine = row["mine_name"]
            if mine not in lines_by_mine:
                lines_by_mine[mine] = []
            lines_by_mine[mine].append(row["forecast_tonnage"])

        supply_chart = render_supply_chart(dates, lines_by_mine)

        context = {
            "report_id": report_id,
            "report_title": "Industry Supply Reliability Outlook",
            "period_start": start,
            "period_end": end,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generated_by": current_user.get("sub") or current_user.get("user_id") or "System",
            "model_versions": data.get("model_versions", "Unknown Versions"),
            "product_grades": data.get("grades", []),
            "compliance": data.get("compliance", []),
            "source_comparison": data.get("comparison", []),
            "total_tonnage": data.get("total", {}).get("total_tonnage", 0),
            "total_value": data.get("total", {}).get("total_value", 0),
            "charts": {
                "supply_chart": supply_chart
            },
            "provenance": {
                "prod_synth": sum(1 for d in data.get("supply", []) if d.get("is_synthetic")),
                "prod_real": sum(1 for d in data.get("supply", []) if d.get("is_real_anchor"))
            }
        }

        filepath, content_hash = await generate_pdf(report_id, "industry_report.html", context)

        await db.execute(text("""
            UPDATE generated_reports
            SET status = 'generated', file_path = :path, content_hash = :hash
            WHERE report_id = :id
        """), {"path": filepath, "hash": content_hash, "id": report_id})
        await db.commit()
    except Exception as e:
        logger.error(f"Error generating industry report {report_id}: {e}")
        await db.execute(text("UPDATE generated_reports SET status = 'failed' WHERE report_id = :id"), {"id": report_id})
        await db.commit()


def _validate_report_uuid(report_id: str) -> str:
    """Validate report_id is a strict UUID before querying DB or filesystem."""
    try:
        return str(uuid.UUID(report_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid report_id format: expected UUID.") from exc


def _normalize_mine_slug(val: str | None) -> str:
    return (val or "").lower().replace(" ", "-").replace("_", "-").strip()


def _authorize_report_access(report_type: str | None, mine_id: str | None, generated_by: str | None, current_user: dict) -> None:
    """Enforce ownership/role authorization on report status and download endpoints."""
    role = current_user.get("role")
    user_id = current_user.get("sub") or current_user.get("user_id") or current_user.get("name")
    if role == "admin":
        return
    if role == "site_manager":
        assigned_mine = _normalize_mine_slug(current_user.get("assigned_mine_id") or "dongri-buzurg")
        target_mine = _normalize_mine_slug(mine_id)
        if report_type != "admin_mine" or (target_mine != assigned_mine and generated_by != user_id):
            raise HTTPException(status_code=403, detail="Not authorized to access this mine report.")
        return
    if role == "industry_viewer":
        if report_type != "industry":
            raise HTTPException(status_code=403, detail="Industry Viewers can only access industry supply reports.")
        return
    raise HTTPException(status_code=403, detail="You do not have permission to access this report.")


@router.post("/admin/{mine_id}", dependencies=[Depends(require_role(["admin", "site_manager"]))])
async def generate_admin_report(
    mine_id: str,
    period_start: str,
    period_end: str,
    background_tasks: BackgroundTasks,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    current_user: dict = Depends(get_current_user)
):
    if current_user["role"] == "site_manager" and current_user.get("assigned_mine_id") != mine_id and mine_id != "overview":
        raise HTTPException(status_code=403, detail="Not authorized for this mine.")

    report_id = str(uuid.uuid4())
    actor = current_user.get("sub") or current_user.get("user_id") or current_user.get("name")

    await db.execute(text("""
        INSERT INTO generated_reports (report_id, report_type, mine_id, period_start, period_end, generated_by, generated_at, status)
        VALUES (:id, 'admin_mine', :mine, :start, :end, :user, :at, 'pending')
    """), {
        "id": report_id, "mine": mine_id, "start": period_start, "end": period_end,
        "user": actor, "at": datetime.now(timezone.utc)
    })
    await db.commit()

    background_tasks.add_task(_process_admin_mine_report, db, report_id, mine_id, period_start, period_end, current_user)

    return {"report_id": report_id, "status": "pending"}


@router.post("/industry", dependencies=[Depends(require_role(["admin", "industry_viewer"]))])
async def generate_industry_report(
    period_start: str,
    period_end: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db_session),
    current_user: dict = Depends(get_current_user)
):
    report_id = str(uuid.uuid4())
    actor = current_user.get("sub") or current_user.get("user_id") or current_user.get("name")

    await db.execute(text("""
        INSERT INTO generated_reports (report_id, report_type, mine_id, period_start, period_end, generated_by, generated_at, status)
        VALUES (:id, 'industry', :start, :end, :user, :at, 'pending')
    """), {
        "id": report_id, "start": period_start, "end": period_end,
        "user": actor, "at": datetime.now(timezone.utc)
    })
    await db.commit()

    background_tasks.add_task(_process_industry_report, db, report_id, period_start, period_end, current_user)

    return {"report_id": report_id, "status": "pending"}


@router.get("/download/{report_id}")
async def download_report(
    report_id: str = Depends(_validate_report_uuid),
    current_user: dict = Depends(require_role(["admin", "site_manager", "industry_viewer"])),
    db: AsyncSession = Depends(get_db_session),
):
    res = await db.execute(
        text("SELECT status, file_path, report_type, mine_id, generated_by FROM generated_reports WHERE report_id = :id"),
        {"id": report_id},
    )
    row = res.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Report not found")

    _authorize_report_access(row[2], row[3], row[4], current_user)

    from app.reporting.pdf_service import OUTPUT_DIR

    pdf_filename = f"{report_id}.pdf"
    out_real = os.path.realpath(OUTPUT_DIR)
    candidate_path = row[1] or os.path.join(out_real, pdf_filename)
    resolved_path = os.path.realpath(candidate_path)
    if os.path.commonpath([out_real, resolved_path]) != out_real:
        raise HTTPException(status_code=403, detail="Invalid report path.")

    exists = await asyncio.to_thread(os.path.isfile, resolved_path)
    if not exists:
        raise HTTPException(status_code=404, detail="Report file not found")

    return FileResponse(
        path=resolved_path,
        filename=pdf_filename,
        media_type='application/pdf',
        headers={"Content-Disposition": f"attachment; filename={pdf_filename}"}
    )


@router.get("/{report_id}")
async def get_report_status(
    report_id: str = Depends(_validate_report_uuid),
    current_user: dict = Depends(require_role(["admin", "site_manager", "industry_viewer"])),
    db: AsyncSession = Depends(get_db_session),
):
    res = await db.execute(
        text("SELECT status, file_path, content_hash, report_type, mine_id, generated_by FROM generated_reports WHERE report_id = :id"),
        {"id": report_id},
    )
    row = res.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Report not found")

    _authorize_report_access(row[3], row[4], row[5], current_user)

    return {
        "report_id": report_id,
        "status": row[0],
        "download_url": f"/api/v1/reports/download/{report_id}" if row[0] == "generated" else None,
        "content_hash": row[2]
    }


@router.patch("/{report_id}/archive", dependencies=[Depends(require_role(["admin"]))])
async def archive_report(
    report_id: str = Depends(_validate_report_uuid),
    db: AsyncSession = Depends(get_db_session),
):
    res = await db.execute(text("SELECT status FROM generated_reports WHERE report_id = :id"), {"id": report_id})
    if not res.fetchone():
        raise HTTPException(status_code=404, detail="Report not found")

    await db.execute(text("""
        UPDATE generated_reports
        SET status = 'archived'
        WHERE report_id = :id
    """), {"id": report_id})
    await db.commit()

    return {"report_id": report_id, "status": "archived"}
