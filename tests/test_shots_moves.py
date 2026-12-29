"""Which differences of a moved page get a mark: lines the browser rounded to whole pixels and redrawn edges do not, real changes do."""

from PIL import Image, ImageDraw, ImageFont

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


def card(lines, edge):
    """Return a light page with a white card around lines from row 20, its bottom edge row in colour edge, as a browser draws a border at a fraction of a pixel."""
    image = Image.new("RGB", (300, 400), (241, 245, 249))
    draw = ImageDraw.Draw(image)
    bottom = round(30 + len(lines) * PITCH)
    draw.rectangle((20, 20, 279, bottom - 1), fill=(255, 255, 255))
    draw.line((20, bottom, 279, bottom), fill=edge)
    for index, text in enumerate(lines):
        draw.text((40, round(30 + index * PITCH)), text, fill=(31, 35, 40), font=FONT)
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
    assert place.startswith("2 marks, x ") and moved in ("the rest moved down by 34 px", "the rest moved down by 35 px")
