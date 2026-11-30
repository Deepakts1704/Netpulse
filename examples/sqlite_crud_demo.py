from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.models import DeviceRow


def main() -> None:
    with TemporaryDirectory() as temporary_directory:
        database_path = Path(temporary_directory) / "crud-demo.db"
        engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(bind=engine)

        device_id = uuid4()
        with Session(engine) as session:
            session.add(
                DeviceRow(
                    device_id=device_id,
                    name="demo-router",
                    device_type="router",
                    ip_address="192.0.2.10",
                    status="online",
                )
            )
            session.commit()
        print(f"CREATE: added demo-router ({device_id})")

        with Session(engine) as session:
            device = session.scalar(
                select(DeviceRow).where(DeviceRow.device_id == device_id)
            )
            assert device is not None
            print(f"READ: found {device.name} at {device.ip_address}")

            device.status = "offline"
            session.commit()
            print(f"UPDATE: changed {device.name} status to {device.status}")

        with Session(engine) as session:
            device = session.get(DeviceRow, device_id)
            assert device is not None
            session.delete(device)
            session.commit()
            print(f"DELETE: removed demo-router ({device_id}) with session.delete()")

        engine.dispose()


if __name__ == "__main__":
    main()