"""Initial schema for a fresh Compose volume."""
from src.models.account import Account
from src.models.audit import Event
from src.models.booth import Booth, BoothSlot
from src.models.booking import BookingOrder
from src.models.dataset import Dataset
from src.models.review import Review
from src.models.run import Run

SCHEMA = (Account, Dataset, Run, Review, Event, Booth, BoothSlot, BookingOrder)


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
