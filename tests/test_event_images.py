"""Картинки событий: своя или свободная из набора."""

from rodnik.core.models import Event
from rodnik.core.services.events import assign_images

PRESETS = ["a.webp", "b.webp", "c.webp"]


def event(id_, image=None):
    return Event(id=id_, title=f"Событие {id_}", image=image)


def test_own_image_is_kept_and_not_given_to_others():
    events = [event(1), event(2, image="b.webp"), event(3)]

    assert assign_images(events, PRESETS) == {1: "a.webp", 2: "b.webp", 3: "c.webp"}


def test_assignment_follows_id_not_list_order():
    events = [event(5), event(2)]

    assert assign_images(events, PRESETS) == {2: "a.webp", 5: "b.webp"}


def test_cycles_when_presets_run_out():
    events = [event(i) for i in range(1, 5)]

    result = assign_images(events, PRESETS)

    assert [result[i] for i in (1, 2, 3)] == PRESETS
    assert result[4] in PRESETS


def test_uploaded_image_is_kept():
    assert assign_images([event(1, image="/media/x.jpg")], PRESETS) == {1: "/media/x.jpg"}
