"""Eenvoudige opslag van producten en mutaties in JSON-bestanden."""

import json
import os
import tempfile
import threading
from pathlib import Path

DATA_DIR = Path(os.environ.get("VOORRAAD_DATA_DIR", Path(__file__).parent / "data"))

_lock = threading.Lock()


def _pad(naam):
    return DATA_DIR / f"{naam}.json"


def laad(naam):
    """Lees een lijst uit data/<naam>.json; een ontbrekend bestand geeft een lege lijst."""
    try:
        with open(_pad(naam), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def bewaar(naam, gegevens):
    """Schrijf eerst naar een tijdelijk bestand en vervang dan het origineel,
    zodat een crash halverwege het bestand niet beschadigt."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fd, tijdelijk = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(gegevens, f, ensure_ascii=False, indent=2)
        os.replace(tijdelijk, _pad(naam))
    except BaseException:
        os.unlink(tijdelijk)
        raise


def slot():
    """Slot om lezen-wijzigen-schrijven als één stap uit te voeren."""
    return _lock
