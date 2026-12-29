"""Compare two screenshots by pixels, find the changes a move does not explain, mark and crop them, join pictures into sheets."""

from difflib import SequenceMatcher

from PIL import Image, ImageChops, ImageDraw, ImageFont

TILE = 16  # pixels per grid cell when grouping changed pixels into regions
GAP = 3  # changed cells this many cells apart belong to one region
PAD = 48  # space kept around a change in a crop
MIN_CROP = (640, 240)
MAX_CROP_HEIGHT = 1000
MARK, MARK_WIDTH, ARROW = (214, 40, 40), 3, 12  # the red of a mark, the thickness of its line, the length of an arrow
LEVELS = 3  # colour levels a redrawn edge strays from a mix of two old colours, measured on charts and rounded corners
GRAY = (246, 248, 250)  # fills the part of a crop past the end of the shorter picture, the page's light gray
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


def marked(image, boxes):
    """Return a copy of image with a line under each box, down its left side too when taller than 2 * TILE, and an arrow at the row of an empty box."""
    copy = image.convert("RGB")
    draw = ImageDraw.Draw(copy)
    for left, top, right, bottom in boxes:
        if bottom <= top:
            tip, back = (left - MARK_WIDTH, left - MARK_WIDTH - ARROW) if left > ARROW + MARK_WIDTH else (right + MARK_WIDTH, right + MARK_WIDTH + ARROW)
            draw.polygon([(tip, top), (back, top - ARROW // 2), (back, top + ARROW // 2)], fill=MARK)
            continue
        line = bottom + 2 if bottom + 2 + MARK_WIDTH <= copy.height else max(top - 2 - MARK_WIDTH, 0)
        middle = (left + right) // 2
        start, end = (left, right) if right - left >= ARROW else (middle - ARROW // 2, middle + ARROW // 2)
        draw.rectangle((start, line, end - 1, line + MARK_WIDTH - 1), fill=MARK)
        if bottom - top > 2 * TILE:
            side = start - 2 - MARK_WIDTH if start >= 2 + MARK_WIDTH else end + 2
            draw.rectangle((side, min(top, line), side + MARK_WIDTH - 1, max(bottom, line + MARK_WIDTH) - 1), fill=MARK)
    return copy


def row_hashes(image, left, right):
    """Return one hash per pixel row of image between columns left and right."""
    strip = image.crop((left, 0, right, image.height)).tobytes()
    width = len(strip) // max(image.height, 1)
    return [hash(strip[row * width:(row + 1) * width]) for row in range(image.height)]


def distinct_rows(hashes, top, bottom):
    """Return the rows from top to bottom that differ from the row above, then bottom: a run of equal rows, such as blank space, counts once."""
    return [row for row in range(top, bottom) if row == top or hashes[row] != hashes[row - 1]] + [max(bottom, top)]


def changed_columns(before, after, box):
    """Return (left, right): the columns of box where the two pictures differ, within the rows both pictures hold."""
    size = (max(before.width, after.width), max(before.height, after.height))
    shared = (*box[:3], max(min(box[3], before.height, after.height), box[1] + 1))
    columns = changed_mask(padded(before, size).crop(shared), padded(after, size).crop(shared)).getbbox()
    return (box[0] + columns[0], box[0] + columns[2]) if columns else (box[0], box[2])


def moves(before, after, boxes):
    """Return [(before box, after box, dy)]: per changed box, the parts a vertical move of the rest does not explain; the boxes when none is left.

    A box inside another is left to the outer one, whose columns and rows hold it.
    """
    boxes = [box for box in boxes if not any(other != box and other[0] <= box[0] and other[1] <= box[1] and box[2] <= other[2] and box[3] <= other[3] for other in boxes)]
    found = [change for box in boxes for change in box_moves(before, after, box)]
    return found or [((box[0], min(box[1], before.height), min(box[2], before.width), min(box[3], before.height)), box, 0) for box in boxes]


def box_moves(before, after, box):
    """Return the changes that start in box: the rows of both pictures from its top down matched in order, each part left over with the move after it."""
    columns = changed_columns(before, after, box)
    old, new = row_hashes(before, *columns), row_hashes(after, *columns)
    old_rows, new_rows = distinct_rows(old, box[1], before.height), distinct_rows(new, box[1], after.height)
    found = SequenceMatcher(None, [old[row] for row in old_rows[:-1]], [new[row] for row in new_rows[:-1]], autojunk=False).get_opcodes()
    moved, spans, pairs = any(tag == "equal" and new_rows[op[3]] != old_rows[op[1]] for tag, *op in found), [], []
    for tag, first, last, new_first, new_last in found:
        height = old_rows[last] - old_rows[first]
        if tag == "equal":
            pairs += [(index, index + new_first - first) for index in range(first, last)]
        elif moved and tag == "replace" and height == new_rows[new_last] - new_rows[new_first] \
                and redrawn(before, after, (columns[0], old_rows[first], columns[1], old_rows[last]), new_rows[new_first]):
            pairs.append((first, new_first))
        else:
            spans += [*regrown(old_rows, new_rows, pairs), (first, last, new_first, new_last)]
            pairs = []
    return [span_change(before, after, columns, (old_rows, new_rows), span) for span in joined([*spans, *regrown(old_rows, new_rows, pairs)], old_rows, new_rows)
            if min(old_rows[span[0]], new_rows[span[2]]) < box[3]]


def regrown(old_rows, new_rows, pairs):
    """Return the spans between matched rows (old index, new index) whose move changes, apart from the one-pixel steps of a moved part.

    A part that moved alone and back is one span.
    """
    spans, seen, opened = [], set(), None
    for (index, new_index), (previous_index, previous_new) in zip(pairs[1:], pairs):
        move, previous = new_rows[new_index] - old_rows[index], new_rows[previous_new] - old_rows[previous_index]
        seen |= {move, previous}
        if move != previous and not (move and previous and abs(move - previous) == 1 and len(seen) <= 2):
            if opened and move == opened[1]:
                spans[-1], opened = (spans[-1][0], index, spans[-1][2], new_index), None
            else:
                spans.append((previous_index, index, previous_new, new_index))
                opened = (previous_index, previous)
            seen = {move}
    return spans


def mixed(pixel, own, side):
    """Return True when pixel mixes its old colour own with the old colour side next to it, one share for every channel, give or take LEVELS."""
    low, high = 0, 1
    for value, mine, other in zip(pixel, own, side):
        if other == mine and abs(value - mine) > LEVELS:
            return False
        if other != mine:
            shares = sorted(((value - LEVELS - mine) / (other - mine), (value + LEVELS - mine) / (other - mine)))
            low, high = max(low, shares[0]), min(high, shares[1])
    return low <= high


def redrawn(before, after, old_box, new_top):
    """Return True when each changed after pixel from row new_top mixes its old colour in old_box with an old neighbour's: an edge redrawn off by a fraction."""
    left, old_top, right, old_bottom = old_box
    for offset in range(old_bottom - old_top):
        old, above, below = (before.crop((left, row, right, row + 1)).tobytes() for row in
                             (old_top + offset, max(old_top + offset - 1, 0), min(old_top + offset + 1, before.height - 1)))
        new = after.crop((left, new_top + offset, right, new_top + offset + 1)).tobytes()
        for index in range(0, len(new), 3):
            pixel, own = new[index:index + 3], old[index:index + 3]
            sides = (above[index:index + 3], below[index:index + 3], old[max(index - 3, 0):max(index, 3)], old[index + 3:index + 6] or own)
            if pixel != own and not any(mixed(pixel, own, side) for side in sides):
                return False
    return True


def joined(spans, old_rows, new_rows):
    """Return spans with those under TILE rows apart on both pictures joined into one."""
    out = []
    for span in spans:
        if out and max(new_rows[span[2]] - new_rows[out[-1][3]], old_rows[span[0]] - old_rows[out[-1][1]]) < TILE:
            out[-1] = (out[-1][0], span[1], out[-1][2], span[3])
        else:
            out.append(span)
    return out


def span_change(before, after, columns, rows, span):
    """Return (before box, after box, dy) of a span: its rows, the columns where they changed, and the move of the matched rows after it."""
    (old_rows, new_rows), (first, last, new_first, new_last) = rows, span
    old_top, old_bottom, new_top, new_bottom = old_rows[first], old_rows[last], new_rows[new_first], new_rows[new_last]
    rest = last < len(old_rows) - 1 and new_last < len(new_rows) - 1
    dy = new_bottom - old_bottom if rest else 0
    if rest and new_rows[new_last + 1] - old_rows[last + 1] == new_top - old_top:  # the blank rows after it took up the difference
        dy = new_top - old_top
        old_bottom = min(max(old_bottom, old_top + new_bottom - new_top), before.height)
        new_bottom = min(max(new_bottom, new_top + old_bottom - old_top), after.height)
    boxes = (columns[0], old_top, columns[1], old_bottom), (columns[0], new_top, columns[1], new_bottom)
    if old_bottom - old_top == new_bottom - new_top:
        inner = (changed_mask(before.crop(boxes[0]), after.crop(boxes[1])).getbbox(),) * 2
    else:
        inner = tuple(content(image, box) if box[3] > box[1] else None for image, box in zip((before, after), boxes))
    found = union(inner) or (0, 0, columns[1] - columns[0], 0)
    old_box, new_box = ((columns[0] + found[0], box[1] + part[1], columns[0] + found[2], box[1] + part[3]) if part  # a blank side is the place of the other's part
                        else (columns[0] + found[0], box[1], columns[0] + found[2], box[1] if any(inner) else box[3]) for box, part in zip(boxes, inner))
    return old_box, new_box, dy


def content(image, box):
    """Return the bounding box, inside box, of the pixels that differ from the row just above box."""
    above = image.crop((box[0], max(box[1] - 1, 0), box[2], max(box[1], 1))).resize((box[2] - box[0], box[3] - box[1]), Image.NEAREST)
    return changed_mask(image.crop(box), above).getbbox()


def union(boxes):
    """Return the box holding every box given, or None for none."""
    boxes = [box for box in boxes if box]
    return (min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)) if boxes else None


def crops(before, after, changes):
    """Return [(before crop, after crop, changes)]: changes whose crops overlap share one picture, each marked, gray past a picture's end."""
    size = (max(before.width, after.width), max(before.height, after.height))
    groups = []
    for change in changes:
        whole = union(box for item in (*(groups[-1] if groups else ()), change) for box in item[:2])
        last, area = reach(groups[-1] if groups else [change], size), reach([change], size)
        shared = last[0] < area[2] and area[0] < last[2] and last[1] < area[3] and area[1] < last[3]
        if groups and shared and whole[3] - whole[1] + 2 * PAD <= MAX_CROP_HEIGHT:
            groups[-1].append(change)
        else:
            groups.append([change])
    return [(*(padded(marked(image, [change[side] for change in group]), size).crop(reach(group, size)) for side, image in enumerate((before, after))), group)
            for group in groups]


def reach(changes, size):
    """Return the crop area holding the before and after boxes of changes."""
    return crop_box(union(box for change in changes for box in change[:2]), size)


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

