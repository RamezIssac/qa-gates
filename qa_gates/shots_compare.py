"""Compare two screenshots by pixels, frame each changed region, crop before and after, join pictures into sheets."""

from PIL import Image, ImageChops, ImageDraw, ImageFont

TILE = 16  # pixels per grid cell when grouping changed pixels into regions
GAP = 3  # changed cells this many cells apart belong to one region
PAD = 48  # space kept around a frame in a crop
MIN_CROP = (640, 240)
MAX_CROP_HEIGHT = 1000
FRAME, FRAME_WIDTH = (214, 40, 40), 3
GRAY = (246, 248, 250)  # fills the part of a crop past the end of the shorter picture, the page's light gray
RARE = 3  # a row seen at most this often in the old picture anchors a shift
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


def row_hashes(image, left, right):
    """Return one hash per pixel row of image between columns left and right."""
    strip = image.crop((left, 0, right, image.height)).tobytes()
    width = len(strip) // max(image.height, 1)
    return [hash(strip[row * width:(row + 1) * width]) for row in range(image.height)]


def shift(old, new, top, bottom):
    """Return the move dy (rows down, negative up) that most rows of new[top:bottom] seen once in old show, or 0 under 8 rows or half."""
    seen = {}
    for row, value in enumerate(old):
        seen.setdefault(value, []).append(row)
    votes = {}
    for row in range(top, bottom):
        found = seen.get(new[row], ())
        if len(found) == 1 and found[0] != row:
            votes[row - found[0]] = votes.get(row - found[0], 0) + 1
    dy, count = max(votes.items(), key=lambda item: (item[1], -abs(item[0])), default=(0, 0))
    return dy if count >= max(8, sum(votes.values()) / 2) else 0


def changed_columns(before, after, box):
    """Return (left, right): the columns of box where the two pictures differ, within the rows both pictures hold."""
    size = (max(before.width, after.width), max(before.height, after.height))
    shared = (*box[:3], max(min(box[3], before.height, after.height), box[1] + 1))
    columns = changed_mask(padded(before, size).crop(shared), padded(after, size).crop(shared)).getbbox()
    return (box[0] + columns[0], box[0] + columns[2]) if columns else (box[0], box[2])


def runs(same, top, bottom):
    """Return [(first, last)] row runs from top to bottom that same marks False, joined across gaps under GAP * TILE rows."""
    found, row = [], top
    while row < bottom:
        if same[row]:
            row += 1
            continue
        end = row
        while end < bottom and (not same[end] or not all(same[end:end + GAP * TILE])):
            end += 1
        found.append((row, end))
        row = end
    return found


def moves(before, after, boxes):
    """Return [(before box, after box, dy)]: per changed box, the rows a vertical move of the rest does not explain."""
    return [change for box in boxes for change in box_moves(before, after, box)]


def box_moves(before, after, box):
    """Return the changes of one box: the whole box when nothing moved, else each run of rows the move leaves unexplained."""
    left, right = changed_columns(before, after, box)
    old, new = row_hashes(before, left, right), row_hashes(after, left, right)
    bottom = min(box[3], len(new))
    dy = shift(old, new, box[1], bottom)
    if not dy:
        return [((box[0], min(box[1], before.height), min(box[2], before.width), min(box[3], before.height)), box, 0)]
    same = [0 <= row - dy < len(old) and new[row] == old[row - dy] or row < len(old) and new[row] == old[row] for row in range(bottom)]
    found = []
    for first, last in runs(same, box[1], bottom):
        old_top = first - dy if first - dy >= box[1] and any(same[box[1]:first]) else first
        old_box, new_box = (left, old_top, right, max(old_top, last - dy)), (left, first, right, last)
        if old_box[3] > old_box[1] and old_box[3] <= before.height:
            columns = changed_mask(before.crop(old_box), after.crop(new_box)).getbbox()
            if columns:
                old_box, new_box = ((left + columns[0], *found_box[1:2], left + columns[2], found_box[3]) for found_box in (old_box, new_box))
        found.append((old_box, new_box, dy))
    return found


def crops(before, after, changes):
    """Return [(before crop, after crop)] per change from moves(), framed, over the same area, gray past a picture's end."""
    size = (max(before.width, after.width), max(before.height, after.height))
    pairs = []
    for old_box, new_box, _ in changes:
        area = crop_box((min(old_box[0], new_box[0]), min(old_box[1], new_box[1]), max(old_box[2], new_box[2]), max(old_box[3], new_box[3])), size)
        pairs.append(tuple(padded(framed(image, [box]), size).crop(area) for image, box in ((before, old_box), (after, new_box))))
    return pairs


def padded(image, size):
    """Return image on a GRAY canvas of size, top left aligned."""
    if image.size == size:
        return image
    canvas = Image.new("RGB", size, GRAY)
    canvas.paste(image, (0, 0))
    return canvas


def label(text, width, size=22):
    """Return a white band of width holding text in dark grey."""
    band = Image.new("RGB", (width, size + 16), "white")
    ImageDraw.Draw(band).text((8, 8), text, fill=(40, 40, 40), font=ImageFont.load_default(size))
    return band


def side_by_side(left, right, gap=12, labels=("Before", "After")):
    """Return left and right next to each other on white, each under its label."""
    width = left.width + gap + right.width
    heads = label(labels[0], left.width), label(labels[1], right.width)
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

