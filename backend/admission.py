"""School application plans are separate from vacancies and do not call a model."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from admission_catalog import prepare_steps, programs_for
import events
from routes import Export, resolve, upcoming

router = APIRouter(prefix="/api/v1", tags=["career"])


class AdmissionRequest(Export):
    program_id: str | None = Field(default=None, min_length=1, max_length=64)


@router.post("/plan/admission")
def admission(data: AdmissionRequest, request: Request):
    snapshot, track, _ = resolve(request, data)
    if not track.get("school_area") or not snapshot.get("portrait", {}).get("grade"):
        raise HTTPException(422, "Подбор программ доступен в школьной карте.")
    programs = programs_for(track)
    selected = next((p for p in programs if p["id"] == data.program_id), None)
    if data.program_id and selected is None:
        raise HTTPException(422, "Этой программы больше нет в подборке. Выбери другую.")
    # A fallback from the general calendar is not a university open day. Only
    # offer a current, directly relevant event, with a reminder to check age.
    event = upcoming(track)
    if event and events.match(event, track) > 1:
        event = None
    return {
        "programs": programs,
        "selected": selected,
        "preparation": prepare_steps(track, snapshot["portrait"]["grade"]),
        "event": event,
    }
