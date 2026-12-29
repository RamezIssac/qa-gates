"""Which differences of a moved page get a mark: lines the browser rounded to whole pixels and redrawn edges do not, real changes do."""

import json
import random

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFont

from qa_gates import shots, shots_compare, shots_page
from qa_gates.shots_browser import Shot

FONT = ImageFont.load_default(12)
PITCH = 17.14  # the line height of the reporting demo's code block, in pixels
INK, GROUND = (230, 237, 243), (29, 39, 59)


def code(lines, height=900, moved=None, ink=None):
    """Return a dark page with one text line every PITCH px from row 40, each line's top rounded to a whole pixel the way a browser does.

    moved maps a line index to extra pixels it moves by itself, ink maps a line index to its colour.
    """
    image = Image.new("RGB", (500, height), GROUND)
    draw = ImageDraw.Draw(image)
    for index, text in enumerate(lines):
        top = round(40 + index * PITCH) + (moved or {}).get(index, 0)
        draw.text((30, top), text, fill=(ink or {}).get(index, INK), font=FONT)
    return image


LINES = [f'    "field_{number}": "value {number * 7}",' for number in range(30)]


def glyphs(index, text=LINES[0], step=0):
    """Return (top, bottom): the rows the ink of line index covers in code()."""
    _, top, _, bottom = FONT.getbbox(text)
    return round(40 + index * PITCH) + step + top, round(40 + index * PITCH) + step + bottom


def changes(before, after):
    """Return the changes moves() finds in the boxes frames() finds."""
    return shots_compare.moves(before, after, shots_compare.frames(before, after))


def test_lines_the_browser_rounded_to_17_or_18_px_get_no_mark():
    """One line added at 17.14 px: the lines under it move 17 or 18 px, and only the added line is marked."""
    after_lines = [*LINES[:5], '    "empty_group_row": null,', *LINES[5:]]
    before, after = code(LINES), code(after_lines)
    moves = {round(40 + (index + 1) * PITCH) - round(40 + index * PITCH) for index in range(5, 30)}
    assert moves == {17, 18}
    (old_box, new_box, dy), = changes(before, after)
    assert old_box[1] == old_box[3] and glyphs(4)[1] <= old_box[1] <= glyphs(5)[0] and dy in (17, 18)
    assert (new_box[1], new_box[3]) == glyphs(5, after_lines[5])


def test_a_digit_changed_in_a_moved_line_is_marked_tight():
    """Under an added line, a digit that changed in a moved line gets its own mark, a few pixels wide."""
    after_lines = [*LINES[:5], '    "empty_group_row": null,', *LINES[5:20], LINES[20].replace("140", "149"), *LINES[21:]]
    found = changes(code(LINES), code(after_lines))
    assert len(found) == 2
    old_box, new_box, _ = found[1]
    assert new_box[2] - new_box[0] < 12 and round(40 + 21 * PITCH) <= new_box[1] < round(40 + 22 * PITCH)
    assert round(40 + 20 * PITCH) <= old_box[1] < round(40 + 21 * PITCH)


def test_a_line_that_moved_alone_by_one_or_two_pixels_is_marked():
    """A line that moved one or two pixels while the lines around it stand still gets one mark holding the line."""
    for step in (1, 2):
        found = changes(code(LINES), code(LINES, moved={10: step}))
        (old_box, new_box, dy), = found
        assert dy == 0 and old_box == new_box and old_box[1] <= glyphs(10)[0] and old_box[3] >= glyphs(10, step=step)[1]


def test_a_line_that_moved_alone_inside_a_moved_part_is_marked_past_one_pixel():
    """Under an added line a line that moved two pixels more than the rest is marked; one pixel more is the rounding the rule allows."""
    after_lines = [*LINES[:5], '    "empty_group_row": null,', *LINES[5:]]
    assert len(changes(code(LINES), code(after_lines, moved={16: 2}))) == 2
    assert len(changes(code(LINES), code(after_lines, moved={16: 1}))) == 1


def test_lines_that_grew_taller_are_marked():
    """Lines that each move one pixel more than the line above (a taller line height) are a change, not rounding."""
    before = code(LINES)
    after = code(LINES, moved={index: index - 9 for index in range(10, 30)})
    assert changes(before, after)


def test_a_removed_line_is_marked_before_and_points_at_its_place_after():
    """A removed line is marked on the before side; on the after side the mark is empty, at the row where it was."""
    before, after = code(LINES), code([*LINES[:8], *LINES[9:]])
    (old_box, new_box, dy), = changes(before, after)
    assert glyphs(8)[0] <= old_box[1] < old_box[3] <= glyphs(9)[0] and old_box[3] - old_box[1] >= 10
    assert new_box[1] == new_box[3] and glyphs(7)[1] <= new_box[1] < glyphs(8)[1] and dy in (-17, -18)


def test_a_changed_colour_in_a_moved_line_is_marked():
    """A line that turned red under an added line is marked; the lines that only moved are not."""
    after_lines = [*LINES[:5], '    "empty_group_row": null,', *LINES[5:]]
    found = changes(code(LINES), code(after_lines, ink={20: (255, 80, 80)}))
    assert len(found) == 2 and round(40 + 20 * PITCH) <= found[1][1][1] < round(40 + 21 * PITCH)


def card(lines, edge, moved=None):
    """Return a light page with a white card around lines from row 20, its bottom edge row in colour edge, as a browser draws a border at a fraction of a pixel.

    moved maps a line index to extra pixels it moves by itself.
    """
    image = Image.new("RGB", (300, 400), (241, 245, 249))
    draw = ImageDraw.Draw(image)
    bottom = round(30 + len(lines) * PITCH)
    draw.rectangle((20, 20, 279, bottom - 1), fill=(255, 255, 255))
    draw.line((20, bottom, 279, bottom), fill=edge)
    for index, text in enumerate(lines):
        draw.text((40, round(30 + index * PITCH) + (moved or {}).get(index, 0)), text, fill=(31, 35, 40), font=FONT)
    draw.text((40, bottom + 20), "Footer under the card", fill=(31, 35, 40), font=FONT)
    return image


CARD = ["Sales by product", "Each row sums one product", "Totals include tax"]


def test_a_card_edge_redrawn_a_fraction_of_a_pixel_lower_gets_no_mark():
    """A card that grew by an added line: its edge row mixes border and ground in another share and gets no mark, the added line does."""
    before, after = card(CARD, (226, 232, 240)), card(["Empty values", *CARD], (233, 238, 244))
    (_, new_box, dy), = changes(before, after)
    assert new_box[3] < round(30 + PITCH) and dy in (17, 18)


def test_an_edge_that_turned_another_colour_is_marked():
    """The same edge in a colour that is no mix of its old colour and a neighbour's is a change of its own."""
    before, after = card(CARD, (226, 232, 240)), card(["Empty values", *CARD], (200, 40, 40))
    assert len(changes(before, after)) == 2


def test_a_card_that_only_grew_is_marked_where_it_grew():
    """A card taller by 17 px with nothing added inside: the grown rows are a change, the footer under it only moved."""
    before = card(CARD, (226, 232, 240))
    after = Image.new("RGB", (300, 417), (241, 245, 249))
    after.paste(before.crop((0, 0, 300, 70)), (0, 0))
    after.paste(before.crop((0, 70, 300, 400)), (0, 87))
    after.paste(before.crop((20, 69, 280, 70)).resize((260, 17)), (20, 70))
    (old_box, new_box, dy), = changes(before, after)
    assert dy == 17 and old_box[3] - old_box[1] < new_box[3] - new_box[1]


def test_a_repeated_block_does_not_pull_the_match_away():
    """Lines that repeat further down still match their own copy, which a longest-block match would take."""
    block = ['  {', '    "type": "bar",', '    "data_source": ["sum__value"],', '    "stacking": false,', '  },'] * 5
    before, after = code(block, height=700), code(['  "rows": [],', *block], height=700)
    (old_box, _, dy), = changes(before, after)
    assert old_box[3] == old_box[1] and dy in (17, 18)


def test_two_added_lines_far_apart_are_two_changes():
    """A line added at the top and another lower down give two changes, the second with the rest moved twice as far."""
    after_lines = [*LINES[:3], '    "first": 1,', *LINES[3:20], '    "second": 2,', *LINES[20:]]
    found = changes(code(LINES), code(after_lines))
    assert len(found) == 2 and found[1][2] in (34, 35)


def test_a_box_with_nothing_left_keeps_its_place():
    """When the move explains every row of a box, the box itself is the change; a box past the old bottom stops there."""
    before = Image.new("RGB", (100, 100), "white")
    assert shots_compare.moves(before, before, [(10, 20, 30, 60)]) == [((10, 20, 30, 60), (10, 20, 30, 60), 0)]
    assert shots_compare.moves(before, before, [(10, 90, 160, 120)]) == [((10, 90, 100, 100), (10, 90, 160, 120), 0)]
    assert shots_compare.moves(before, Image.new("RGB", (100, 150), "white"), [(0, 100, 100, 150)]) == [((0, 100, 100, 100), (0, 100, 100, 150), 0)]


def test_near_changes_share_one_picture_and_far_ones_do_not():
    """Two changes whose crops overlap give one picture with two marks; changes further apart than a crop give two."""
    before = Image.new("RGB", (900, 1500), "white")
    near = before.copy()
    ImageDraw.Draw(near).rectangle((100, 100, 140, 110), fill=(0, 0, 0))
    ImageDraw.Draw(near).rectangle((100, 180, 140, 190), fill=(0, 0, 0))
    (left, right, group), = shots_compare.crops(before, near, shots_compare.moves(before, near, shots_compare.frames(before, near)))
    assert len(group) == 2 and left.size == right.size
    far = near.copy()
    ImageDraw.Draw(far).rectangle((100, 1300, 140, 1310), fill=(0, 0, 0))
    assert [len(item[2]) for item in shots_compare.crops(before, far, shots_compare.moves(before, far, shots_compare.frames(before, far)))] == [2, 1]


def test_changes_taller_than_a_crop_together_get_their_own_pictures():
    """Two overlapping crops whose changes together pass MAX_CROP_HEIGHT stay two pictures."""
    before = Image.new("RGB", (900, 2000), "white")
    after = before.copy()
    ImageDraw.Draw(after).rectangle((100, 100, 140, 1000), fill=(0, 0, 0))
    ImageDraw.Draw(after).rectangle((100, 1040, 140, 1050), fill=(0, 0, 0))
    changes_found = [((100, 100, 140, 1001), (100, 100, 140, 1001), 0), ((100, 1040, 140, 1051), (100, 1040, 140, 1051), 0)]
    assert len(shots_compare.crops(before, after, changes_found)) == 2


def test_a_picture_with_several_marks_names_them_and_the_last_move(tmp_path):
    """Two lines added three lines apart share one picture; its caption counts two marks and gives the move after the second."""
    after_lines = [*LINES[:5], '    "first": 1,', *LINES[5:8], '    "second": 2,', *LINES[8:]]
    files = {"old": tmp_path / "old.png", "new": tmp_path / "new.png"}
    (tmp_path / "img").mkdir()
    before, after = code(LINES), code(after_lines)
    before.save(files["old"])
    after.save(files["new"])
    result = shots.Result(shots.Screen("/", "/", 500), "changed", Shot(200), Shot(200), files, shots_compare.frames(before, after))
    (_, _, place, moved), = shots_page.save(tmp_path, 1, result)["crops"]
    box = shots_compare.union(change[1] for change in changes(before, after))
    assert place == f"2 marks, x {box[0]} to {box[2]}, y {box[1]} to {box[3]}"
    assert moved in ("the rest moved down by 34 px", "the rest moved down by 35 px")


def test_a_faded_line_on_a_page_where_nothing_moved_is_marked():
    """Redrawn edges are forgiven only where something moved: a rule faded to half its colour in place is a change, as is a reworded line."""
    before, after = code(LINES), code([*LINES[:20], LINES[20].replace("140", "149"), *LINES[21:]])
    ImageDraw.Draw(before).line((30, 300, 400, 300), fill=INK)
    ImageDraw.Draw(after).line((30, 300, 400, 300), fill=tuple((ink + ground) // 2 for ink, ground in zip(INK, GROUND)))
    (old_box, new_box, dy), _ = changes(before, after)
    assert (new_box[1], new_box[3], dy) == (300, 301, 0) and old_box == new_box


def test_a_line_moved_alone_above_a_redrawn_edge_keeps_its_mark():
    """In a grown card, a line that moved 2 px by itself is marked even when the card edge under it is forgiven as redrawn."""
    before, after = card(CARD, (226, 232, 240)), card(["Empty values", *CARD], (233, 238, 244), moved={3: 2})
    assert len(changes(before, after)) == 2


@pytest.mark.parametrize("taller", [5, -5])
def test_a_block_that_changed_height_in_place_does_not_move_the_rest(taller):
    """A block grows or shrinks into the blank rows under it: the rest stays, dy is 0 and both boxes cover the taller block."""
    before, after = (Image.new("RGB", (300, 300), "white") for _ in range(2))
    ImageDraw.Draw(before).rectangle((50, 100, 99, 119), fill="black")
    ImageDraw.Draw(after).rectangle((50, 100, 99, 119 + taller), fill="black")
    (old_box, new_box, dy), = changes(before, after)
    assert dy == 0 and old_box[1::2] == new_box[1::2] and new_box[3] >= 120 + min(taller, 0)


def test_a_blank_gap_that_grew_is_marked_where_it_starts():
    """Lines under a gap that grew by 5 px move 5 px: an arrow where the gap starts before, a line under the 5 added rows after."""
    before, after = (Image.new("RGB", (500, 300), "white") for _ in range(2))
    for image, gap in ((before, 0), (after, 5)):
        ImageDraw.Draw(image).text((30, 40), "Above the gap", fill="black", font=FONT)
        ImageDraw.Draw(image).text((300, 100 + gap), "Below it", fill="black", font=FONT)
    (old_box, new_box, dy), = changes(before, after)
    assert dy == 5 and old_box[1] == old_box[3] == new_box[3] - 5 and old_box[::2] == new_box[::2] and 300 <= old_box[0] < old_box[2] <= 400


def test_content_is_what_differs_from_the_row_above_the_box():
    """content() compares each row of box with the one row just above it."""
    image = Image.new("RGB", (10, 6), "red")
    image.putpixel((4, 1), (0, 0, 0))
    assert shots_compare.content(image, (0, 1, 10, 6)) == (4, 0, 5, 1)
    ImageDraw.Draw(image).rectangle((0, 2, 9, 5), fill="blue")
    image.putpixel((4, 4), (0, 0, 0))
    assert shots_compare.content(image, (0, 3, 10, 6)) == (4, 1, 5, 2)


def test_a_change_that_starts_at_the_box_bottom_belongs_to_the_next_box():
    """box_moves() keeps the changes starting above the box bottom: a reworded line starting on that row is left to its own box."""
    after_lines = [*LINES[:3], "#" * 80, *LINES[4:20], LINES[20].replace("140", "149"), *LINES[21:]]
    before, after = code(LINES), code(after_lines)
    start = shots_compare.box_moves(before, after, (0, 0, 500, 900))[1][0][1]
    assert [len(shots_compare.box_moves(before, after, (0, 0, 500, bottom))) for bottom in (start, start + 1)] == [1, 2]


@pytest.mark.parametrize(("pixel", "own", "side", "found"), [
    ((128, 128, 128), (0, 0, 0), (255, 255, 255), True),  # half of each
    ((200, 200, 200), (0, 0, 0), (100, 100, 100), False),  # past the side colour
    ((100, 50, 0), (100, 0, 0), (100, 100, 0), True),  # a channel the two share keeps its value
    ((103, 50, 0), (100, 0, 0), (100, 100, 0), True),  # give or take LEVELS
    ((104, 50, 0), (100, 0, 0), (100, 100, 0), False),
    ((150, 49, 0), (100, 0, 0), (200, 100, 0), True),  # shares 0.47 to 0.53 and 0.46 to 0.52 overlap
    ((150, 56, 0), (100, 0, 0), (200, 100, 0), True),  # they touch at 0.53
    ((150, 57, 0), (100, 0, 0), (200, 100, 0), False),  # one share for every channel
])
def test_a_mix_takes_one_share_of_the_side_colour_in_every_channel(pixel, own, side, found):
    """mixed() is True when one share of side, the same in every channel within LEVELS, turns own into pixel."""
    assert shots_compare.mixed(pixel, own, side) is found


def grid():
    """Return a 5 by 5 picture of random colours: half of one and a neighbour, or of one and black, mixes no other pair."""
    shuffle = random.Random(89)
    image = Image.new("RGB", (5, 5))
    image.putdata([tuple(shuffle.randrange(256) for _ in range(3)) for _ in range(25)])
    return image


def mixed_with(image, pixel, side):
    """Return a copy of image with pixel set halfway to side: the colour of that pixel, or a colour."""
    copy, colour = image.copy(), side if len(side) == 3 else image.getpixel(side)
    copy.putpixel(pixel, tuple((own + other) // 2 for own, other in zip(image.getpixel(pixel), colour)))
    return copy


@pytest.mark.parametrize(("pixel", "side", "old_box", "found"), [
    ((2, 2), (2, 1), (0, 1, 5, 4), True),  # above
    ((2, 2), (2, 3), (0, 1, 5, 4), True),  # below
    ((2, 2), (1, 2), (0, 1, 5, 4), True),  # left
    ((2, 2), (3, 2), (0, 1, 5, 4), True),  # right
    ((2, 2), (3, 3), (0, 1, 5, 4), False),  # a corner is no neighbour
    ((2, 1), (2, 0), (0, 0, 5, 5), True),  # the first row's neighbour above
    ((2, 3), (2, 4), (0, 0, 5, 5), True),  # the last row's neighbour below
    ((1, 2), (0, 2), (0, 0, 5, 5), True),
    ((3, 2), (4, 2), (0, 0, 5, 5), True),
    ((2, 2), (3, 3), (0, 3, 5, 5), True),  # rows outside old_box are not looked at
    ((2, 3), (3, 4), (0, 1, 5, 3), True),
    ((2, 4), (0, 0, 0), (0, 0, 5, 5), False),  # no neighbour under the last row
    ((4, 2), (0, 3), (0, 0, 5, 5), False),  # none right of the last column
])
def test_a_redrawn_edge_mixes_each_changed_pixel_with_an_old_neighbour(pixel, side, old_box, found):
    """redrawn() is True when every changed pixel in the rows of old_box mixes its old colour with one above, below, left or right of it."""
    before = grid()
    assert shots_compare.redrawn(before, mixed_with(before, pixel, side), old_box, old_box[1]) is found


def moving(moves, shift=2):
    """Return (old_rows, new_rows, pairs) for rows 10 px apart, pair index moved by moves[index] px, new indices shift ahead."""
    old_rows = [10 * index for index in range(len(moves) + 1)]
    new_rows = [*range(-shift, 0), *(row + move for row, move in zip(old_rows, [*moves, moves[-1]]))]
    return old_rows, new_rows, [(index, index + shift) for index in range(len(moves))]


@pytest.mark.parametrize(("moves", "spans"), [
    ([17, 18, 17, 18, 17], []),  # a line height of 17.14 px rounded to whole pixels
    ([17, 18, 19], [(1, 2, 3, 4)]),  # a third value: a taller line height
    ([5, 0, 0], [(0, 1, 2, 3)]),  # a change at the first pair
    ([0, 0, 2, 2, 0, 0], [(1, 4, 3, 6)]),  # moved alone and back: one span
    ([0, 2, 0, 2], [(0, 2, 2, 4), (2, 3, 4, 5)]),
])
def test_regrown_finds_the_moves_that_are_not_rounding(moves, spans):
    """regrown() returns a span where the move steps by more than a pixel or to a third value, one span for a move away and back."""
    assert shots_compare.regrown(*moving(moves)) == spans


def test_spans_under_a_tile_apart_on_both_sides_join():
    """Spans 15 rows apart join; 16 rows apart, TILE, they stay two."""
    old_rows, new_rows = [0, 3, 5, 10, 25, 30, 46, 50], [0, 10, 25, 30, 46, 50]
    assert shots_compare.joined([(2, 3, 0, 1), (4, 5, 2, 3), (6, 7, 4, 5)], old_rows, new_rows) == [(2, 5, 0, 3), (6, 7, 4, 5)]


@pytest.mark.parametrize(("box", "groups"), [
    ((1639, 1000, 1739, 1010), [2]),  # the crop areas overlap by one column
    ((1640, 1000, 1740, 1010), [1, 1]),  # they touch on the right
    ((360, 1000, 460, 1010), [1, 1]),  # on the left
    ((361, 1000, 461, 1010), [2]),
    ((1000, 1239, 1100, 1249), [2]),
    ((1000, 1240, 1100, 1250), [1, 1]),  # below
    ((1000, 760, 1100, 770), [1, 1]),  # above
    ((1000, 1150, 1100, 1904), [2]),  # together PAD and MAX_CROP_HEIGHT tall
    ((1000, 1150, 1100, 1905), [1, 1]),  # one row taller
])
def test_changes_share_a_picture_when_their_crop_areas_overlap(box, groups):
    """A change at (1000, 1000, 1100, 1010) has the crop area (735, 952, 1375, 1192); a second change joins its picture when their areas share a pixel."""
    page = Image.new("RGB", (3000, 3000), "white")
    first = (1000, 1000, 1100, 1010)
    assert [len(group) for *_, group in shots_compare.crops(page, page, [(first, first, 0), (box, box, 0)])] == groups


def test_the_page_and_the_proof_name_the_marks(tmp_path):
    """index.html explains the marks, proof.md says each change is marked and how the rest moved; the full before page marks the before side."""
    after_lines = [*LINES[:5], '    "empty_group_row": null,', *LINES[5:]]
    pictures = {"old": code(LINES), "new": code(after_lines), "again": code(LINES, ink={3: (255, 0, 0)})}
    for name, picture in pictures.items():
        picture.save(tmp_path / f"{name}.png")
    files = {name: tmp_path / f"{name}.png" for name in pictures}
    found = changes(pictures["old"], pictures["new"])
    results = [shots.Result(shots.Screen("home", "/", 500), "changed", Shot(200), Shot(200), files, shots_compare.frames(pictures["old"], pictures["new"])),
               shots.Result(shots.Screen("red", "/red/", 500), "changed", Shot(200), Shot(200), {"old": files["old"], "new": files["again"]},
                            shots_compare.frames(pictures["old"], pictures["again"])),
               shots.Result(shots.Screen("new", "/new/", 500), "new screen", Shot(200), Shot(200), files),
               shots.Result(shots.Screen("flaky", "/flaky/", 500), "not steady", Shot(200), Shot(200), files,
                            shots_compare.frames(pictures["old"], pictures["again"]), unsteady="old")]
    output = tmp_path / "out"
    shots_page.write(output, results, {"base_ref": "base", "base": "a" * 40, "head": "b" * 40, "root": ".", "widths": [500], "seconds": 0})
    page, proof = (output / "index.html").read_text(), (output / "proof.md").read_text()
    assert ("A red line under a change marks it, with a bar down its left side when it is taller than 32 px. "
            "A red arrow on one side shows where the other side added or removed something.</p>") in page
    assert "so a difference there proves nothing. The red mark shows where.</p><section" in page
    assert f"each change marked in red; the rest moved down by {found[0][2]} px." in proof and ": new screen." in proof
    assert "**2. red at 500 px**: before on the left, after on the right, each change marked in red.\n" in proof
    before = Image.open(next(path for path in (output / "img").glob("01-*-before.png") if "-change-" not in path.name)).convert("RGB")
    assert ImageChops.difference(before, shots_compare.marked(pictures["old"], [found[0][0]])).getbbox() is None
    (*_, moved), = shots_page.save(output, 9, results[3])["crops"]
    assert moved == ""


def test_a_page_with_no_changed_screen_says_so(tmp_path):
    """With every screen the same, the page says so under its Changed screens heading."""
    code(LINES).save(tmp_path / "same.png")
    files = {"old": tmp_path / "same.png", "new": tmp_path / "same.png"}
    result = shots.Result(shots.Screen("same", "/", 500), "unchanged", Shot(200), Shot(200), files)
    shots_page.write(tmp_path / "out", [result], {"base_ref": "base", "base": "a" * 40, "head": "b" * 40, "root": ".", "widths": [500], "seconds": 0})
    assert "none.</p><h2>Changed screens</h2><p>None: every screen looks the same before and after.</p>" in (tmp_path / "out" / "index.html").read_text()


def test_a_box_inside_another_is_left_to_the_outer_one():
    """The changes of an outer box and a box inside it are those of the outer box alone."""
    after_lines = [*LINES[:5], '    "empty_group_row": null,', *LINES[5:20], LINES[20].replace("140", "149"), *LINES[21:]]
    before, after = code(LINES), code(after_lines)
    outer, inner = (0, 100, 500, 900), (60, 400, 120, 420)
    assert shots_compare.moves(before, after, [outer, inner]) == shots_compare.moves(before, after, [outer])


def test_a_blank_side_is_the_place_of_the_other_sides_part():
    """Blank rows on one side against a block on the other: the blank side gets an empty box at its top, the block its own box."""
    before, after = Image.new("RGB", (100, 100), "white"), Image.new("RGB", (100, 110), "white")
    ImageDraw.Draw(after).rectangle((40, 20, 59, 29), fill="black")
    old_box, new_box, dy = shots_compare.span_change(before, after, (0, 100), ([10, 15, 100], [10, 20, 30, 110]), (0, 1, 0, 2))
    assert (old_box, new_box, dy) == ((40, 10, 60, 10), (40, 20, 60, 30), 15)


@pytest.mark.parametrize("moved", ["added", "removed"])
def test_a_change_whose_one_side_starts_above_the_box_bottom_belongs_to_the_box(moved):
    """Under an added or removed line, a reworded line starts on different rows on each side: the earlier side places it in the box."""
    lines = [*LINES[:5], '    "empty_group_row": null,', *LINES[5:]] if moved == "added" else [*LINES[:5], *LINES[6:]]
    after_lines = [line.replace("140", "149") for line in lines]
    before, after = code(LINES), code(after_lines)
    reworded = shots_compare.box_moves(before, after, (0, 100, 500, 900))[-1]
    bottom = min(reworded[0][1], reworded[1][1]) + 1
    assert shots_compare.box_moves(before, after, (0, 100, 500, bottom))[-1] == reworded


def test_a_rule_faded_above_a_grown_end_is_marked():
    """Nothing moved above rows added at the page end: a rule faded in place there is a change of its own."""
    before, after = Image.new("RGB", (100, 100), "white"), Image.new("RGB", (100, 130), "white")
    ImageDraw.Draw(before).line((10, 20, 90, 20), fill=(0, 0, 0))
    ImageDraw.Draw(after).line((10, 20, 90, 20), fill=(128, 128, 128))
    ImageDraw.Draw(after).rectangle((0, 100, 99, 129), fill="black")
    assert len(shots_compare.moves(before, after, shots_compare.frames(before, after))) == 2


@pytest.mark.parametrize(("box", "kept"), [
    ((100, 200, 150, 250), False),  # inside, on the outer box's top left corner
    ((250, 550, 300, 600), False),  # inside, on its bottom right corner
    ((50, 300, 150, 400), True),  # out on the left
    ((250, 300, 350, 400), True),  # on the right
    ((150, 150, 200, 250), True),  # above
    ((150, 550, 200, 650), True),  # below
])
def test_only_a_box_wholly_inside_another_is_dropped(box, kept):
    """On a page where nothing changed, moves() returns the boxes it keeps: the outer one, and the other one unless it lies inside."""
    page = Image.new("RGB", (400, 700), "white")
    outer = (100, 200, 300, 600)
    assert [change[1] for change in shots_compare.moves(page, page, [outer, box])] == ([outer, box] if kept else [outer])


FIELD, FORM_TOP, ROW = 130, 150, 45  # a form field's height, the first field's top, a table row's height


def form(fields, width, rows=4):
    """Return a report page: a filter form with one titled list box per field, a button, then a table of rows."""
    image = Image.new("RGB", (width, FORM_TOP + FIELD * len(fields) + 100 + ROW * rows + 40), (243, 246, 249))
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 100, width - 10, FORM_TOP + FIELD * len(fields) + 70), fill="white", outline=(222, 226, 230))
    for index, (title, options) in enumerate(fields):
        top = FORM_TOP + FIELD * index
        draw.text((35, top), title, fill=(33, 37, 41), font=FONT)
        draw.rounded_rectangle((35, top + 25, width - 35, top + 110), 5, outline=(206, 212, 218))
        for line, option in enumerate(options):
            draw.text((50, top + 32 + 18 * line), option, fill=(33, 37, 41), font=FONT)
    table = FORM_TOP + FIELD * len(fields) + 100
    for row in range(rows):
        draw.rectangle((35, table + ROW * row, width - 35, table + ROW * (row + 1)), fill=(240, 240, 240) if row % 2 else "white", outline=(222, 226, 230))
        draw.text((48, table + ROW * row + 14), f"Client {row + 1}   {100000 + 1234 * row:,}.00", fill=(33, 37, 41), font=FONT)
    return image


FIELDS = [(f"Field {number}", [f"Option {number}.{line}" for line in range(2 + number % 3)]) for number in range(5)]
ADDED = ("Added field", ["One", "Two", "Three"])
TABLE = FORM_TOP + FIELD * len(FIELDS) + 100
EDITS = {  # name: (before fields, before rows, after fields, after rows, the rows of the edit on the before side, on the after side)
    "field removed": (FIELDS, 4, FIELDS[:2] + FIELDS[3:], 4, (FORM_TOP + 2 * FIELD, FORM_TOP + 3 * FIELD), None),
    "last field removed": (FIELDS, 4, FIELDS[:-1], 4, (FORM_TOP + 4 * FIELD, FORM_TOP + 5 * FIELD), None),
    "field added": (FIELDS, 4, FIELDS[:2] + [ADDED] + FIELDS[2:], 4, None, (FORM_TOP + 2 * FIELD, FORM_TOP + 3 * FIELD)),
    "field moved": (FIELDS, 4, [FIELDS[0], FIELDS[3], *FIELDS[1:3], FIELDS[4]], 4, (FORM_TOP + FIELD, FORM_TOP + 4 * FIELD), None),
    "page shorter": (FIELDS, 6, FIELDS, 3, (TABLE + 3 * ROW, TABLE + 6 * ROW), None),
    "page longer": (FIELDS, 3, FIELDS, 6, None, (TABLE + 3 * ROW, TABLE + 6 * ROW)),
}


class Pages:
    """A camera that saves the before page on the old version and the after page on the new, on both takes."""

    def __init__(self, before, after):
        self.pictures = {":1": before, ":2": after}

    def shoot(self, url, screen, target, state=None):
        self.pictures[url[-2:]].save(target)
        return Shot(200)


@pytest.mark.parametrize("width", [1440, 390])
@pytest.mark.parametrize("edit", list(EDITS))
def test_a_changed_screen_has_a_mark_at_its_change(edit, width, tmp_path):
    """A page that differs is changed, gets a change of its own (not the fallback) and a red mark on the rows of the edit."""
    old_fields, old_rows, new_fields, new_rows, *places = EDITS[edit]
    before, after = form(old_fields, width, old_rows), form(new_fields, width, new_rows)
    sides = {name: shots.Side(name, tmp_path, {}, tmp_path / "log", port) for name, port in (("old", 1), ("new", 2))}
    result = shots.photograph(Pages(before, after), sides, shots.Screen("form", "/form/", width), tmp_path, {})
    assert result.state == "changed" and [change for box in result.boxes for change in shots_compare.box_moves(before, after, box)]
    shots_page.write(tmp_path / "out", [result], {"base_ref": "base", "base": "a" * 40, "head": "b" * 40, "root": ".", "widths": [width], "seconds": 0})
    (screen,) = json.loads((tmp_path / "out" / "shots.json").read_text())["screens"]
    assert screen["state"] == "changed" and screen["pictures"]["crops"]
    found = shots_compare.moves(before, after, result.boxes)
    for side, (image, place) in enumerate(zip((before, after), places)):
        if place:
            assert any(change[side][1] < place[1] and place[0] <= change[side][3] for change in found)
            assert ImageChops.difference(shots_compare.marked(image, [change[side] for change in found]), image).getbbox()
