from fastapi import APIRouter, Depends

from src.routes.dependencies import current_account, staff
from src.schemas.requests import BookRequest, PlanRequest, SlotToggle
from src.services import retest

router = APIRouter(dependencies=[Depends(current_account)])


@router.get("/retest/booths")
def booths(date: str):
    return retest.board(date)


@router.post("/retest/plan")
def plan(body: PlanRequest):
    return retest.plan(body)


@router.post("/retest/orders", status_code=201)
def book(body: BookRequest, account=Depends(staff)):
    return retest.confirm(body, account.email)


@router.get("/retest/orders")
def orders(date: str):
    return retest.list_orders(date)


@router.get("/retest/orders/{key}")
def order(key: str):
    return retest.get_order(key)


@router.post("/retest/slots/{slot_id}")
def toggle(slot_id: str, body: SlotToggle, account=Depends(staff)):
    return retest.set_slot(slot_id, body.is_open, account.email)
