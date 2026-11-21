import json
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")
QUERIES = json.loads(Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())


@router.get("/analytics", response_class=HTMLResponse)
async def analytics(request: Request, conn=Depends(get_conn)):  # noqa: B008
    sections = []
    for q in QUERIES:
        optimizer = getattr(request.app.state, "optimizer", None)
        if optimizer is not None:
            pattern = optimizer.register_query(q["sql"])
            rows, cols, _ = await optimizer.promotion_controller.execute_rows(q["sql"], pattern)
        else:
            cur = await conn.execute(q["sql"])
            cols = [d[0] for d in cur.description]
            rows = await cur.fetchall()
        sections.append(
            {
                "id": q["query_id"],
                "cols": cols,
                "rows": [list(r) for r in rows][:50],
                "chart_json": json.dumps([[str(c) for c in r] for r in rows][:20], default=str),
            }
        )
    return templates.TemplateResponse(
        request,
        "analytics.html",
        {
            "sections": sections,
            "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        },
    )
