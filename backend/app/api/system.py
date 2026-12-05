"""Health, metrics and deterministic scanner demo pages."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db_session
from app.models.scan import ScanRun
from app.services import metrics
import logging

router = APIRouter()


logger = logging.getLogger("app.main")


@router.get("/")
def read_root():
    return {"message": "Web Accessibility Assistant API is running"}


@router.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "web-accessibility-assistant-backend",
    }


@router.get("/metrics", include_in_schema=False)
def metrics_endpoint(db: Session = Depends(get_db_session)):
    """Expose process metrics in the Prometheus text exposition format.

    Queue depth and total worker attempts are refreshed from the database at
    scrape time (the queue-depth count is backed by
    ``ix_scan_runs_status_started_at`` from migration 9848b576f075) so the
    numbers also cover a separately running scan worker. All other values are
    per-process counters. Returns 404 when ``METRICS_ENABLED`` is false.
    """
    if not metrics.metrics_enabled():
        raise HTTPException(status_code=404, detail="Metrics are disabled.")
    try:
        queued_count = db.scalar(
            select(func.count()).select_from(ScanRun).where(ScanRun.status == "queued")
        )
        worker_attempts = db.scalar(
            select(func.coalesce(func.sum(ScanRun.worker_attempts), 0))
        )
        metrics.set_scan_queue_depth(int(queued_count or 0))
        metrics.set_scan_worker_attempts_total(int(worker_attempts or 0))
    except Exception:  # pragma: no cover - metrics must render even if the DB hiccups
        logger.warning("failed to refresh database-backed scan metrics", exc_info=True)
    return Response(
        content=metrics.render_prometheus(),
        media_type=metrics.PROMETHEUS_CONTENT_TYPE,
    )


@router.get("/test/page-bad", response_class=HTMLResponse)
def test_bad_page():
    return """
    <html>
      <body>
        <a href="/more">click here</a>
        <img src="/image.png">
        <h1>Main heading</h1>
        <h3>Skipped heading level</h3>
        <div id="duplicate-id">First block</div>
        <div id="duplicate-id">Second block</div>

        <!-- Additional issues for axe-core detection -->
        <p style="color: #aaa; background-color: #fff;">Low contrast text</p>
        <button></button>
        <form>
          <input type="text">
          <select><option>Pick one</option></select>
        </form>
        <marquee>Scrolling text</marquee>
        <table>
          <tr><td>Data without headers</td><td>Another cell</td></tr>
        </table>
      </body>
    </html>
    """


@router.get("/test/page-js-rendered", response_class=HTMLResponse)
def test_js_rendered_page():
    return """
    <html lang="en">
      <head>
        <title>JavaScript rendered accessibility test</title>
      </head>
      <body>
        <h1>JavaScript rendered test page</h1>
        <div id="app">Initial static content is accessible.</div>
        <script>
          window.setTimeout(() => {
            const app = document.getElementById("app");
            app.innerHTML = `
              <section>
                <h2>Rendered content</h2>
                <img src="/dynamic-product.png">
                <a href="/dynamic-details">click here</a>
                <button></button>
              </section>
            `;
          }, 150);
        </script>
      </body>
    </html>
    """
