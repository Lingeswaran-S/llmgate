from fastapi import APIRouter, Request

router = APIRouter()


@router.post("/v1/messages")
async def messages_endpoint(request: Request):
    return await request.app.state.pipeline.handle(request)
