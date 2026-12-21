"""Entry point for the isolated Linux service."""
from server import application

app = application("/var/lib/campus-bites/sync.sqlite3")
