# SPDX-License-Identifier: GPL-2.0-or-later
# SPDX-FileCopyrightText: Copyright (C) 2026  p2ked contributors
#
# This file is part of p2ked.
#
# p2ked is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 2 of the License, or (at your option) any later
# version.
#
# p2ked is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.

"""The defects an external audit raised, each pinned by a test.

Every fixture here is invented. The audit is credited in TODO.md; three of
its findings did not survive checking and are not represented here, because
a test for something the code does not do is a test that never fails.
"""

import sqlite3

import pytest

from p2k import catalog as cat
from p2k import config
from p2k import favorites as fav
from p2k.favorites import Favorites
from p2ked.app import P2kedApp
from p2ked.demo import DemoDevice
from vinsynlib.favorites import split_key


@pytest.fixture
def store(tmp_path):
    with fav.Favorites(str(tmp_path / "f.db")) as db:
        yield db


@pytest.fixture
def app():
    return P2kedApp(DemoDevice(), catalog=cat.empty())


class TestUnfavouritingKeepsWhatTheUserTyped:
    """Item 25. The one finding on the list that lost data.

    `f` un-favourites without asking, and the row was deleted -- so a
    rating, tags, a note and the original date went with it, on the store
    this project's own documentation calls genuinely the user's.
    """

    def test_a_toggle_cycle_keeps_rating_tags_and_note(self, store):
        store.add("XLEAD2-1", 5, name="Invented", rating=4, tags="a, b", note="hello")
        before = store.get("XLEAD2-1", 5)

        assert store.toggle("XLEAD2-1", 5) is False  # off
        assert store.get("XLEAD2-1", 5) is None, "it should not be a favourite"
        assert store.toggle("XLEAD2-1", 5) is True  # on again

        after = store.get("XLEAD2-1", 5)
        assert (after.rating, after.tags, after.note) == (4, "a, b", "hello")
        assert after.added == before.added, (
            "the date it was first favourited is the one ordering the user "
            "cannot reconstruct"
        )

    def test_an_unfavourited_slot_is_not_a_favourite(self, store):
        store.add("XLEAD2-1", 5, name="Invented", rating=3)
        store.remove("XLEAD2-1", 5)
        assert len(store) == 0
        assert store.keys() == set()
        assert store.keys_for_bank("XLEAD2-1") == set()
        assert store.all() == []
        assert store.search("Invented") == []
        assert "XLEAD2-1:005" not in store

    def test_what_it_still_holds_is_visible(self, store):
        store.add("XLEAD2-1", 5, name="Invented", rating=3)
        store.remove("XLEAD2-1", 5)
        held = store.dormant()
        assert [(f.bank_id, f.number, f.rating) for f in held] == [("XLEAD2-1", 5, 3)]

    def test_forget_really_deletes(self, store):
        store.add("XLEAD2-1", 5, name="Invented", rating=3)
        store.remove("XLEAD2-1", 5)
        assert store.forget("XLEAD2-1", 5) is True
        assert store.dormant() == []

    def test_a_v1_database_upgrades_without_losing_rows(self, tmp_path):
        """The column is added to an existing file, not required of it."""
        path = str(tmp_path / "old.db")
        db = sqlite3.connect(path)
        db.executescript(
            """
            CREATE TABLE favorites (
                bank_id TEXT NOT NULL, number INTEGER NOT NULL,
                name TEXT NOT NULL DEFAULT '', rating INTEGER NOT NULL DEFAULT 0,
                tags TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
                added REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (bank_id, number));
            """
        )
        db.execute(
            "INSERT INTO favorites (bank_id, number, name, rating) "
            "VALUES ('XLEAD2-1', 7, 'Invented', 5)"
        )
        db.execute("PRAGMA user_version = 1")
        db.commit()
        db.close()

        with fav.Favorites(path) as store:
            kept = store.get("XLEAD2-1", 7)
            assert kept is not None, "an existing row must stay a favourite"
            assert kept.rating == 5


class TestTheChannelKeys:
    """Item 24. `[` and `]` were bound to actions that did not exist."""

    async def test_the_keys_move_the_channel(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            app.channel = 4
            await pilot.press("]")
            for _ in range(3):
                await pilot.pause()
            assert app.channel == 5
            await pilot.press("[")
            for _ in range(3):
                await pilot.pause()
            assert app.channel == 4

    async def test_they_clamp_rather_than_wrap(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            app.channel = 15
            await pilot.press("]")
            for _ in range(3):
                await pilot.pause()
            assert app.channel == 15, "channel 16 must not wrap to 1"
            app.channel = 0
            await pilot.press("[")
            for _ in range(3):
                await pilot.pause()
            assert app.channel == 0

    async def test_moving_the_channel_sends_no_midi(self, app):
        """The cursor-silence rule, applied to these keys."""
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("]")
            await pilot.press("[")
            for _ in range(4):
                await pilot.pause()
            assert app.device.selected_log == []


class TestEnterMeansTheRowYouAreLookingAt:
    """Item 35. With neither table focused, Enter played the hidden pane."""

    async def test_the_select_action_does_nothing_without_preset_focus(self, app):
        """Calling the action with the *bank* table focused must not play.

        Pressing Enter is no longer enough to test this: with no App-level
        Enter binding, a keypress cannot reach the guard at all. The action
        can, and the guard is the thing that must hold -- it is the last
        line between "the row I am looking at" and playing whatever the
        unfocused preset pane remembers.
        """
        async with app.run_test() as pilot:
            await pilot.pause()
            app.query_one("#bank-table").focus()
            app.action_select_preset()
            for _ in range(6):
                await pilot.pause()
            assert app.device.selected_log == [], (
                "select played a preset from a pane the user is not in"
            )

    async def test_enter_still_works_when_it_is_focused(self, app):
        async with app.run_test() as pilot:
            await pilot.pause()
            # Settled first: Enter while the launch's auto-read owns the
            # wire is refused, and the selection never happens.
            for _ in range(200):
                if not app._busy:
                    break
                await pilot.pause()
            app.query_one("#preset-table").focus()
            await pilot.press("enter")
            for _ in range(6):
                await pilot.pause()
            assert len(app.device.selected_log) == 1


class TestSearchSaysWhenTheUnitDisagrees:
    """Items 12 and 23. The browser marked it; search dropped the mark."""

    def _catalog(self):
        c = cat.empty()
        c._entries["lead:005"] = cat.Entry(
            bank_id="lead", program_change=5, name="Printed Name"
        )
        c._entries["lead:006"] = cat.Entry(
            bank_id="lead", program_change=6, name="Printed Other"
        )
        c.set_live_name("lead", 5, "Printed Name")  # agrees
        c.set_live_name("lead", 6, "Saved Over")  # disagrees
        return c

    def test_a_hit_carries_whether_the_two_sources_differ(self):
        c = self._catalog()
        assert c.search("printed name") == [("lead", 5, "Printed Name", False)]
        assert c.search("saved over") == [("lead", 6, "Saved Over", True)]


class TestSplitAcceptsEitherForm:
    """Item 30, and its behaviour has since moved.

    p2ked's `_split` raised a named ValueError for a bare bank id, on the
    reasoning that `int("")` says nothing about the mistake. The shared
    implementation, ``vinsynlib.favorites.split_key``, is lenient: it
    partitions and lets int() speak. **Leniency is now the family rule** --
    seven copies disagreed on this once and the family's answer is the simple
    one, because the key always comes from the program's own code and a
    named exception here was a message nobody ever saw in anger.

    The named form is still reachable and still checked, so the two are
    recorded as behaviour rather than as an accident: `int("")` is still a
    ValueError, it is just not this function's own.
    """

    def test_the_forms_it_documents_still_work(self):
        assert split_key(("XLEAD2-1", 63)) == ("XLEAD2-1", 63)
        assert split_key("XLEAD2-1:063") == ("XLEAD2-1", 63)

    def test_a_bare_bank_id_no_number_still_raises(self):
        # Not the named message p2ked used to write, and not on purpose: this
        # is int("") and nothing more. What matters is that it is refused,
        # because a key with no number in it is not a slot.
        with pytest.raises(ValueError):
            split_key("XLEAD2-1")

    def test_membership_inherits_the_refusal(self, store):
        with pytest.raises(ValueError):
            "XLEAD2-1" in store


class _QuietNames(DemoDevice):
    """A unit that sends no names, so the manual adopt is the only source."""

    def read_bank_names(self, *args, **kwargs):
        return {}


class TestNamesReachTheFavouritesWhenTheUnitSuppliesThem:
    """Item 28. refresh_names existed, documented for this, never called."""

    async def test_reading_a_bank_relabels_its_favourites(self, tmp_path):
        store = fav.Favorites(str(tmp_path / "f.db"))
        app = P2kedApp(_QuietNames(), catalog=cat.empty(), favorites=store)
        async with app.run_test() as pilot:
            await pilot.pause()
            store.add("USER-0", 0, name="")
            app._adopt_names("USER-0", {0: "Invented By Unit"})
            await pilot.pause()
            assert store.get("USER-0", 0).name == "Invented By Unit"
        store.close()


class TestARememberedPort:
    """Item 27. The config module could remember it; nothing ever did."""

    def test_the_port_round_trips(self, tmp_path):
        path = str(tmp_path / "config.toml")
        config.save_last_port("U6MIDI Pro:U6MIDI Pro MIDI 1 44:0", path)
        assert config.load_last_port(path) == ("U6MIDI Pro:U6MIDI Pro MIDI 1 44:0")

    def test_a_device_id_of_true_is_not_device_1(self, tmp_path):
        """isinstance(True, int) is True, and device 1 is a real device.

        A wrong device ID is answered with silence by this instrument,
        which is the failure mode that hides behind every other.
        """
        path = str(tmp_path / "config.toml")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("device_id = true\n")
        assert config.load_device_id(path) is None

    def test_an_out_of_range_device_id_is_ignored(self, tmp_path):
        path = str(tmp_path / "config.toml")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("device_id = 999\n")
        assert config.load_device_id(path) is None


class TestAPortNameCannotPoisonTheConfig:
    """A quote in a port name made the file unparsable, and it never healed.

    ALSA client names are arbitrary strings, so this is reachable. `_update`
    refuses to overwrite a file it cannot parse -- the right refusal, and
    also why the cache stayed broken until somebody deleted it by hand.
    Found by an audit of the sibling x5ded, where nothing was escaped at
    all; here nothing was escaped either.
    """

    def test_a_quoted_port_name_round_trips(self, tmp_path):
        path = str(tmp_path / "config.toml")
        nasty = 'Odd "quoted"\tport\\with slash'
        config.save_last_port(nasty, path)
        assert config.load_last_port(path) == nasty

    def test_the_cache_still_heals(self, tmp_path):
        path = str(tmp_path / "config.toml")
        config.save_last_port('has a " in it', path)
        config.save_last_port("a sane port", path)
        assert config.load_last_port(path) == "a sane port"


class TestSearchWildcardsAreLiteral:
    """% and _ are LIKE wildcards, and were not escaped.

    A search for "%" matched every favourite and one for "_" matched every
    name of any length -- silently, as a result that looks like a real hit.
    """

    def test_a_percent_matches_only_a_percent(self, tmp_path):
        with Favorites(str(tmp_path / "f.db")) as store:
            store.add("XLEAD2-1", 1, name="Invented One")
            store.add("XLEAD2-1", 2, name="Ten % Off")
            assert [f.number for f in store.search("%")] == [2]

    def test_an_underscore_matches_only_an_underscore(self, tmp_path):
        with Favorites(str(tmp_path / "f.db")) as store:
            store.add("XLEAD2-1", 1, name="Invented One")
            store.add("XLEAD2-1", 2, name="under_score")
            assert [f.number for f in store.search("_")] == [2]


class TestSilenceIsAnExceptionInBothDevices:
    """TODO 14 and 22. One return type, on purpose.

    The demo device returned ``Optional[str]`` where the bridge returns
    ``str`` and raises ``TimeoutError``. Not a crash -- nothing outside
    each class calls ``preset_name`` directly -- but the divergence is one
    refactor away from being one, and the demo is meant to be a second
    implementation of the same contract rather than a near-miss.
    """

    def test_the_bridge_raises_rather_than_returning_none(self):
        import inspect

        from p2k.bridge import ProteusBridge

        # A device that never answers: silence, not a name that is None.
        class Dead:
            def __init__(self):
                self._in = self
                self._out = self

            def ignore_types(self, **kwargs):
                pass

            def get_message(self):
                return None

            def send_message(self, message):
                pass

            def close_port(self):
                pass

            def delete(self):
                pass

        bridge = ProteusBridge(Dead(), Dead(), device_id=1, timeout=0.01)
        with pytest.raises(TimeoutError):
            bridge.preset_name(0, 4)

    def test_the_demo_matches_the_bridge(self):
        import inspect

        from p2k.bridge import ProteusBridge
        from p2ked.demo import DemoDevice

        demo = inspect.signature(DemoDevice.preset_name).return_annotation
        bridge = inspect.signature(ProteusBridge.preset_name).return_annotation
        assert demo == bridge == "str", (demo, bridge)

    def test_the_demo_raises_on_silence(self):
        with pytest.raises(TimeoutError):
            DemoDevice().preset_name(0, 99)  # MSB 99 is not fitted

    def test_a_bank_read_still_returns_every_name(self):
        """The demo now skips absent slots the way the bridge does."""
        names = DemoDevice().read_bank_names("USER-0")
        assert len(names) == 128
        assert all(isinstance(name, str) and name for name in names.values())


class TestOneBadCatalogRowDoesNotCostTheOthers:
    """The convention here is "degrade, don't crash"; this path did not."""

    def test_the_good_rows_survive(self, tmp_path):
        import json

        from p2k.catalog import load as _load

        path = str(tmp_path / "cat.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "banks": {
                        "XLEAD2-1": [
                            {"pc": "not a number", "name": "Bad"},
                            {"pc": 1, "name": "Invented"},
                        ]
                    }
                },
                handle,
            )
        assert len(_load(path)) == 1


class TestABoolIsNotANumber:
    """`isinstance(True, int)` is True, and every range check passes for
    it. A hand-edited `channel = true` came back as `True`, and
    `0xC0 | True` is `0xC1` -- MIDI channel 2 when channel 1 was asked
    for. A wrong channel is not an error anywhere: the instrument plays
    nothing, or something else does.

    The device-ID guard was written first and this one was missed, one
    function away in the same file, in all seven projects. That is the
    reason this test walks *every* loader rather than naming two.
    """

    def _loaders(self):
        import inspect

        import importlib

        module = importlib.import_module("p2k.config")
        for name, fn in vars(module).items():
            if not name.startswith("load_") or not callable(fn):
                continue
            hints = getattr(fn, "__annotations__", {})
            if "int" in str(hints.get("return", "")):
                yield name, fn

    def test_there_are_numeric_loaders_to_check(self):
        assert list(self._loaders()), "the search matched nothing"

    def test_no_numeric_loader_accepts_true(self, tmp_path):
        offenders = []
        for name, fn in self._loaders():
            key = name[len("load_") :]
            path = str(tmp_path / f"{key}.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(f"{key} = true\n")
            if fn(path) is not None:
                offenders.append(name)
        assert not offenders, f"{offenders} accept a TOML boolean as a number"

    def test_no_numeric_loader_accepts_an_absurd_value(self, tmp_path):
        offenders = []
        for name, fn in self._loaders():
            key = name[len("load_") :]
            path = str(tmp_path / f"{key}.toml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(f"{key} = 9999\n")
            if fn(path) is not None:
                offenders.append(name)
        assert not offenders, f"{offenders} accept an out-of-range number"
