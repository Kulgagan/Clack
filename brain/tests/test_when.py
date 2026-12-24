"""Times as people say them (when.py). Everything is said on Wednesday 6 January 2027 at 10:40."""

from datetime import datetime

import pytest

from clack_brain import when

NOW = datetime(2027, 1, 6, 10, 40)


@pytest.mark.parametrize("said, iso", [
    ("tomorrow at 9", "2027-01-07T09:00"), ("at 5", "2027-01-06T17:00"), ("at 11", "2027-01-06T11:00"), ("at 10", "2027-01-06T22:00"), ("at 12", "2027-01-06T12:00"),
    ("at 5:30 pm", "2027-01-06T17:30"), ("5pm", "2027-01-06T17:00"), ("at 7 am", "2027-01-07T07:00"), ("at half past four", "2027-01-06T16:30"),
    ("at quarter to three", "2027-01-06T14:45"), ("at ten past two", "2027-01-06T14:10"), ("tomorrow at 5", "2027-01-07T17:00"), ("tomorrow at 7", "2027-01-07T07:00"), ("tomorrow morning at 6", "2027-01-07T06:00"),
    ("on Friday", "2027-01-08"), ("Friday afternoon", "2027-01-08T15:00"), ("on Wednesday at 3", "2027-01-13T15:00"), ("next Friday", "2027-01-15"), ("next Monday", "2027-01-11"),
    ("tonight", "2027-01-06T20:00"), ("tonight at 9", "2027-01-06T21:00"), ("this evening", "2027-01-06T18:00"), ("in the morning", "2027-01-07T09:00"), ("at noon", "2027-01-06T12:00"),
    ("tomorrow at noon", "2027-01-07T12:00"), ("at midnight", "2027-01-07T00:00"), ("in 20 minutes", "2027-01-06T11:00"), ("in half an hour", "2027-01-06T11:10"),
    ("in an hour", "2027-01-06T11:40"), ("in an hour and a half", "2027-01-06T12:10"), ("in two hours", "2027-01-06T12:40"), ("in three days", "2027-01-09"),
    ("in 3 days at 8 am", "2027-01-09T08:00"), ("in a week", "2027-01-13"), ("on the 20th", "2027-01-20"), ("on the 3rd at 4", "2027-02-03T16:00"), ("March 15th", "2027-03-15"),
    ("on 2 May at 14:00", "2027-05-02T14:00"), ("the day after tomorrow at 1", "2027-01-08T13:00"), ("at 9 o'clock", "2027-01-06T21:00"), ("twenty five minutes from now", "2027-01-06T11:05"),
    ("this weekend", "2027-01-09"), ("next week", "2027-01-11"), ("at 17:45", "2027-01-06T17:45")])
def test_what_it_means(said, iso):
    w, rest = when.take(said, NOW)
    assert w is not None and (w.iso, rest) == (iso, "")


@pytest.mark.parametrize("said, rest, iso", [
    ("call mom tomorrow at 9", "call mom", "2027-01-07T09:00"), ("tomorrow at 9 call mom", "call mom", "2027-01-07T09:00"), ("tomorrow call mom at 9", "call mom", "2027-01-07T09:00"),
    ("read the Friday report", "read the Friday report", None), ("buy 2 lemons", "buy 2 lemons", None), ("buy milk", "buy milk", None), ("pay the 5th invoice", "pay the 5th invoice", None),
    ("call Dr. May", "call Dr. May", None), ("book a table for 4 on Friday at 6", "book a table for 4", "2027-01-08T18:00"), ("write chapter 3", "write chapter 3", None),
    ("watch 24", "watch 24", None), ("send the 9 to 5 schedule", "send the 9 to 5 schedule", None), ("order 12 eggs on the 9th", "order 12 eggs", "2027-01-09")])
def test_only_a_time_at_the_edge_is_cut_off(said, rest, iso):
    w, left = when.take(said, NOW)
    assert (left, w.iso if w else None) == (rest, iso)


def test_from_to():
    for said, a, b in (("tomorrow from 3 to 4", "15:00", "16:00"), ("on Friday from 11 to 1", "11:00", "13:00"), ("tomorrow between 9 and 10:30", "09:00", "10:30"), ("Saturday from 10 am to 2 pm", "10:00", "14:00")):
        w, rest = when.take(said, NOW)
        assert (w.at.strftime("%H:%M"), w.end.strftime("%H:%M"), rest) == (a, b, ""), said


@pytest.mark.parametrize("said, s", [("12 minutes", 720), ("an hour", 3600), ("an hour and a half", 5400), ("nine and a half minutes", 570), ("90 seconds", 90), ("1 hour and 10 minutes", 4200),
                                     ("half an hour", 1800), ("a quarter of an hour", 900), ("two hours", 7200), ("a couple of minutes", 120), ("twenty five minutes", 1500), ("tea", None)])
def test_lengths(said, s):
    assert when.seconds(said) == s


def test_no_such_day_is_no_time():
    assert when.read("on the 32nd", NOW) is None and when.read("at 27", NOW) is None


def test_said_back():
    assert [when.spoken(x, NOW) for x in ("2027-01-06T17:00", "2027-01-07T09:30", "2027-01-08", "2027-03-15T12:00", "")] == [
        "today at 5 pm", "tomorrow at 9:30 am", "on Friday", "on Monday 15 March at 12 pm", ""]


@pytest.mark.parametrize("words, iso", [("on the third of June", "2027-06-03"), ("June third", "2027-06-03"), ("on the twenty first of May", "2027-05-21"), ("May thirty-first at five pm", "2027-05-31T17:00"), ("on the thirtieth", "2027-05-30"), ("this coming Sunday at 10 am", "2027-05-16T10:00")])
def test_a_date_said_in_words(words, iso):
    """"The twenty first of May" was today at 20:00, and "the third of June" stayed in the title."""
    now = datetime(2027, 5, 11, 13, 5)
    w, rest = when.take(f"renew my passport {words}", now)
    assert w.iso == iso and rest == "renew my passport"
    assert when.digits("the first draft, and a second look") == "the first draft, and a second look"
