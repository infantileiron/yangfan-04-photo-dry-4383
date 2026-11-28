import json
from datetime import date

from sqlalchemy import func, select

from migrations.bootstrap import migrate
from src.business.demo import demo_rows
from src.business.profile import PROFILE
from src.business.retest import SLOT_TEMPLATE
from src.config.settings import Session, engine
from src.constants.workflow import Role
from src.models.account import Account
from src.models.booth import BoothSlot
from src.models.dataset import Dataset
from src.services.datasets import save_in
from src.services.retest import ensure_slots
from src.utils.csv_data import parse_csv, render_csv
from src.utils.passwords import hash_password

PASSWORD = "Yangfan-demo-2026"
DEMO_SLOT_DATE = date(2026, 11, 25)


def seed():
    columns = PROFILE["columns"]
    rows = parse_csv(render_csv(demo_rows(), [column["key"] for column in columns]), columns)
    with Session.begin() as db:
        for role in Role:
            email = f"{role.value}@demo.local"
            if db.get(Account, email) is None:
                db.add(Account(email=email, role=role.value, password_hash=hash_password(PASSWORD)))
        db.flush()
        item, created = save_in(db, PROFILE["seed_name"], rows, "seed", audit=False)
        fresh_slots = ensure_slots(db, DEMO_SLOT_DATE)
        template = [starts for starts, _ in SLOT_TEMPLATE]
        if len(fresh_slots) == len(template) * 18:
            for slot in fresh_slots:
                booth_number = int(slot.booth_code.rsplit("T", 1)[1])
                slot.is_open = (booth_number + template.index(slot.starts)) % 3 == 0
        return {
            "accounts": db.scalar(select(func.count()).select_from(Account)),
            "datasets": db.scalar(select(func.count()).select_from(Dataset)),
            "slots": db.scalar(select(func.count()).select_from(BoothSlot)),
            "rows": len(item.rows), "checksum": item.checksum, "created": created,
        }


if __name__ == "__main__":
    migrate(engine)
    print(json.dumps(seed(), ensure_ascii=False))
