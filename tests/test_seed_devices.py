from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import Base
from app.db.models import DeviceRow
from scripts.seed_devices import SEED_DEVICES, seed_devices


def test_seed_inserts_exact_records_idempotently_and_preserves_existing(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'seed-test.db'}")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    original_id = uuid4()

    try:
        with Session(engine) as session:
            session.add(
                DeviceRow(
                    device_id=original_id,
                    name="Original-Device",
                    device_type="server",
                    ip_address="198.51.100.10",
                    status="online",
                )
            )
            session.commit()

        with session_factory() as session:
            assert seed_devices(session) == (15, 0)
            session.commit()

        with session_factory() as session:
            assert seed_devices(session) == (0, 15)
            session.commit()
            rows = session.scalars(select(DeviceRow)).all()

        seeded = {row.name: row for row in rows if row.name != "Original-Device"}
        assert len(rows) == 16
        assert set(seeded) == {row[0] for row in SEED_DEVICES}
        assert seeded["Cisco-Core-Router-01"].ip_address == "192.168.60.11"
        assert seeded["Branch-Router-02"].status == "offline"
        assert seeded["Cisco-Edge-Switch-01"].device_type == "switch"
        assert seeded["App-Server-01"].device_type == "server"
        assert any(row.device_id == original_id for row in rows)
    finally:
        engine.dispose()