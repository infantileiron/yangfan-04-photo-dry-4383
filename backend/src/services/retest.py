from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.business import retest as planning
from src.business.photo_recipe import parse_trials
from src.config.settings import Session
from src.constants.workflow import Stage
from src.models.booth import Booth, BoothSlot
from src.models.booking import BookingOrder
from src.schemas.resources import order_view, slot_view
from src.services import datasets, runs
from src.services.audit import record


def parse_day(value):
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(422, "排班日期应使用 YYYY-MM-DD。") from exc


def ensure_booths(db):
    if db.scalar(select(Booth.code).limit(1)) is not None:
        return
    for number, code in enumerate(planning.BOOTH_CODES, 1):
        db.add(Booth(code=code, name=f"霁格 {number:02d} 号相亭"))
    db.flush()


def ensure_slots(db, day):
    ensure_booths(db)
    booths = db.scalars(select(Booth.code).order_by(Booth.code)).all()
    existing = set(db.execute(
        select(BoothSlot.booth_code, BoothSlot.starts).where(BoothSlot.slot_date == day)
    ).all())
    created = []
    for code in booths:
        for starts, ends in planning.SLOT_TEMPLATE:
            if (code, starts) in existing:
                continue
            slot = BoothSlot(booth_code=code, slot_date=day, starts=starts, ends=ends)
            try:
                with db.begin_nested():
                    db.add(slot)
                    db.flush()
                created.append(slot)
            except IntegrityError:
                continue
    return created


def board(day_value):
    day = parse_day(day_value)
    with Session.begin() as db:
        ensure_slots(db, day)
        booths = db.scalars(select(Booth).order_by(Booth.code)).all()
        slots = db.scalars(
            select(BoothSlot).where(BoothSlot.slot_date == day)
            .order_by(BoothSlot.booth_code, BoothSlot.starts)
        ).all()
        orders = {
            order.id: order for order in
            db.scalars(select(BookingOrder).where(BookingOrder.slot_date == day))
        }
        return {
            "date": day.isoformat(),
            "booths": [{"code": booth.code, "name": booth.name} for booth in booths],
            "slots": [slot_view(slot, orders.get(slot.order_id)) for slot in slots],
        }


def succeeded_run(db, run_id):
    run = runs.require(db, run_id)
    if run.status != Stage.SUCCEEDED.value or not run.result:
        raise HTTPException(409, "计算成功后才能安排返测。")
    return run


def build_strips(db, run, rows, submitted, probabilities):
    candidates = {trial.sample_id: trial for trial in parse_trials(rows)[1]}
    recommended = {row["sample_id"]: row["recommended_s"] for row in run.result["rows"]}
    known_booths = set(db.scalars(select(Booth.code)).all())
    strips = []
    if submitted is None:
        for sample_id, trial in sorted(candidates.items()):
            strips.append({
                "sample_id": sample_id,
                "condition": planning.suggest_condition(trial.features),
                "booths": sorted(known_booths),
                "p_over": probabilities[sample_id],
                "recommended_s": recommended.get(sample_id),
            })
        return strips
    seen = set()
    for entry in submitted:
        sample_id = entry.sample_id
        if sample_id not in candidates:
            raise HTTPException(422, f"{sample_id} 不是这次计算的待试纸。")
        if sample_id in seen:
            raise HTTPException(422, f"{sample_id} 在单内重复。")
        seen.add(sample_id)
        booths = list(dict.fromkeys(entry.booths))
        unknown = set(booths) - known_booths
        if unknown:
            raise HTTPException(422, f"相亭编号不存在：{'、'.join(sorted(unknown))}。")
        strips.append({
            "sample_id": sample_id, "condition": entry.condition, "booths": booths,
            "p_over": probabilities[sample_id], "recommended_s": recommended.get(sample_id),
        })
    return strips


def open_slots(db, day):
    slots = db.scalars(
        select(BoothSlot).where(BoothSlot.slot_date == day)
        .order_by(BoothSlot.starts, BoothSlot.booth_code)
    ).all()
    return slots, [
        {"id": slot.id, "booth": slot.booth_code, "starts": slot.starts, "ends": slot.ends}
        for slot in slots if slot.is_open and slot.order_id is None
    ]


def plan(body):
    day = parse_day(body.slot_date)
    with Session.begin() as db:
        run = succeeded_run(db, body.run_id)
        dataset = datasets.require(db, run.dataset_id)
        ensure_slots(db, day)
        probabilities = planning.exceedance_probabilities(dataset.rows, run.parameter)
        strips = build_strips(db, run, dataset.rows, body.strips, probabilities)
        slots, free = open_slots(db, day)
        items = planning.schedule(strips, free)
        return {
            "date": day.isoformat(),
            "strips": strips,
            "items": items,
            "pool": {"open": len(free), "total": len(slots)},
        }


def confirm(body, actor):
    day = parse_day(body.slot_date)
    with Session() as db:
        existing = db.scalar(select(BookingOrder).where(BookingOrder.key == body.key))
        if existing is not None:
            return order_view(existing, replayed=True)
        run = succeeded_run(db, body.run_id)
        dataset = datasets.require(db, run.dataset_id)
        probabilities = planning.exceedance_probabilities(dataset.rows, run.parameter)
    try:
        with Session.begin() as db:
            run = succeeded_run(db, body.run_id)
            dataset = datasets.require(db, run.dataset_id)
            ensure_slots(db, day)
            slots = db.scalars(
                select(BoothSlot).where(BoothSlot.slot_date == day)
                .order_by(BoothSlot.starts, BoothSlot.booth_code).with_for_update()
            ).all()
            free = [
                {"id": slot.id, "booth": slot.booth_code, "starts": slot.starts, "ends": slot.ends}
                for slot in slots if slot.is_open and slot.order_id is None
            ]
            strips = build_strips(db, run, dataset.rows, body.strips, probabilities)
            items = planning.schedule(strips, free)
            order = BookingOrder(
                key=body.key, run_id=run.id, team=body.team, slot_date=day,
                actor=actor, items=items,
            )
            db.add(order)
            db.flush()
            booked = {item["slot_id"]: item for item in items if item["decision"] == "selected"}
            for slot in slots:
                item = booked.get(slot.id)
                if item is not None:
                    slot.order_id = order.id
                    slot.sample_id = item["sample_id"]
            record(db, actor, "retest_booked", order.id)
            return order_view(order)
    except IntegrityError:
        with Session() as db:
            existing = db.scalar(select(BookingOrder).where(BookingOrder.key == body.key))
            if existing is None:
                raise
            return order_view(existing, replayed=True)


def set_slot(slot_id, is_open, actor):
    with Session.begin() as db:
        slot = db.get(BoothSlot, slot_id)
        if slot is None:
            raise HTTPException(404, "空档不存在。")
        if slot.order_id is not None:
            raise HTTPException(409, "该时段已被预约，不能调整。")
        slot.is_open = is_open
        record(db, actor, "retest_slot_opened" if is_open else "retest_slot_closed", slot.id)
        return slot_view(slot)


def list_orders(day_value):
    day = parse_day(day_value)
    with Session() as db:
        orders = db.scalars(
            select(BookingOrder).where(BookingOrder.slot_date == day)
            .order_by(BookingOrder.created_at.desc(), BookingOrder.id.desc())
        ).all()
        return [order_view(order) for order in orders]


def get_order(key):
    with Session() as db:
        order = db.scalar(select(BookingOrder).where(BookingOrder.key == key))
        if order is None:
            raise HTTPException(404, "预约单不存在。")
        return order_view(order)
