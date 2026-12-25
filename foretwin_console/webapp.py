"""Web operator console for a twin repository (``foretwin-console web``).

A small read-only HTTP API over :class:`TwinQuery` plus a static single-page client (plain
HTML, SVG and three.js, all served locally so the console works without internet access).
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from foretwin_console.query import DECISION_LABEL, TwinQuery, records, rgb

STATIC = Path(__file__).with_name("static")
FIELDS = ("decision", "p_change", "confidence", "evidence", "reason", "age")


def create_app(root: Path, block_px: int = 24) -> FastAPI:
    q = TwinQuery(root, block_px)
    app = FastAPI(title="foretwin twin console", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def no_stale_client(request: Any, call_next: Any) -> Any:
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    def version_ok(v: int) -> int:
        if not 0 <= v <= q.n_versions:
            raise HTTPException(404, f"version {v} outside 0..{q.n_versions}")
        return v

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        st = q.status()
        return {
            **{
                k: getattr(st, k)
                for k in (
                    "strategy",
                    "config_hash",
                    "n_versions",
                    "n_blocks",
                    "block_px",
                    "grid_px",
                    "ledger_rows",
                    "storage_bytes",
                    "full_snapshot_bytes",
                )
            },
            "root": Path(st.root).as_posix(),
            "base_time": st.base_time.isoformat(),
            "n_side": q.n_side,
            "block_m": block_px * 10,
            "decisions": DECISION_LABEL,
        }

    @app.get("/api/versions")
    def versions() -> list[dict[str, Any]]:
        tl = q.timeline()
        cols = [
            "version",
            "UPDATE",
            "RETAIN",
            "DEFER",
            "delta_bytes",
            "cumulative_delta_bytes",
            "mean_p_change",
            "update_frac",
            "retain_frac",
            "defer_frac",
        ]
        out = []
        for r in tl.to_dict("records"):
            row = {
                c: (float(r[c]) if isinstance(r[c], float | np.floating) else int(r[c]))
                for c in cols
            }
            row["time"] = r["time"].isoformat()
            out.append(row)
        return out

    @app.get("/api/grid/{version}")
    def grid(version: int, field: str = Query("decision")) -> dict[str, Any]:
        version_ok(version)
        if field not in FIELDS:
            raise HTTPException(400, f"field must be one of {FIELDS}")
        if field == "age":
            g = (version - q.last_write(version).astype(np.int32)).astype(np.float32)
        elif version == 0:
            g = np.full((q.n_side, q.n_side), np.nan, np.float32)
        else:
            g = q.grid(version, field).astype(np.float32)
        vals = [None if not np.isfinite(x) else round(float(x), 4) for x in g.ravel()]
        return {"version": version, "field": field, "n": q.n_side, "values": vals}

    @app.get("/api/written")
    def written() -> dict[str, Any]:
        """Blocks written by every version (the sparse deltas), for the space-time view."""
        return {
            "n": q.n_side,
            "versions": [
                {
                    "version": v,
                    "time": q.version_time(v).isoformat(),
                    "blocks": q.delta_blocks(v).tolist(),
                }
                for v in range(1, q.n_versions + 1)
            ],
        }

    @app.get("/api/twin/{version}.png")
    def twin_png(version: int, step: int = Query(2, ge=1, le=8)) -> Response:
        from PIL import Image

        version_ok(version)
        img = rgb(q.as_of(version))[::step, ::step]
        buf = io.BytesIO()
        Image.fromarray(img).save(buf, format="PNG")
        return Response(
            buf.getvalue(), media_type="image/png", headers={"Cache-Control": "max-age=3600"}
        )

    @app.get("/api/block/{block}")
    def block(block: int) -> dict[str, Any]:
        try:
            h = q.block_history(block)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        r, c = q.block_rc(block)
        rows = [
            {
                "version": int(x.version),
                "time": x.time.isoformat(),
                "decision": int(x.decision),
                "decision_label": x.decision_label,
                "reason_label": x.reason_label,
                "p_change": float(x.p_change),
                "confidence": float(x.confidence),
                "evidence": float(x.evidence),
            }
            for x in records(h)
        ]
        return {"block": block, "row": r, "col": c, "history": rows}

    @app.get("/api/ledger/{version}.csv")
    def ledger_csv(version: int) -> Response:
        version_ok(version)
        data = q.ledger(version).to_csv(index=False)
        return Response(
            data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="ledger_v{version:04d}.csv"'},
        )

    return app
