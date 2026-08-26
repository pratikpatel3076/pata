import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent

os.environ.setdefault("PATA_ENVIRONMENT", "test")
os.environ.setdefault("PATA_CACHE_DISK_PATH", str(Path(tempfile.mkdtemp()) / "cache.json"))
os.environ.setdefault("PATA_PINCODE_CSV_PATH", str(BACKEND_DIR / "data" / "pincodes.csv"))

sys.path.insert(0, str(BACKEND_DIR))

import pytest
import pytest_asyncio


@pytest.fixture(scope="session")
def dataset():
    from app.services.pincode_data import PincodeDataset

    ds = PincodeDataset()
    ds.load(os.environ["PATA_PINCODE_CSV_PATH"])
    return ds


@pytest_asyncio.fixture
async def api_client():
    from asgi_lifespan import LifespanManager
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    app = create_app()
    async with LifespanManager(app) as manager:
        transport = ASGITransport(app=manager.app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, app


DEMO_ADDRESSES = [
    ("normal", "Flat 302, Sri Sai Residency, Kukatpally, Hyderabad 500072", {}),
    (
        "landmark_relative",
        "Opposite Ganesh Temple, near Ramesh Colony, Madhurawada, Visakhapatnam 530048",
        {"pincode": "530048", "landmark": "Ganesh Temple"},
    ),
    (
        "wrong_pincode",
        "Near City Center Mall, Madhurawada, Visakhapatnam 500034",
        {"expect_pincode_warning": True},
    ),
    ("missing_pincode", "Near Vaishali Statue, Vaishali Nagar, Jaipur", {}),
    ("hinglish", "Mandir ke samne wali gali, Sector 22, Chandigarh 160022", {"relation": "opposite"}),
    ("transliterated", "Ganesh mandir ke paas, Gomti Nagar, Lucknow", {"relation": "near"}),
    ("regional_script", "गणेश मंदिर के पास, गोमती नगर, लखनऊ 226010", {"script": "devanagari"}),
    ("same_name_landmarks", "Near Sai Baba Temple, Madhapur, Hyderabad 500081", {}),
    ("incomplete_locality", "Shop 4, near bus stand, Bengaluru 560001", {}),
    ("ambiguous", "Near Hanuman Mandir, Station Road", {"expect_low_confidence": True}),
]
