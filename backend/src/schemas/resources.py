from datetime import datetime, timezone


def utc(value: datetime | None):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def dataset_view(dataset, include_rows=False):
    item = {
        "id": dataset.id, "name": dataset.name, "count": len(dataset.rows),
        "checksum": dataset.checksum, "author": dataset.author, "created_at": utc(dataset.created_at),
    }
    if include_rows:
        item["rows"] = dataset.rows
    return item


def run_view(run, include_result=False):
    item = {
        "id": run.id, "dataset_id": run.dataset_id, "label": run.label, "parameter": run.parameter,
        "status": run.status, "error": run.error, "actor": run.actor,
        "created_at": utc(run.created_at), "started_at": utc(run.started_at),
        "finished_at": utc(run.finished_at),
    }
    if include_result:
        item["result"] = run.result
    return item


def review_view(review):
    return {
        "id": review.id, "run_id": review.run_id, "decision": review.decision,
        "samples": review.samples, "note": review.note, "reviewer": review.reviewer,
        "created_at": utc(review.created_at),
    }


def audit_view(event):
    return {"actor": event.actor, "action": event.action, "subject": event.subject, "created_at": utc(event.created_at)}


def slot_view(slot, order=None):
    return {
        "id": slot.id, "booth": slot.booth_code, "starts": slot.starts, "ends": slot.ends,
        "is_open": slot.is_open, "sample_id": slot.sample_id,
        "team": order.team if order else None, "order_key": order.key if order else None,
    }


def order_view(order, replayed=False):
    return {
        "key": order.key, "run_id": order.run_id, "team": order.team,
        "slot_date": order.slot_date.isoformat(), "actor": order.actor,
        "created_at": utc(order.created_at), "items": order.items, "replayed": replayed,
        "selected": sum(1 for item in order.items if item["decision"] == "selected"),
        "rejected": sum(1 for item in order.items if item["decision"] == "rejected"),
    }
