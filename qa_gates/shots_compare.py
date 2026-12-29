"""Compare two screenshots by pixels, frame each changed region, crop before and after, join pictures into sheets."""

from PIL import Image, ImageChops, ImageDraw, ImageFont

TILE = 16  # pixels per grid cell when grouping changed pixels into regions
GAP = 3  # changed cells this many cells apart belong to one region
PAD = 48  # space kept around a frame in a crop
MIN_CROP = (640, 240)
MAX_CROP_HEIGHT = 1000
FRAME, FRAME_WIDTH = (214, 40, 40), 3
SHEET_WIDTH, SHEET_HEIGHT = 1600, 6000


def changed_mask(before, after):
    """Return an L image, 255 where any colour channel of the two same-sized RGB images differs."""
    red, green, blue = ImageChops.difference(before, after).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda value: 255 if value else 0)  # pragma: no mutate


def cells(mask):
    """Return the set of (column, row) grid cells holding a changed pixel."""
    small = mask.reduce(4).point(lambda value: 255 if value else 0).reduce(4).point(lambda value: 255 if value else 0)  # pragma: no mutate
    width = small.width
    return {(index % width, index // width) for index, value in enumerate(small.tobytes()) if value}


def groups(found):
    """Split grid cells into groups whose members lie within GAP cells of each other."""
    left, out = set(found), []
    while left:
        stack, group = [left.pop()], []
        while stack:
            column, row = stack.pop()
            group.append((column, row))
            near = {(c, r) for c in range(column - GAP, column + GAP + 1) for r in range(row - GAP, row + GAP + 1)} & left
            left -= near
            stack.extend(near)
        out.append(group)
    return out


def frames(before, after):
    """Return the boxes (left, top, right, bottom) that changed, one per region; a page that changed size gets one box from its first differing row."""
    if before.size != after.size:
        return [grown(before, after)]
    mask = changed_mask(before, after)
    if mask.getbbox() is None:
        return []
    boxes = []
    for group in groups(cells(mask)):
        columns, rows = [cell[0] for cell in group], [cell[1] for cell in group]
        area = (min(columns) * TILE, min(rows) * TILE, min((max(columns) + 1) * TILE, mask.width), min((max(rows) + 1) * TILE, mask.height))
        left, top, right, bottom = mask.crop(area).getbbox()
        boxes.append((area[0] + left, area[1] + top, area[0] + right, area[1] + bottom))
    return sorted(boxes, key=lambda box: (box[1], box[0]))


def grown(before, after):
    """Return the box of a page that changed size: full width, from the first row that differs to the bottom."""
    width, height = min(before.width, after.width), min(before.height, after.height)
    box = changed_mask(before.crop((0, 0, width, height)), after.crop((0, 0, width, height))).getbbox()
    top = box[1] if box else height if before.height != after.height else 0
    return (0, top, max(before.width, after.width), max(before.height, after.height))


def crop_box(box, size):
    """Return box grown by PAD, at least MIN_CROP and at most MAX_CROP_HEIGHT tall, kept inside an image of size."""
    width, height = size
    left, top = max(box[0] - PAD, 0), max(box[1] - PAD, 0)
    right, bottom = min(box[2] + PAD, width), min(box[3] + PAD, height, top + MAX_CROP_HEIGHT)
    if right - left < MIN_CROP[0]:
        left = max(min(left - (MIN_CROP[0] - (right - left)) // 2, width - MIN_CROP[0]), 0)
        right = min(left + MIN_CROP[0], width)
    if bottom - top < MIN_CROP[1]:
        bottom = min(top + MIN_CROP[1], height)
    return (left, top, right, bottom)


def framed(image, boxes):
    """Return a copy of image with a frame drawn around each box."""
    copy = image.convert("RGB")
    draw = ImageDraw.Draw(copy)
    for box in boxes:
        draw.rectangle((box[0], box[1], max(box[2] - 1, box[0]), max(box[3] - 1, box[1])), outline=FRAME, width=FRAME_WIDTH)
    return copy


def crops(before, after, boxes):
    """Return [(before crop, after crop)] per box, framed; both crops cover the same area of the page."""
    pairs = []
    for box in boxes:
        area = crop_box(box, (max(before.width, after.width), max(before.height, after.height)))
        pairs.append(tuple(framed(image, [box]).crop(area) for image in (before, after)))
    return pairs


def label(text, width, size=22):
    """Return a white band of width holding text in dark grey."""
    band = Image.new("RGB", (width, size + 16), "white")
    ImageDraw.Draw(band).text((8, 8), text, fill=(40, 40, 40), font=ImageFont.load_default(size))
    return band


def side_by_side(left, right, gap=12):
    """Return left and right next to each other on white, each under its Before or After label."""
    width = left.width + gap + right.width
    heads = label("Before", left.width), label("After", right.width)
    out = Image.new("RGB", (width, heads[0].height + max(left.height, right.height)), "white")
    out.paste(heads[0], (0, 0))
    out.paste(heads[1], (left.width + gap, 0))
    out.paste(left, (0, heads[0].height))
    out.paste(right, (left.width + gap, heads[0].height))
    return out


def stack(images, gap=16):
    """Return images one under the other on white, left aligned."""
    out = Image.new("RGB", (max(image.width for image in images), sum(image.height for image in images) + gap * (len(images) - 1)), "white")
    top = 0
    for image in images:
        out.paste(image, (0, top))
        top += image.height + gap
    return out


def fit(image, width):
    """Return image scaled down to at most width, keeping its proportions."""
    if image.width <= width:
        return image
    return image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)


def sheets(rows):
    """Return the sheets for [(title, picture)]: rows fitted to SHEET_WIDTH, a new sheet once one passes SHEET_HEIGHT."""
    out, current, height = [], [], 0
    for title, picture in rows:
        row = stack([label(title, SHEET_WIDTH, 28), fit(picture, SHEET_WIDTH)], gap=0)
        if current and height + row.height > SHEET_HEIGHT:
            out.append(stack(current, gap=24))
            current, height = [], 0
        current.append(row)
        height += row.height + 24
    return out + ([stack(current, gap=24)] if current else [])

