"""The practice set of POR-6: 10 made-up papers with 30 boxes, and papers for the practice partner.

A practice paper is a picture with the address in it as a person sees it. What two reading tools would read stands beside it, inside the file, only for the practice
partner. So a run with the partner says nothing about real reading: it checks the portal's own part. The real mark comes from the CRM's reader."""
import io
import json

from PIL import Image, ImageDraw
from PIL.PngImagePlugin import PngInfo

KEY = "fernhaven practice reading"
_LINES = [("9 Harbour Row", "Stonewick", "SV2 6QT"), ("Flat 2, 14 Mill Lane", "Fernbridge", "FB3 2QD"), ("31 Orchard View", "Thornby Vale", "TV5 1NH"), ("8a Weavers Lane", "Stonewick", "SV2 6HB"),
          ("120 Larkfield Row", "Fernbridge", "FB3 2QA"), ("3 St Anne's Court", "Marlow Sands", "MZ1 4RT"), ("Unit 5, 77 Quay Street", "Marlow Sands", "MZ1 4SA"), ("46 Tanner Street", "Stonewick", "SV2 6HE"),
          ("2 The Old Bakery, 10 High Street", "Thornby Vale", "TV5 1NE"), ("65 Millbrook Close", "Marlow Sands", "MZ1 4RX")]
PAPERS = [{"item": f"PP{number:02}", "right": dict(zip(("street", "town", "postcode"), lines))} for number, lines in enumerate(_LINES, 1)]


def paper(first, second, seen=None, **about):
    """A picture of a bill. "about" is what the CRM knows about the paper and must never tell."""
    return with_readings({"address": (first, second)}, seen or first, **about)


def with_readings(values, seen=None, **about):
    """values: {"full_name": (first reading, second reading)} and so on."""
    picture, more, out = Image.new("RGB", (900, 600), "white"), PngInfo(), io.BytesIO()
    draw = ImageDraw.Draw(picture)
    draw.text((60, 60), "Stonewick Water, made-up company\nYour bill of 14 December 2026", fill="black", font_size=28)
    draw.text((60, 220), str(seen or ", ".join(f"{both[0]}" for both in values.values())).replace(", ", "\n"), fill="black", font_size=28)
    more.add_text(KEY, json.dumps({name: {"first": first, "second": second} for name, (first, second) in values.items()} | about))
    picture.save(out, "PNG", pnginfo=more)
    return out.getvalue()


def whole(right):
    return ", ".join(right[name] for name in ("street", "town", "postcode"))
