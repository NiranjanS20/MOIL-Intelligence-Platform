from fastapi import APIRouter, HTTPException, Depends
import datetime
from app.schemas.responses import Envelope, MineWorkspaceData, ResponseMeta
from app.services.workspace_service import get_workspace
from app.api.v1.deps import require_role

router = APIRouter()

@router.get("/{mine_id}/workspace", response_model=Envelope[MineWorkspaceData])
def get_mine_workspace(
    mine_id: str,
    current_user: dict = Depends(require_role(["admin", "site_manager"])),
):
    """Returns precomputed workspace data. Pure memory read — no disk I/O."""
    try:
        data = get_workspace(mine_id)
        if current_user.get("role") != "admin":
            data = data.model_copy(update={"riskContributors": []})
        meta = ResponseMeta(
            model_version="v2.1.0-xgb",
            computed_at=datetime.datetime.utcnow().isoformat() + "Z"
        )
        return Envelope(success=True, data=data, meta=meta)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
