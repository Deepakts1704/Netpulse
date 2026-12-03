import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.database import SessionLocal
from app.models import DeviceCreate, DeviceStatus, DeviceType
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository


SEED_DEVICES = (
    ("Cisco-Core-Router-01", "router", "192.168.60.11", "online"),
    ("Branch-Router-02", "router", "192.168.60.12", "offline"),
    ("Office-Router-03", "router", "192.168.60.13", "online"),
    ("Edge-Router-04", "router", "192.168.60.14", "online"),
    ("Lab-Router-05", "router", "192.168.60.15", "offline"),
    ("Cisco-Edge-Switch-01", "switch", "10.20.60.21", "online"),
    ("Floor-Switch-02", "switch", "10.20.60.22", "online"),
    ("Branch-Switch-03", "switch", "10.20.60.23", "offline"),
    ("Lab-Switch-04", "switch", "10.20.60.24", "online"),
    ("Access-Switch-05", "switch", "10.20.60.25", "online"),
    ("App-Server-01", "server", "172.16.60.31", "online"),
    ("Database-Server-02", "server", "172.16.60.32", "online"),
    ("Backup-Server-03", "server", "172.16.60.33", "offline"),
    ("File-Server-04", "server", "172.16.60.34", "online"),
    ("Monitoring-Server-05", "server", "172.16.60.35", "online"),
)


def seed_devices(session: Session) -> tuple[int, int]:
    repository = SQLAlchemyDeviceRepository(session)
    existing_devices = repository.list_devices()
    existing_names = {device.name for device in existing_devices}
    existing_ips = {device.ip_address for device in existing_devices}
    existing_ids = {device.device_id for device in existing_devices}
    inserted = 0
    skipped = 0

    for name, device_type, ip_address, status in SEED_DEVICES:
        device_id = uuid5(NAMESPACE_URL, f"netpulse-seed:{ip_address}")
        if name in existing_names or ip_address in existing_ips or device_id in existing_ids:
            skipped += 1
            continue

        repository.add_device(
            DeviceCreate(
                device_id=device_id,
                name=name,
                device_type=DeviceType(device_type),
                ip_address=ip_address,
                status=DeviceStatus(status),
            )
        )
        existing_names.add(name)
        existing_ips.add(ip_address)
        existing_ids.add(device_id)
        inserted += 1

    return inserted, skipped


def main() -> None:
    with SessionLocal() as session:
        try:
            inserted, skipped = seed_devices(session)
            session.commit()
        except Exception:
            session.rollback()
            raise
    print(f"Inserted {inserted} demo devices; skipped {skipped} existing records.")


if __name__ == "__main__":
    main()