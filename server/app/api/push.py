from fastapi import APIRouter, Request

from ..push import Push
from ..schemas import PushDevice, PushPresence, PushResult, PushState, PushSubscribe, PushTest

router = APIRouter(prefix="/api/push")


def push(request: Request) -> Push:
    service: Push = request.app.state.push
    return service


@router.get("")
async def state(request: Request) -> PushState:
    service = push(request)
    _, key = await service.key()
    return PushState(public_key=key, devices=await service.devices())


@router.post("/devices", status_code=201)
async def subscribe(body: PushSubscribe, request: Request) -> PushDevice:
    return await push(request).subscribe(body)


@router.delete("/devices/{identifier}", status_code=204)
async def remove(identifier: str, request: Request) -> None:
    await push(request).remove(identifier)


@router.post("/test")
async def test(body: PushTest, request: Request) -> PushResult:
    sent, failed = await push(request).send(
        "Aether",
        "Notifications work on this device.",
        only=body.device_id,
        tag="test",
        quiet_if_watching=False,
    )
    return PushResult(sent=sent, failed=failed)


@router.post("/presence", status_code=204)
async def presence(body: PushPresence, request: Request) -> None:
    """The app says whether it's on screen, so a device that's showing Aether isn't pinged."""
    push(request).seen(body.device_id, body.visible)
