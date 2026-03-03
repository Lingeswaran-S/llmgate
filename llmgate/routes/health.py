from datetime import datetime

from fastapi import APIRouter

from llmgate.core.session import get_session_store

router = APIRouter()


@router.get("/health")
async def health():
    store = get_session_store()
    sessions = await store.all()
    total_cost = sum(s.cumulative_cost_usd for s in sessions.values())
    total_requests = sum(s.total_requests for s in sessions.values())
    return {
        "status": "ok",
        "timestamp": datetime.utcnow().isoformat(),
        "active_sessions": len(sessions),
        "total_requests": total_requests,
        "total_cost_usd": round(total_cost, 6),
        "sessions": [
            {
                "session_id": f"...{sid[-12:]}",
                "model": s.model,
                "tier": s.tier,
                "requests": s.total_requests,
                "cost_usd": round(s.cumulative_cost_usd, 6),
                "last_seen": s.last_seen.isoformat(),
            }
            for sid, s in sessions.items()
        ],
    }
