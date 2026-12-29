"""The door file: who may register, the date of birth and the phone. Only the sign-in part of the website uses it."""
from app import files


def finder(folder):
    def find(client):
        return next((line for line in files.read(folder / "door.json") or [] if line["client"] == client), None)
    return find
