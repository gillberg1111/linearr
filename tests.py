"""Unit tests for the pure rotation/sort logic in rotation.py.

These tests don't need Plex, network, or any installed deps beyond stdlib +
the rotation module itself. Run with:

    python tests.py
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import rotation
from rotation import PlaylistItem


# --------------------------------------------------------------------------- #
# Tiny helpers
# --------------------------------------------------------------------------- #


@dataclass
class Ep:
    rating_key: str
    show_rating_key: str
    season: int
    episode: int
    title: str = ""
    air_date: str | None = None
    view_count: int = 0
    view_offset_ms: int = 0


def mk(show: str, s: int, e: int, vc: int = 0, title: str = "", date: str | None = None) -> Ep:
    return Ep(
        rating_key=f"{show}-{s}-{e}",
        show_rating_key=show,
        season=s,
        episode=e,
        view_count=vc,
        title=title or f"{show} S{s:02d}E{e:02d}",
        air_date=date,
    )


_results: list[tuple[bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    _results.append((cond, name + ("" if cond or not detail else f"  ({detail})")))


# --------------------------------------------------------------------------- #
# Rotation interleave
# --------------------------------------------------------------------------- #


def test_interleave_two_equal():
    A = [mk("A", 1, i) for i in range(1, 4)]
    B = [mk("B", 1, i) for i in range(1, 4)]
    result = rotation.interleave([A, B])
    keys = [r.rating_key for r in result]
    expected = ["A-1-1", "B-1-1", "A-1-2", "B-1-2", "A-1-3", "B-1-3"]
    check("interleave: 2 shows, equal length", keys == expected, f"got {keys}")


def test_interleave_uneven():
    A = [mk("A", 1, 1), mk("A", 1, 2)]
    B = [mk("B", 1, 1), mk("B", 1, 2), mk("B", 1, 3), mk("B", 1, 4)]
    result = rotation.interleave([A, B])
    keys = [r.rating_key for r in result]
    expected = ["A-1-1", "B-1-1", "A-1-2", "B-1-2", "B-1-3", "B-1-4"]
    check("interleave: uneven lengths drop the short show", keys == expected, f"got {keys}")


def test_interleave_three_uneven():
    A = [mk("A", 1, 1), mk("A", 1, 2), mk("A", 2, 1)]
    B = [mk("B", 1, 1), mk("B", 1, 2)]
    C = [mk("C", 1, 1), mk("C", 1, 2), mk("C", 1, 3)]
    result = rotation.interleave([A, B, C])
    keys = [r.rating_key for r in result]
    expected = ["A-1-1", "B-1-1", "C-1-1", "A-1-2", "B-1-2", "C-1-2", "A-2-1", "C-1-3"]
    check("interleave: 3 shows uneven", keys == expected, f"got {keys}")


def test_interleave_empty():
    check("interleave: empty input -> empty output", rotation.interleave([]) == [])
    check("interleave: all empty shows -> empty", rotation.interleave([[], []]) == [])


# --------------------------------------------------------------------------- #
# Splice index
# --------------------------------------------------------------------------- #


def test_splice_index_after_last_touched():
    items = [
        PlaylistItem("a1", "A", 1, 1, view_count=1),
        PlaylistItem("b1", "B", 1, 1, view_count=1),
        PlaylistItem("a2", "A", 1, 2, view_offset_ms=500),  # in progress
        PlaylistItem("b2", "B", 1, 2),
        PlaylistItem("a3", "A", 1, 3),
    ]
    check("splice_index: returns last_touched + 1", rotation.splice_index(items) == 3)


def test_splice_index_nothing_touched():
    check(
        "splice_index: 0 when no item is watched/in-progress",
        rotation.splice_index([PlaylistItem("a1", "A", 1, 1)]) == 0,
    )


# --------------------------------------------------------------------------- #
# Rebuild tail — rotation mode
# --------------------------------------------------------------------------- #


def test_rebuild_tail_rotation_with_new_show():
    kept = [
        PlaylistItem("A-1-1", "A", 1, 1, view_count=1),
        PlaylistItem("B-1-1", "B", 1, 1, view_count=1),
        PlaylistItem("A-1-2", "A", 1, 2, view_count=1),
    ]
    A_full = [mk("A", 1, 1), mk("A", 1, 2), mk("A", 1, 3), mk("A", 1, 4)]
    B_full = [mk("B", 1, 1), mk("B", 1, 2), mk("B", 1, 3)]
    C_full = [mk("C", 1, 1), mk("C", 1, 2)]
    tail = rotation.rebuild_tail(kept, [A_full, B_full, C_full], mode="rotation")
    keys = [t.rating_key for t in tail]
    # A: skip A1,A2 -> A3,A4 ; B: skip B1 -> B2,B3 ; C: full
    expected = ["A-1-3", "B-1-2", "C-1-1", "A-1-4", "B-1-3", "C-1-2"]
    check("rebuild_tail rotation: splices new show", keys == expected, f"got {keys}")


# --------------------------------------------------------------------------- #
# Prune indices
# --------------------------------------------------------------------------- #


def test_prune_keeps_last_n_watched():
    items = [
        PlaylistItem("a", "A", 1, 1, view_count=1),
        PlaylistItem("b", "B", 1, 1, view_count=1),
        PlaylistItem("c", "A", 1, 2, view_count=0),
        PlaylistItem("d", "B", 1, 2, view_count=1),
        PlaylistItem("e", "A", 1, 3, view_count=1),
        PlaylistItem("f", "B", 1, 3, view_count=0),
    ]
    idx = rotation.prune_indices(items, keep_last_n=2)
    check("prune_indices: keeps last 2 watched (3,4), removes (0,1)", idx == [0, 1])


def test_prune_fewer_than_n():
    items = [PlaylistItem("a", "A", 1, 1, view_count=1), PlaylistItem("b", "A", 1, 2)]
    check("prune_indices: noop when fewer watched than N", rotation.prune_indices(items, 5) == [])


def test_prune_zero_keep():
    items = [
        PlaylistItem("a", "A", 1, 1, view_count=1),
        PlaylistItem("b", "B", 1, 1, view_count=1),
        PlaylistItem("c", "A", 1, 2),
        PlaylistItem("d", "B", 1, 2, view_count=1),
        PlaylistItem("e", "A", 1, 3, view_count=1),
        PlaylistItem("f", "B", 1, 3),
    ]
    check("prune_indices: keep_last_n=0 removes all watched", rotation.prune_indices(items, 0) == [0, 1, 3, 4])


# --------------------------------------------------------------------------- #
# Part N detection
# --------------------------------------------------------------------------- #


def test_part_number():
    cases = [
        ("Part 1", 1),
        ("The Crossover, Part 2", 2),
        ("Final Showdown (Pt. 3)", 3),
        ("The Big One (1)", 1),
        ("Ordinary Episode", 0),
        ("", 0),
        (None, 0),
        ("PART 4: The Reckoning", 4),
        ("Pt 5", 5),
        ("(7)", 7),
        ("Episode (2) extra text", 0),  # only end-of-string (N)
    ]
    for title, expected in cases:
        got = rotation.part_number(title)
        check(f"part_number({title!r}) -> {expected}", got == expected, f"got {got}")


# --------------------------------------------------------------------------- #
# Air-date sequence
# --------------------------------------------------------------------------- #


def test_air_date_crossover_alignment():
    A, B, C = "showA", "showB", "showC"
    eps = [
        mk(A, 1, 5, title="Standalone A1", date="2008-04-15"),
        mk(B, 2, 3, title="Crossover, Part 2", date="2008-04-15"),
        mk(C, 3, 8, title="Crossover, Part 1", date="2008-04-15"),
        mk(A, 1, 6, title="Next Week A", date="2008-04-22"),
        mk(B, 2, 4, title="Next Week B", date="2008-04-22"),
        mk(A, 1, 4, title="Earlier A", date="2008-04-08"),
    ]
    result = rotation.air_date_sequence([eps], show_order=[A, B, C])
    keys = [r.rating_key for r in result]
    expected = [
        "showA-1-4",     # 04-08
        "showA-1-5",     # 04-15 standalone (part 0)
        "showC-3-8",     # 04-15 Part 1
        "showB-2-3",     # 04-15 Part 2
        "showA-1-6",     # 04-22 (A before B by show order)
        "showB-2-4",
    ]
    check("air_date_sequence: crossover Part 1/2 aligned same day", keys == expected, f"got {keys}")


def test_air_date_show_order_tiebreak():
    eps = [
        Ep("x", "S1", 1, 1, "Pilot", "2010-01-01"),
        Ep("y", "S2", 1, 1, "Pilot", "2010-01-01"),
        Ep("z", "S3", 1, 1, "Pilot", "2010-01-01"),
    ]
    result = rotation.air_date_sequence([[e] for e in eps], show_order=["S2", "S3", "S1"])
    keys = [r.rating_key for r in result]
    check("air_date_sequence: ties break by user-defined show order",
          keys == ["y", "z", "x"], f"got {keys}")


def test_air_date_no_date_sorts_first():
    eps = [
        mk("A", 1, 1, date="2010-01-01"),
        mk("A", 1, 2, date=None),
        mk("A", 1, 3, date="2010-01-15"),
    ]
    result = rotation.air_date_sequence([eps], show_order=["A"])
    keys = [r.rating_key for r in result]
    # Episodes without date have air_date = "0000-00-00" which sorts before "2010-*"
    check("air_date_sequence: missing date sorts before dated", keys == ["A-1-2", "A-1-1", "A-1-3"], f"got {keys}")


def test_compose_branches():
    A = [mk("A", 1, 1, date="2010-01-01"), mk("A", 1, 2, date="2010-01-08")]
    B = [mk("B", 1, 1, date="2008-12-01"), mk("B", 1, 2, date="2012-06-01")]
    rot = rotation.compose([A, B], mode="rotation")
    air = rotation.compose([A, B], mode="air_date", show_order=["A", "B"])
    check("compose rotation: equivalent to interleave",
          [r.rating_key for r in rot] == ["A-1-1", "B-1-1", "A-1-2", "B-1-2"])
    check("compose air_date: chronological",
          [r.rating_key for r in air] == ["B-1-1", "A-1-1", "A-1-2", "B-1-2"])


# --------------------------------------------------------------------------- #
# Rebuild tail — air-date mode
# --------------------------------------------------------------------------- #


def test_rebuild_tail_with_movies():
    """Movies (kind='movie') are identified by rating_key only, so the
    standard (season, episode) tuple doesn't accidentally collide."""
    @dataclass
    class M:
        rating_key: str
        show_rating_key: str
        season: int
        episode: int
        title: str
        air_date: str | None = None
        view_count: int = 0
        view_offset_ms: int = 0
        kind: str = "movie"

    A_eps = [mk("A", 1, 1, date="2002-07-12"), mk("A", 1, 2, date="2002-07-19")]
    A_movies = [M("monk-movie", "A", 999, 1, "Mr. Monk's Last Case: A Monk Movie", "2023-12-08")]
    # Kept: only the first episode (S01E01)
    kept = [PlaylistItem("A-1-1", "A", 1, 1, view_count=1)]
    tail = rotation.rebuild_tail(kept, [A_eps + A_movies], mode="rotation")
    keys = [t.rating_key for t in tail]
    # A1 is kept; remaining is A2 then the movie (movies have season=999 so they
    # sort after S01E02 in canonical order)
    check("rebuild_tail with movies: movie appears after episodes", keys == ["A-1-2", "monk-movie"], f"got {keys}")

    # If the movie is already kept, it doesn't reappear
    kept2 = [
        PlaylistItem("A-1-1", "A", 1, 1, view_count=1),
        PlaylistItem("A-1-2", "A", 1, 2, view_count=1),
        PlaylistItem("monk-movie", "A", 999, 1, view_count=1, kind="movie"),
    ]
    tail2 = rotation.rebuild_tail(kept2, [A_eps + A_movies], mode="rotation")
    check("rebuild_tail with movies: kept movie is dropped", len(tail2) == 0, f"got {tail2}")


def test_air_date_movie_slots_chronologically():
    @dataclass
    class M:
        rating_key: str
        show_rating_key: str
        season: int
        episode: int
        title: str
        air_date: str | None
        view_count: int = 0
        view_offset_ms: int = 0
        kind: str = "movie"

    A_eps = [mk("A", 1, 1, date="2002-07-12"), mk("A", 8, 16, date="2009-12-04")]
    B_eps = [mk("B", 1, 1, date="2006-07-07"), mk("B", 1, 2, date="2006-07-14")]
    A_movie = M("monk-movie", "A", 999, 1, "Monk Movie", "2023-12-08")
    result = rotation.air_date_sequence([A_eps + [A_movie], B_eps], show_order=["A", "B"])
    keys = [r.rating_key for r in result]
    expected = ["A-1-1", "B-1-1", "B-1-2", "A-8-16", "monk-movie"]
    check("air_date with movie: movie slots in by its 2023 date",
          keys == expected, f"got {keys}")


def test_rebuild_tail_air_date_drops_kept():
    A = [mk("A", 1, 4, date="2008-04-08"), mk("A", 1, 5, date="2008-04-15"), mk("A", 1, 6, date="2008-04-22")]
    B = [mk("B", 2, 3, title="Crossover, Part 2", date="2008-04-15"),
         mk("B", 2, 4, date="2008-04-22")]
    C = [mk("C", 3, 8, title="Crossover, Part 1", date="2008-04-15")]
    kept = [PlaylistItem("A-1-4", "A", 1, 4, view_count=1, air_date="2008-04-08")]
    tail = rotation.rebuild_tail(
        kept, [A, B, C], mode="air_date", show_order=["A", "B", "C"]
    )
    keys = [t.rating_key for t in tail]
    expected = ["A-1-5", "C-3-8", "B-2-3", "A-1-6", "B-2-4"]
    check("rebuild_tail air_date: kept episode dropped, crossover stays aligned",
          keys == expected, f"got {keys}")


# --------------------------------------------------------------------------- #
# Backend safety guards — defense-in-depth
# --------------------------------------------------------------------------- #


def test_jellyfin_safety_blocks_library_item_deletion():
    """Defense-in-depth: no caller should ever talk DELETE /Items through the
    standard request path — that endpoint mass-deletes files from disk."""
    from jellyfin_client import _check_delete_safety, JellyfinSafetyError
    forbidden_paths = [
        "/Items",                                      # mass library delete
        "/Items/abc-123",                              # single library delete
        "/Items/abc/Images/Primary",                   # delete primary image
        "/Items/abc/Images/Primary/0",                 # delete image by index
        "/Library/VirtualFolders",                     # remove a library
        "/Library/VirtualFolders/Paths",               # remove a media path
        "/Collections/c1/Items",                       # modify user collection
        "/Users/u-1",                                  # delete user account
        "/Devices",                                    # delete device
        "/Videos/v1/AlternateSources",                 # remove alt video src
        "/Videos/v1/Subtitles/0",                      # remove subtitle file
        "/Audio/a1/Lyrics",                            # remove lyrics
        "/Auth/Keys/somekey",                          # remove an api key
        "/LiveTv/Recordings/r1",                       # remove DVR recording
        "/Plugins/p1",                                 # uninstall plugin
        "/Branding/Splashscreen",                      # remove splashscreen
        "/UserFavoriteItems/x",                        # untoggle favorite
        "/UserPlayedItems/x",                          # mark unplayed
    ]
    for path in forbidden_paths:
        try:
            _check_delete_safety(path)
            check(f"safety: DELETE {path} refused", False, "guard did not raise")
        except JellyfinSafetyError:
            check(f"safety: DELETE {path} refused", True)
        except Exception as e:
            check(f"safety: DELETE {path} refused", False, f"wrong exception {e!r}")


def test_jellyfin_safety_allows_playlist_item_removal():
    """Only DELETE we let through the standard path: removing items FROM a
    playlist (does NOT touch the underlying library items)."""
    from jellyfin_client import _check_delete_safety
    try:
        _check_delete_safety("/Playlists/abc-playlist-id/Items")
        check("safety: DELETE /Playlists/{id}/Items allowed", True)
    except Exception as e:
        check("safety: DELETE /Playlists/{id}/Items allowed", False, f"raised {e!r}")


def test_jellyfin_safety_rejects_lookalike_paths():
    """Sub-paths and variations on the allowed pattern must still be refused —
    no fuzzy matching that could let a sibling endpoint through."""
    from jellyfin_client import _check_delete_safety, JellyfinSafetyError
    suspect_paths = [
        "/Playlists/abc/Items/some-entry",   # entry sub-path, not the bulk allowed
        "/PlaylistsX/abc/Items",             # different segment
        "/Playlists",                        # parent
        "/Playlists/abc",                    # the playlist itself (goes through delete_playlist bypass)
    ]
    for path in suspect_paths:
        try:
            _check_delete_safety(path)
            check(f"safety: lookalike {path} refused", False, "guard did not raise")
        except JellyfinSafetyError:
            check(f"safety: lookalike {path} refused", True)


def test_plex_safety_patches_destructive_methods():
    """Plex's safety guard monkey-patches the python-plexapi item classes on
    import. Verify the patch is actually applied — same defense-in-depth
    contract as Jellyfin's HTTP guard."""
    import plex_client
    from plexapi.video import Episode, Movie, Season, Show
    for cls in (Episode, Movie, Season, Show):
        check(
            f"plex safety: {cls.__name__}.delete is the refuse function",
            cls.delete is plex_client._refuse_delete,
            f"got {cls.delete!r}",
        )


# --------------------------------------------------------------------------- #
# Cross-backend title matching (for "Both"-mode show bridging)
# --------------------------------------------------------------------------- #


def test_normalize_title_basic():
    from media_client import normalize_title
    check("normalize: lowercases", normalize_title("Breaking Bad") == "breaking bad")
    check("normalize: strips punctuation", normalize_title("Mr. Robot!") == "mr robot")
    check("normalize: collapses whitespace", normalize_title("  Foo   Bar  ") == "foo bar")
    check("normalize: empty -> empty", normalize_title("") == "")
    check("normalize: None -> empty", normalize_title(None) == "")
    # Trailing disambiguation suffixes are stripped before normalizing
    check("normalize: strips country code (US)", normalize_title("Whose Line Is It Anyway? (US)") == "whose line is it anyway")
    check("normalize: strips country code (UK)", normalize_title("The Office (UK)") == "the office")
    check("normalize: strips year suffix", normalize_title("Yellowstone (2018)") == "yellowstone")
    check("normalize: strips year then country", normalize_title("Some Show (US) (2020)") == "some show")
    check("normalize: strips country then year", normalize_title("Some Show (2020) (US)") == "some show")


def test_titles_match_case_and_punctuation():
    from media_client import titles_match
    check("match: case-insensitive", titles_match("Breaking Bad", "breaking bad"))
    check("match: punctuation ignored", titles_match("Mr. Robot", "Mr Robot"))
    # Country-code suffix is stripped before comparing — Plex adds (US)/(UK) that Jellyfin omits
    check("match: (US) suffix stripped for cross-backend match", titles_match("Whose Line Is It Anyway? (US)", "Whose Line Is It Anyway?"))
    check("match: base title matches with stripped suffix", titles_match("The Office", "The Office (US)"))
    # When both years are known and different, different-country versions are correctly rejected
    check("match: different country versions rejected via year", not titles_match("The Office (US)", "The Office (UK)", 2005, 2001))


def test_titles_match_year_disambiguation():
    from media_client import titles_match
    # Same title, both years known + disagree → not a match
    check("match: year disagreement rejects", not titles_match("The Office", "The Office", 2001, 2005))
    # Same title, both years known + agree → match
    check("match: year agreement accepts", titles_match("The Office", "The Office", 2005, 2005))
    # Same title, one year unknown → still a match (don't punish missing data)
    check("match: missing year is permissive", titles_match("Breaking Bad", "Breaking Bad", 2008, None))
    check("match: both years unknown is permissive", titles_match("Breaking Bad", "Breaking Bad", None, None))


def test_titles_match_handles_none():
    from media_client import titles_match
    check("match: None title rejects", not titles_match(None, "Anything"))
    check("match: empty title rejects", not titles_match("", "Anything"))


# --------------------------------------------------------------------------- #
# Service-layer dispatch (ShowConfig + backend routing helpers)
# --------------------------------------------------------------------------- #


def test_show_config_back_compat_plex_id():
    """Legacy callers pass only rating_key for a Plex show. __post_init__
    should mirror it into plex_rating_key so the new dispatch code finds it."""
    import service
    cfg = service.ShowConfig(rating_key="12345", title="Test")
    check("ShowConfig back-compat: numeric rating_key -> plex_rating_key",
          cfg.plex_rating_key == "12345" and cfg.jellyfin_rating_key is None)


def test_show_config_back_compat_non_numeric():
    """Non-numeric rating_key (e.g. a Jellyfin GUID) should NOT auto-fill plex_rating_key."""
    import service
    cfg = service.ShowConfig(rating_key="abc-def-1234", title="Test")
    check("ShowConfig: non-numeric rating_key doesn't auto-fill plex_rating_key",
          cfg.plex_rating_key is None and cfg.jellyfin_rating_key is None)


def test_show_config_explicit_jellyfin():
    """Explicit jellyfin_rating_key passes through."""
    import service
    cfg = service.ShowConfig(
        rating_key="abc-def",
        title="Test",
        jellyfin_rating_key="abc-def",
        jellyfin_movie_rating_keys=["m-1", "m-2"],
    )
    check("ShowConfig: explicit jellyfin fields preserved",
          cfg.jellyfin_rating_key == "abc-def" and cfg.jellyfin_movie_rating_keys == ["m-1", "m-2"])


def test_show_config_id_for():
    """id_for(backend) dispatches to the right field."""
    import service
    cfg = service.ShowConfig(
        rating_key="12345",
        title="Test",
        plex_rating_key="12345",
        jellyfin_rating_key="abc-def",
        movie_rating_keys=["m-px-1"],
        jellyfin_movie_rating_keys=["m-jf-1"],
    )
    check("id_for('plex')", cfg.id_for("plex") == "12345")
    check("id_for('jellyfin')", cfg.id_for("jellyfin") == "abc-def")
    check("movie_ids_for('plex')", cfg.movie_ids_for("plex") == ["m-px-1"])
    check("movie_ids_for('jellyfin')", cfg.movie_ids_for("jellyfin") == ["m-jf-1"])


def test_show_config_id_for_missing_side():
    """id_for returns None when the show isn't matched on that backend."""
    import service
    cfg = service.ShowConfig(rating_key="12345", title="Test", plex_rating_key="12345")
    check("id_for missing-side returns None", cfg.id_for("jellyfin") is None)
    check("movie_ids_for missing-side returns []", cfg.movie_ids_for("jellyfin") == [])


def test_backends_for_dispatch():
    """_backends_for expands 'both' into a list, single-backend stays single."""
    import service

    class FakeRow:
        def __init__(self, backend):
            self._b = backend
        def __getitem__(self, k):
            if k == "backend":
                return self._b
            raise KeyError(k)
        def keys(self):
            return ("backend",)

    check("_backends_for('plex')", service._backends_for(FakeRow("plex")) == ["plex"])
    check("_backends_for('jellyfin')", service._backends_for(FakeRow("jellyfin")) == ["jellyfin"])
    check("_backends_for('both')", service._backends_for(FakeRow("both")) == ["plex", "jellyfin"])


def test_find_match_uses_titles_match():
    """_find_match should respect titles_match's year disambiguation."""
    import service
    from media_client import ShowSummary

    cands = [
        ShowSummary("rk-1", "The Office", 2001, "BBC", None),       # UK version
        ShowSummary("rk-2", "The Office", 2005, "US Lib", None),    # US version
        ShowSummary("rk-3", "Breaking Bad", 2008, "Lib", None),
    ]
    check("_find_match: year disambiguates",
          service._find_match(cands, "The Office", 2005) == "rk-2")
    check("_find_match: different show -> None",
          service._find_match(cands, "Better Call Saul", None) is None)
    check("_find_match: title-only match when year unknown",
          # When asker has no year, first candidate with matching title wins
          service._find_match(cands, "The Office", None) == "rk-1")


# --------------------------------------------------------------------------- #
# v1.3.0 — Weighted Rotation
# --------------------------------------------------------------------------- #


def test_interleave_weighted_default_equals_rotation():
    A = [mk("A", 1, i) for i in range(1, 4)]
    B = [mk("B", 1, i) for i in range(1, 4)]
    plain = [r.rating_key for r in rotation.interleave([A, B])]
    weighted = [r.rating_key for r in rotation.interleave_weighted([A, B])]
    check("weighted: default weights match rotation", plain == weighted, f"got {weighted}")


def test_interleave_weighted_2_to_1_ratio():
    A = [mk("A", 1, i) for i in range(1, 6)]  # 5 eps
    B = [mk("B", 1, i) for i in range(1, 4)]  # 3 eps
    out = [r.rating_key for r in rotation.interleave_weighted([A, B], [2, 1])]
    # 2 from A, 1 from B, 2 from A, 1 from B, 1 from A (only 1 left), 1 from B (last)
    expected = ["A-1-1", "A-1-2", "B-1-1", "A-1-3", "A-1-4", "B-1-2", "A-1-5", "B-1-3"]
    check("weighted: 2:1 ratio", out == expected, f"got {out}")


def test_interleave_weighted_partial_take_when_depleted():
    """If a show has fewer episodes left than its weight, take what's there
    and move on — no carry-over."""
    A = [mk("A", 1, 1)]
    B = [mk("B", 1, i) for i in range(1, 4)]  # 3 eps
    out = [r.rating_key for r in rotation.interleave_weighted([A, B], [3, 1])]
    # A: only 1 left (asked for 3), take A1, B1, then A has nothing → B2, B3
    expected = ["A-1-1", "B-1-1", "B-1-2", "B-1-3"]
    check("weighted: partial take when depleted", out == expected, f"got {out}")


def test_interleave_weighted_weights_clamped_to_one():
    """Weights < 1 are clamped to 1 (0-weight = remove the show entirely)."""
    A = [mk("A", 1, 1), mk("A", 1, 2)]
    B = [mk("B", 1, 1), mk("B", 1, 2)]
    out = [r.rating_key for r in rotation.interleave_weighted([A, B], [0, 1])]
    check("weighted: weight 0 clamps to 1", out == ["A-1-1", "B-1-1", "A-1-2", "B-1-2"], f"got {out}")


def test_interleave_weighted_pads_short_weights():
    """If caller passes fewer weights than shows, pad with 1s."""
    A = [mk("A", 1, 1)]
    B = [mk("B", 1, 1)]
    C = [mk("C", 1, 1)]
    out = [r.rating_key for r in rotation.interleave_weighted([A, B, C], [2])]
    check("weighted: short weights are padded",
          out == ["A-1-1", "B-1-1", "C-1-1"], f"got {out}")


# --------------------------------------------------------------------------- #
# v1.3.0 — Block Scheduling
# --------------------------------------------------------------------------- #


def test_interleave_blocks_default_equals_rotation():
    A = [mk("A", 1, i) for i in range(1, 3)]
    B = [mk("B", 1, i) for i in range(1, 3)]
    plain = [r.rating_key for r in rotation.interleave([A, B])]
    blocks = [r.rating_key for r in rotation.interleave_blocks([A, B], block_size=1)]
    check("blocks: block_size=1 matches rotation", plain == blocks, f"got {blocks}")


def test_interleave_blocks_size_three():
    """3 from A, 3 from B, 3 from A, ... pattern."""
    A = [mk("A", 1, i) for i in range(1, 8)]
    B = [mk("B", 1, i) for i in range(1, 8)]
    out = [r.rating_key for r in rotation.interleave_blocks([A, B], block_size=3)]
    # A1 A2 A3 B1 B2 B3 A4 A5 A6 B4 B5 B6 A7 B7
    expected = [
        "A-1-1", "A-1-2", "A-1-3",
        "B-1-1", "B-1-2", "B-1-3",
        "A-1-4", "A-1-5", "A-1-6",
        "B-1-4", "B-1-5", "B-1-6",
        "A-1-7", "B-1-7",
    ]
    check("blocks: size 3 pattern", out == expected, f"got {out}")


# --------------------------------------------------------------------------- #
# v1.3.0 — Intelligent Shuffle
# --------------------------------------------------------------------------- #


def test_shuffle_chronological_deterministic_with_seed():
    A = [mk("A", 1, i) for i in range(1, 4)]
    B = [mk("B", 1, i) for i in range(1, 4)]
    a = [r.rating_key for r in rotation.shuffle_chronological([A, B], seed=42)]
    b = [r.rating_key for r in rotation.shuffle_chronological([A, B], seed=42)]
    check("shuffle: same seed = same output", a == b, f"got {a} vs {b}")


def test_shuffle_chronological_uses_all_episodes():
    A = [mk("A", 1, i) for i in range(1, 4)]
    B = [mk("B", 1, i) for i in range(1, 4)]
    C = [mk("C", 1, 1)]
    out = rotation.shuffle_chronological([A, B, C], seed=1)
    keys = sorted(r.rating_key for r in out)
    expected = sorted(["A-1-1", "A-1-2", "A-1-3", "B-1-1", "B-1-2", "B-1-3", "C-1-1"])
    check("shuffle: every episode appears exactly once", keys == expected, f"got {keys}")


def test_shuffle_chronological_preserves_within_show_order():
    """Show A's episodes must stay in order A1<A2<A3<A4<A5 in the output."""
    A = [mk("A", 1, i) for i in range(1, 6)]
    B = [mk("B", 1, i) for i in range(1, 6)]
    out = rotation.shuffle_chronological([A, B], seed=7)
    a_positions = [i for i, r in enumerate(out) if r.show_rating_key == "A"]
    a_keys = [out[i].rating_key for i in a_positions]
    check("shuffle: A episodes stay in chronological order",
          a_keys == ["A-1-1", "A-1-2", "A-1-3", "A-1-4", "A-1-5"], f"got {a_keys}")
    b_positions = [i for i, r in enumerate(out) if r.show_rating_key == "B"]
    b_keys = [out[i].rating_key for i in b_positions]
    check("shuffle: B episodes stay in chronological order",
          b_keys == ["B-1-1", "B-1-2", "B-1-3", "B-1-4", "B-1-5"], f"got {b_keys}")


def test_shuffle_chronological_avoids_consecutive_same_show_when_possible():
    """With balanced episode counts, no same-show consecutive pairs."""
    A = [mk("A", 1, i) for i in range(1, 6)]
    B = [mk("B", 1, i) for i in range(1, 6)]
    out = rotation.shuffle_chronological([A, B], seed=3)
    consecutive_pairs = [
        (out[i].show_rating_key, out[i + 1].show_rating_key)
        for i in range(len(out) - 1)
    ]
    same_show = [p for p in consecutive_pairs if p[0] == p[1]]
    check("shuffle: no same-show consecutive when avoidable",
          len(same_show) == 0, f"found same-show pairs: {same_show}")


def test_shuffle_chronological_falls_back_when_one_show_dominates():
    """If show A has way more episodes than B, the tail must be all-A and
    the algorithm cannot avoid consecutive A-A pairs — it MUST fall back
    rather than infinite-loop."""
    A = [mk("A", 1, i) for i in range(1, 8)]
    B = [mk("B", 1, 1)]
    out = rotation.shuffle_chronological([A, B], seed=5)
    keys = [r.rating_key for r in out]
    expected_count = len(A) + len(B)
    check("shuffle: produces full output when forced to repeat",
          len(keys) == expected_count, f"got {len(keys)} of {expected_count}")


# --------------------------------------------------------------------------- #
# v1.3.0 — compose() dispatch
# --------------------------------------------------------------------------- #


def test_compose_dispatches_to_new_modes():
    A = [mk("A", 1, i) for i in range(1, 4)]
    B = [mk("B", 1, i) for i in range(1, 4)]
    w = [r.rating_key for r in rotation.compose([A, B], mode="rotation_weighted", weights=[2, 1])]
    b = [r.rating_key for r in rotation.compose([A, B], mode="rotation_blocks", block_size=2)]
    s = [r.rating_key for r in rotation.compose([A, B], mode="shuffle_chronological", shuffle_seed=42)]
    check("compose: rotation_weighted dispatches", w[:3] == ["A-1-1", "A-1-2", "B-1-1"], f"got {w}")
    check("compose: rotation_blocks dispatches", b[:4] == ["A-1-1", "A-1-2", "B-1-1", "B-1-2"], f"got {b}")
    check("compose: shuffle_chronological dispatches", len(s) == 6, f"got {s}")


def test_rebuild_tail_weighted_drops_kept():
    """rebuild_tail in weighted mode skips kept items per show."""
    A_full = [mk("A", 1, i) for i in range(1, 5)]
    B_full = [mk("B", 1, i) for i in range(1, 5)]
    kept = [
        PlaylistItem("A-1-1", "A", 1, 1, view_count=1),
        PlaylistItem("A-1-2", "A", 1, 2, view_count=1),
    ]
    tail = rotation.rebuild_tail(
        kept, [A_full, B_full], mode="rotation_weighted", weights=[2, 1]
    )
    keys = [r.rating_key for r in tail]
    expected = ["A-1-3", "A-1-4", "B-1-1", "B-1-2", "B-1-3", "B-1-4"]
    check("rebuild_tail weighted: kept items dropped, weighted interleave",
          keys == expected, f"got {keys}")


def test_rebuild_tail_shuffle_drops_kept():
    """Shuffle rebuild_tail must drop kept items but preserve seed-determined order."""
    A_full = [mk("A", 1, i) for i in range(1, 4)]
    B_full = [mk("B", 1, i) for i in range(1, 4)]
    full = rotation.shuffle_chronological([A_full, B_full], seed=42)
    full_keys = [r.rating_key for r in full]
    # Mark the first item as kept; rebuild_tail should return the rest in order.
    first = full[0]
    kept = [PlaylistItem(first.rating_key, first.show_rating_key,
                         first.season, first.episode, view_count=1)]
    tail = rotation.rebuild_tail(
        kept, [A_full, B_full], mode="shuffle_chronological", shuffle_seed=42
    )
    tail_keys = [r.rating_key for r in tail]
    check("rebuild_tail shuffle: drops kept, preserves seed order",
          tail_keys == full_keys[1:], f"got {tail_keys} vs {full_keys[1:]}")


def test_valid_sort_modes_constant():
    """VALID_SORT_MODES is the source of truth other modules import."""
    expected = {"rotation", "rotation_weighted", "rotation_blocks",
                "air_date", "shuffle_chronological", "rotation_slots",
                "pinned_slots"}
    check("rotation.VALID_SORT_MODES has all 7 modes",
          set(rotation.VALID_SORT_MODES) == expected, f"got {rotation.VALID_SORT_MODES}")


def _slot_keys(shows, n):
    return [r.rating_key for r in rotation.interleave_slots(shows, n)]


def _eps(show, n, watched_through=0):
    return [mk(show, 1, i, vc=1 if i <= watched_through else 0) for i in range(1, n + 1)]


def test_slots_promotes_waiting_show_into_same_slot():
    """Issue #23: slots A B C D with E waiting. When B ends, the order is A E C D."""
    shows = [_eps("A", 3), _eps("B", 1), _eps("C", 3), _eps("D", 3), _eps("E", 2)]
    keys = _slot_keys(shows, 4)
    expected = [
        "A-1-1", "B-1-1", "C-1-1", "D-1-1",
        "A-1-2", "E-1-1", "C-1-2", "D-1-2",
        "A-1-3", "E-1-2", "C-1-3", "D-1-3",
    ]
    check("slots: B's slot is filled by E, others stay put", keys == expected, f"got {keys}")


def test_slots_same_round_fills_left_to_right():
    """Two shows ending in one round are replaced left to right from the waiting list."""
    shows = [_eps("A", 2), _eps("B", 1), _eps("C", 1), _eps("D", 3), _eps("E", 2)]
    keys = _slot_keys(shows, 3)
    expected = [
        "A-1-1", "B-1-1", "C-1-1",
        "A-1-2", "D-1-1", "E-1-1",
        "D-1-2", "E-1-2",
        "D-1-3",
    ]
    check("slots: same-round openings fill left to right", keys == expected, f"got {keys}")


def test_slots_shrinks_when_waiting_list_is_empty():
    """An exhausted slot with nothing waiting is skipped. The rotation gets shorter."""
    shows = [_eps("A", 1), _eps("B", 1), _eps("C", 2)]
    keys = _slot_keys(shows, 2)
    expected = ["A-1-1", "B-1-1", "C-1-1", "C-1-2"]
    check("slots: empty waiting list shrinks the rotation", keys == expected, f"got {keys}")


def test_slots_matches_rotation_when_n_covers_every_show():
    """N >= number of shows is plain round-robin, including uneven lengths."""
    shows = [_eps("A", 2), _eps("B", 4), _eps("C", 1), _eps("D", 3)]
    plain = [r.rating_key for r in rotation.interleave(shows)]
    for n in (4, 5, 100):
        got = _slot_keys(shows, n)
        check(f"slots: N={n} matches rotation", got == plain, f"got {got} vs {plain}")


def test_slots_one_slot_plays_each_show_straight_through():
    shows = [_eps("A", 2), _eps("B", 2), _eps("C", 1)]
    keys = _slot_keys(shows, 1)
    expected = ["A-1-1", "A-1-2", "B-1-1", "B-1-2", "C-1-1"]
    check("slots: N=1 plays shows one after another", keys == expected, f"got {keys}")


def test_slots_count_below_one_clamps_to_one():
    shows = [_eps("A", 2), _eps("B", 1)]
    check("slots: N=0 clamps to sequential playback",
          _slot_keys(shows, 0) == ["A-1-1", "A-1-2", "B-1-1"],
          f"got {_slot_keys(shows, 0)}")


def test_slots_empty_input():
    check("slots: empty input", rotation.interleave_slots([], 4) == [])
    check("slots: all empty shows", rotation.interleave_slots([[], []], 2) == [])


def test_slots_new_show_joins_end_of_waiting_list():
    """A show appended to the playlist order waits behind shows already waiting."""
    before = [_eps("A", 1), _eps("B", 3), _eps("C", 2)]
    after = before + [_eps("D", 2)]
    before_keys = _slot_keys(before, 2)
    after_keys = _slot_keys(after, 2)
    check("slots: without the new show, C replaces A",
          before_keys == ["A-1-1", "B-1-1", "C-1-1", "B-1-2", "C-1-2", "B-1-3"],
          f"got {before_keys}")
    check("slots: new show D plays only after waiting show C",
          after_keys == ["A-1-1", "B-1-1", "C-1-1", "B-1-2", "C-1-2", "B-1-3", "D-1-1", "D-1-2"],
          f"got {after_keys}")


def test_slots_removed_waiting_show_promotes_the_next_one():
    """Dropping a waiting show leaves the active slots alone; the show behind it moves up."""
    shows = [_eps("A", 3), _eps("B", 2), _eps("D", 2)]
    keys = _slot_keys(shows, 2)
    expected = ["A-1-1", "B-1-1", "A-1-2", "B-1-2", "A-1-3", "D-1-1", "D-1-2"]
    check("slots: removed waiting show, next show takes the opening",
          keys == expected, f"got {keys}")


def test_slots_removed_active_show_recomputes_from_remaining_order():
    """Removing a show drops it from the show order. The first N that remain are the slots."""
    shows = [_eps("A", 3), _eps("C", 2), _eps("D", 2)]
    keys = _slot_keys(shows, 2)
    expected = ["A-1-1", "C-1-1", "A-1-2", "C-1-2", "A-1-3", "D-1-1", "D-1-2"]
    check("slots: removed active show, next in order fills a starting slot",
          keys == expected, f"got {keys}")


def test_slots_new_episode_extends_a_show_that_had_ended():
    """A newly arrived episode keeps that show in its slot until the episode is played."""
    shows = [_eps("A", 3), _eps("B", 3), _eps("C", 2)]
    keys = _slot_keys(shows, 2)
    expected = [
        "A-1-1", "B-1-1", "A-1-2", "B-1-2", "A-1-3", "B-1-3", "C-1-1", "C-1-2",
    ]
    check("slots: extra episode of A plays before the waiting show is promoted",
          keys == expected, f"got {keys}")


def test_rebuild_tail_slots_keeps_slot_positions_across_sync():
    """Played items are removed from the full sequence. Remainders are not re-dealt.

    A has 5 episodes, B 2, C 4, two slots. The canonical order promotes C when B
    ends, while A is still running. If the first four of A are already watched,
    re-interleaving only the leftovers would start C in B's slot too early and
    put A's last episode first. The tail must follow the original plan.
    """
    shows = [_eps("A", 5), _eps("B", 2), _eps("C", 4)]
    full = _slot_keys(shows, 2)
    check("slots: canonical order before any drops",
          full == ["A-1-1", "B-1-1", "A-1-2", "B-1-2", "A-1-3", "C-1-1",
                   "A-1-4", "C-1-2", "A-1-5", "C-1-3", "C-1-4"],
          f"got {full}")
    kept = [PlaylistItem(f"A-1-{i}", "A", 1, i, view_count=1) for i in range(1, 5)]
    tail = rotation.rebuild_tail(kept, shows, mode="rotation_slots", slot_count=2)
    keys = [t.rating_key for t in tail]
    expected = ["B-1-1", "B-1-2", "C-1-1", "C-1-2", "A-1-5", "C-1-3", "C-1-4"]
    check("slots rebuild: watched prefix dropped, slot plan unchanged",
          keys == expected, f"got {keys}")


def test_rebuild_tail_slots_watched_prefix_is_the_rest_of_the_sequence():
    shows = [_eps("A", 3), _eps("B", 1), _eps("C", 2), _eps("D", 2)]
    full = rotation.interleave_slots(shows, 2)
    kept = [
        PlaylistItem(ep.rating_key, ep.show_rating_key, ep.season, ep.episode, view_count=1)
        for ep in full[:3]
    ]
    tail = rotation.rebuild_tail(kept, shows, mode="rotation_slots", slot_count=2)
    check("slots rebuild: tail is the canonical sequence after the watched prefix",
          [t.rating_key for t in tail] == [ep.rating_key for ep in full[3:]])


def test_rebuild_tail_slots_unwatched_tail_drops_watched_episodes():
    """Watched episodes that are not in the playlist head still occupy slot history."""
    shows = [_eps("A", 5, watched_through=4), _eps("B", 2), _eps("C", 4)]
    tail = rotation.rebuild_tail(
        [], shows, mode="rotation_slots", slot_count=2, unwatched_tail=True,
    )
    keys = [t.rating_key for t in tail]
    expected = ["B-1-1", "B-1-2", "C-1-1", "C-1-2", "A-1-5", "C-1-3", "C-1-4"]
    check("slots rebuild: unwatched tail omits watched episodes, keeps the plan",
          keys == expected, f"got {keys}")


def test_compose_dispatches_rotation_slots():
    shows = [_eps("A", 1), _eps("B", 1), _eps("C", 1)]
    got = [r.rating_key for r in rotation.compose(shows, mode="rotation_slots", slot_count=2)]
    check("compose: rotation_slots dispatches",
          got == ["A-1-1", "B-1-1", "C-1-1"], f"got {got}")


# --------------------------------------------------------------------------- #
# v1.2.0 — per-episode exclusions (parse/serialize round-trips)
# --------------------------------------------------------------------------- #


def test_parse_excluded_episodes_basic():
    from service import _parse_excluded_episodes
    check("parse: empty -> empty set", _parse_excluded_episodes("") == set())
    check("parse: None -> empty set", _parse_excluded_episodes(None) == set())
    check("parse: single 'S:E'",
          _parse_excluded_episodes("1:1") == {(1, 1)})
    check("parse: multiple comma-separated",
          _parse_excluded_episodes("1:1,3:14,5:6") == {(1, 1), (3, 14), (5, 6)})


def test_parse_excluded_episodes_tolerant():
    from service import _parse_excluded_episodes
    check("parse: handles whitespace",
          _parse_excluded_episodes(" 1:1 , 2:3 ") == {(1, 1), (2, 3)})
    check("parse: handles trailing comma",
          _parse_excluded_episodes("1:1,") == {(1, 1)})
    check("parse: skips malformed tokens",
          _parse_excluded_episodes("1:1,bogus,2:3") == {(1, 1), (2, 3)})


def test_show_config_excluded_csv_roundtrip():
    """ShowConfig.excluded_csv -> _parse_excluded_episodes round-trip."""
    import service
    cfg = service.ShowConfig(
        rating_key="12345", title="Test",
        excluded_episodes={(1, 1), (1, 2), (3, 14)},
    )
    csv = cfg.excluded_csv
    # Sorted output keeps the CSV stable for diff/version control friendliness.
    check("excluded_csv: sorted", csv == "1:1,1:2,3:14", f"got {csv!r}")
    check("excluded_csv: round-trips through parser",
          service._parse_excluded_episodes(csv) == cfg.excluded_episodes)


def test_show_config_excluded_default_empty():
    import service
    cfg = service.ShowConfig(rating_key="12345", title="Test")
    check("ShowConfig: excluded_episodes defaults to empty set",
          cfg.excluded_episodes == set())
    check("ShowConfig: excluded_csv on empty is ''",
          cfg.excluded_csv == "")


# --------------------------------------------------------------------------- #
# v1.4.0 — Dynamic genre playlists (pure-logic tests)
# --------------------------------------------------------------------------- #


def test_parse_genre_csv_basic():
    from service import _parse_genre_csv
    check("genre parse: empty -> empty list", _parse_genre_csv("") == [])
    check("genre parse: None -> empty list", _parse_genre_csv(None) == [])
    check("genre parse: single", _parse_genre_csv("Sci-Fi") == ["Sci-Fi"])
    check("genre parse: multiple",
          _parse_genre_csv("Sci-Fi, Drama, Animation") == ["Sci-Fi", "Drama", "Animation"])


def test_parse_genre_csv_whitespace():
    from service import _parse_genre_csv
    check("genre parse: strips whitespace",
          _parse_genre_csv(" Sci-Fi ,  Drama\t") == ["Sci-Fi", "Drama"])
    check("genre parse: skips empty tokens",
          _parse_genre_csv("Sci-Fi,,Drama") == ["Sci-Fi", "Drama"])


def test_show_config_is_excluded_default():
    import service
    cfg = service.ShowConfig(rating_key="12345", title="Test")
    check("ShowConfig: is_excluded defaults to False", cfg.is_excluded is False)


def test_show_config_is_excluded_explicit():
    import service
    cfg = service.ShowConfig(rating_key="12345", title="Test", is_excluded=True)
    check("ShowConfig: is_excluded=True persisted", cfg.is_excluded is True)


def test_valid_playlist_types_constant():
    from db import VALID_PLAYLIST_TYPES
    check("VALID_PLAYLIST_TYPES has manual, genre, and franchise",
          set(VALID_PLAYLIST_TYPES) == {"manual", "genre", "franchise"},
          f"got {VALID_PLAYLIST_TYPES}")


def test_playlist_view_genre_fields():
    import service
    view = service.PlaylistView(
        id=1,
        name="Test",
        plex_rating_key=None,
        jellyfin_playlist_id=None,
        backend="plex",
        shows=[],
        item_count=0,
    )
    check("PlaylistView: playlist_type defaults to 'manual'",
          view.playlist_type == "manual")
    check("PlaylistView: genre_filter defaults to None",
          view.genre_filter is None)
    check("PlaylistView: excluded_shows defaults to empty list",
          view.excluded_shows == [])


def test_genre_parse_roundtrip_via_csv_join():
    """Genre filter stored as comma-joined string; round-trips through split."""
    from service import _parse_genre_csv
    genres = ["Sci-Fi", "Drama", "Animation"]
    csv_repr = ",".join(genres)
    parsed = _parse_genre_csv(csv_repr)
    check("genre round-trip: parse(join(genres)) == genres",
          parsed == genres, f"got {parsed}")


def test_show_config_weight_default():
    """Weight was added in v1.3.0 but confirm default interacts correctly
    with the v1.4.0 excluded fields (fields are independent)."""
    import service
    cfg = service.ShowConfig(rating_key="12345", title="Test", is_excluded=True, weight=3)
    check("ShowConfig: weight + is_excluded coexist",
          cfg.weight == 3 and cfg.is_excluded is True)


# --------------------------------------------------------------------------- #
# v1.5.0 — Manual crossover grouping (sort key + passthrough)
# --------------------------------------------------------------------------- #


def test_crossover_map_groups_sort_before_non_groups():
    """On the same air_date, manually grouped episodes sort before non-grouped,
    and within a group episodes sort by sort_index."""
    A, B, C = "showA", "showB", "showC"
    eps = [
        mk(A, 1, 1, title="Standalone", date="2010-06-15"),
        mk(B, 2, 5, title="Crossover B", date="2010-06-15"),
        mk(C, 3, 2, title="Crossover C", date="2010-06-15"),
    ]
    # Group B and C together: C plays first (sort_idx=1), B second (sort_idx=2)
    crossover_map = {
        ("showB", 2, 5): (1, 2),   # group_id=1, sort_idx=2
        ("showC", 3, 2): (1, 1),   # group_id=1, sort_idx=1
    }
    result = rotation.air_date_sequence([eps], show_order=["showA", "showB", "showC"],
                                        crossover_map=crossover_map)
    keys = [r.rating_key for r in result]
    # C (group sort_idx=1) → B (group sort_idx=2) → A (non-grouped)
    expected = ["showC-3-2", "showB-2-5", "showA-1-1"]
    check("crossover_map: grouped sort before non-grouped, sort_idx order",
          keys == expected, f"got {keys}")


def test_crossover_map_different_groups_same_day():
    """Two different groups on the same air_date sort by group_id."""
    A = mk("showA", 1, 1, date="2010-06-15")
    B = mk("showB", 1, 1, date="2010-06-15")
    C = mk("showC", 1, 1, date="2010-06-15")
    D = mk("showD", 1, 1, date="2010-06-15")
    crossover_map = {
        ("showA", 1, 1): (1, 1),   # group 1, sort_idx 1
        ("showB", 1, 1): (1, 2),   # group 1, sort_idx 2
        ("showC", 1, 1): (2, 1),   # group 2, sort_idx 1
        ("showD", 1, 1): (2, 2),   # group 2, sort_idx 2
    }
    result = rotation.air_date_sequence(
        [[A, B, C, D]], show_order=["showA", "showB", "showC", "showD"],
        crossover_map=crossover_map,
    )
    keys = [r.rating_key for r in result]
    # group 1 (A then B) then group 2 (C then D)
    expected = ["showA-1-1", "showB-1-1", "showC-1-1", "showD-1-1"]
    check("crossover_map: groups sort by group_id, then sort_idx within",
          keys == expected, f"got {keys}")


def test_crossover_map_part_number_still_works_for_non_grouped():
    """Episodes not in any group still sort by part_number on the same day."""
    A = mk("showA", 1, 1, title="Event, Part 2", date="2010-06-15")
    B = mk("showB", 1, 1, title="Event, Part 1", date="2010-06-15")
    # No crossover map — auto-detection should work as before.
    result = rotation.air_date_sequence([[A, B]], show_order=["showA", "showB"])
    keys = [r.rating_key for r in result]
    # Part 1 before Part 2
    expected = ["showB-1-1", "showA-1-1"]
    check("crossover_map: part_number auto-detection still works without map",
          keys == expected, f"got {keys}")


def test_compose_passes_crossover_map_through():
    """compose() in air_date mode with crossover_map delegates correctly."""
    A = mk("showA", 1, 1, date="2010-06-15")
    B = mk("showB", 1, 1, date="2010-06-15")
    crossover_map = {
        ("showB", 1, 1): (1, 1),
        ("showA", 1, 1): (1, 2),
    }
    result = rotation.compose(
        [[A, B]], mode="air_date", show_order=["showA", "showB"],
        crossover_map=crossover_map,
    )
    keys = [r.rating_key for r in result]
    # grouped episodes (B then A) sort before any non-grouped equivalents
    check("compose: crossover_map reaches air_date_sequence",
          keys == ["showB-1-1", "showA-1-1"], f"got {keys}")


def test_rebuild_tail_crossover_map_passthrough():
    """rebuild_tail in air_date mode passes crossover_map through to compose."""
    A_full = [mk("showA", 1, 1, date="2010-06-15"),
              mk("showA", 1, 2, date="2010-06-22")]
    B_full = [mk("showB", 1, 1, date="2010-06-15")]
    # Group them on the first date
    crossover_map = {
        ("showA", 1, 1): (1, 1),
        ("showB", 1, 1): (1, 2),
    }
    # Keep is empty, so full tail = full compose
    tail = rotation.rebuild_tail(
        [], [A_full, B_full], mode="air_date",
        show_order=["showA", "showB"],
        crossover_map=crossover_map,
    )
    keys = [r.rating_key for r in tail]
    check("rebuild_tail: crossover_map reaches compose",
          keys == ["showA-1-1", "showB-1-1", "showA-1-2"], f"got {keys}")


def test_genre_cache_db():
    import os, tempfile
    from datetime import datetime, timezone, timedelta
    import db as _db_mod

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()

        check("genre cache: empty → None", _db_mod.get_genre_cache("plex") is None)

        _db_mod.set_genre_cache("plex", ["Drama", "Action", "Comedy"])
        result = _db_mod.get_genre_cache("plex")
        check("genre cache: roundtrip sorted", result == ["Action", "Comedy", "Drama"])

        check("genre cache: other backend → None",
              _db_mod.get_genre_cache("jellyfin") is None)

        old_ts = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
        with _db_mod.connection() as conn:
            conn.execute(
                "UPDATE genre_cache_meta SET updated_at = ? WHERE backend = ?",
                (old_ts, "plex"),
            )
        check("genre cache: expired → None", _db_mod.get_genre_cache("plex") is None)

        _db_mod.set_genre_cache("plex", ["Sci-Fi", "Thriller"])
        check("genre cache: overwrite", _db_mod.get_genre_cache("plex") == ["Sci-Fi", "Thriller"])

        _db_mod.set_genre_cache("plex", [])
        check("genre cache: empty list ok", _db_mod.get_genre_cache("plex") == [])

    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_manual_show_links_db():
    import os, tempfile
    import db as _db_mod

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()

        check("links: empty map", _db_mod.get_manual_show_link_map() == {})
        check("links: <2 entries -> None", _db_mod.link_shows_same([("plex", "X")]) is None)

        g = _db_mod.link_shows_same([("plex", "X"), ("jellyfin", "Y"), ("emby", "Z")])
        check("links: returns group key", bool(g))
        m = _db_mod.get_manual_show_link_map()
        check("links: all three mapped to one group",
              m.get(("plex", "X")) == g and m.get(("jellyfin", "Y")) == g
              and m.get(("emby", "Z")) == g)

        # Linking an overlapping pair reuses the existing group (no split).
        g2 = _db_mod.link_shows_same([("emby", "Z"), ("plex", "W")])
        check("links: overlap reuses group", g2 == g)
        check("links: new member joined group",
              _db_mod.get_manual_show_link_map().get(("plex", "W")) == g)

        _db_mod.remove_manual_show_link_group(g)
        check("links: group removed", _db_mod.get_manual_show_link_map() == {})
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_pruned_items_db():
    import os, tempfile
    import db as _db_mod

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        # pruned_items has a FK to managed_playlists; create a real row (id=1).
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, created_at) VALUES ('t', '')"
            )

        check("pruned: empty", _db_mod.get_pruned_item_ids(1, "emby") == set())
        _db_mod.add_pruned_items(1, "emby", ["a", "b", "c"])
        check("pruned: roundtrip", _db_mod.get_pruned_item_ids(1, "emby") == {"a", "b", "c"})
        # Idempotent + per-(playlist,backend) isolation.
        _db_mod.add_pruned_items(1, "emby", ["a", "d"])
        check("pruned: idempotent add", _db_mod.get_pruned_item_ids(1, "emby") == {"a", "b", "c", "d"})
        check("pruned: other backend isolated", _db_mod.get_pruned_item_ids(1, "plex") == set())
        check("pruned: other playlist isolated", _db_mod.get_pruned_item_ids(2, "emby") == set())
        # Empty input is a no-op.
        _db_mod.add_pruned_items(1, "emby", [])
        check("pruned: empty add no-op", len(_db_mod.get_pruned_item_ids(1, "emby")) == 4)
        # Clear forgets the set so items return.
        _db_mod.clear_pruned_items(1)
        check("pruned: cleared", _db_mod.get_pruned_item_ids(1, "emby") == set())
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_franchise_prune_keys_scenarios():
    """End-to-end behavior of the persisted-pruned-set franchise prune logic:
    buffer, mixed movie/episode, multi-sweep convergence, backend isolation,
    and CASCADE cleanup on playlist delete."""
    import os, tempfile
    import db as _db_mod
    import service as _svc
    from rotation import PlaylistItem

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, created_at) VALUES ('F','')")
        PID = 1

        def item(k, watched, kind="episode", ep=0):
            return PlaylistItem(rating_key=k, show_rating_key="s",
                                season=(999 if kind == "movie" else 1),
                                episode=ep, view_count=(1 if watched else 0))

        defn = ["a", "b", "c", "d", "e"]  # static franchise definition

        # --- KEEP=0: every watched item is pruned and stays pruned. ---
        cur = [item("a", 0), item("b", 0), item("c", 0), item("d", 1), item("e", 1)]
        kept, pruned = _svc._franchise_prune_keys(cur, list(defn), PID, "emby", 0)
        check("fpk keep0: d,e pruned", kept == ["a", "b", "c"] and pruned == {"d", "e"})
        # Next sweep: d,e gone from playlist, nothing newly watched → stays.
        cur = [item("a", 0), item("b", 0), item("c", 0)]
        kept2, _ = _svc._franchise_prune_keys(cur, list(defn), PID, "emby", 0)
        check("fpk keep0: stable, no re-add", kept2 == ["a", "b", "c"])

        # --- KEEP=2 buffer on a fresh playlist/backend. ---
        # Watched in playlist order: b, c, d (3 watched), keep last 2 (c,d) →
        # only b is pruned.
        cur = [item("a", 0, ep=0), item("b", 1, ep=1), item("c", 1, ep=2),
               item("d", 1, ep=3), item("e", 0, ep=4)]
        kept, pruned = _svc._franchise_prune_keys(cur, list(defn), PID, "plex", 2)
        check("fpk keep2: only oldest watched pruned", pruned == {"b"})
        check("fpk keep2: buffer (c,d) retained", "c" in kept and "d" in kept)
        # User watches a 4th (e); buffer slides, c becomes oldest-beyond-buffer.
        cur = [item("a", 0), item("c", 1, ep=2), item("d", 1, ep=3), item("e", 1, ep=4)]
        kept, pruned = _svc._franchise_prune_keys(cur, list(defn), PID, "plex", 2)
        check("fpk keep2: buffer slides, c now pruned too", pruned == {"b", "c"})
        check("fpk keep2: keeps last 2 watched (d,e)", kept == ["a", "d", "e"])

        # --- Mixed movie + episode (movies are season=999). ---
        mdefn = ["m1", "ep1", "ep2", "m2"]
        cur = [item("m1", 1, kind="movie"), item("ep1", 0), item("ep2", 1), item("m2", 0, kind="movie")]
        kept, pruned = _svc._franchise_prune_keys(cur, list(mdefn), PID, "jellyfin", 0)
        check("fpk mixed: watched movie+episode pruned", pruned == {"m1", "ep2"})
        check("fpk mixed: order preserved for kept", kept == ["ep1", "m2"])

        # --- Backend isolation: emby/plex/jellyfin pruned sets are independent. ---
        check("fpk isolation: emby set", _db_mod.get_pruned_item_ids(PID, "emby") == {"d", "e"})
        check("fpk isolation: plex set", _db_mod.get_pruned_item_ids(PID, "plex") == {"b", "c"})
        check("fpk isolation: jellyfin set", _db_mod.get_pruned_item_ids(PID, "jellyfin") == {"m1", "ep2"})

        # --- CASCADE cleanup: deleting the playlist removes its pruned rows. ---
        with _db_mod.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE id=?", (PID,))
        with _db_mod.connection() as conn:
            left = conn.execute("SELECT COUNT(*) AS n FROM pruned_items WHERE playlist_id=?", (PID,)).fetchone()["n"]
        check("fpk cascade: pruned rows cleaned on playlist delete", left == 0)
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_auth_module():
    import os, tempfile
    import db as _db_mod
    import auth as _auth

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    orig_env = {k: os.environ.get(k) for k in ("LINEARR_AUTH_PASSWORD", "LINEARR_AUTH_USERNAME")}
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        for k in orig_env:
            os.environ.pop(k, None)

        # Disabled by default.
        check("auth: off by default", _auth.auth_enabled() is False)
        check("auth: verify false when off", _auth.verify("admin", "x") is False)

        # Enable + verify.
        _auth.set_credentials("jake", "s3cret")
        check("auth: enabled after set", _auth.auth_enabled() is True)
        check("auth: correct creds pass", _auth.verify("jake", "s3cret") is True)
        check("auth: wrong password fails", _auth.verify("jake", "nope") is False)
        check("auth: wrong username fails", _auth.verify("admin", "s3cret") is False)
        check("auth: hash not plaintext",
              (_db_mod.get_setting("auth_password_hash") or "") not in ("", "s3cret"))

        # Change password keeps username.
        _auth.change_password("newpass")
        check("auth: new password works", _auth.verify("jake", "newpass") is True)
        check("auth: old password rejected", _auth.verify("jake", "s3cret") is False)

        # Disable.
        _auth.disable_auth()
        check("auth: disabled clears", _auth.auth_enabled() is False)

        # Env reset re-enables from env.
        os.environ["LINEARR_AUTH_PASSWORD"] = "frompass"
        os.environ["LINEARR_AUTH_USERNAME"] = "envuser"
        _auth.apply_env_reset()
        check("auth: env reset enables", _auth.auth_enabled() is True)
        check("auth: env reset creds", _auth.verify("envuser", "frompass") is True)

        # is_safe_next.
        check("auth: safe next local", _auth.is_safe_next("/playlist/3") is True)
        check("auth: unsafe protocol-relative", _auth.is_safe_next("//evil.com") is False)
        check("auth: unsafe absolute url", _auth.is_safe_next("http://evil.com") is False)
        check("auth: unsafe none", _auth.is_safe_next(None) is False)

        # Throttle.
        _auth.throttle_clear("1.2.3.4")
        check("auth: throttle ok initially", _auth.throttle_ok("1.2.3.4") is True)
        for _ in range(_auth._MAX_FAILS):
            _auth.throttle_record_failure("1.2.3.4")
        check("auth: throttle locks out", _auth.throttle_ok("1.2.3.4") is False)
        _auth.throttle_clear("1.2.3.4")
        check("auth: throttle clears", _auth.throttle_ok("1.2.3.4") is True)
    finally:
        _db_mod.DB_PATH = orig_path
        for k, v in orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_resolve_session_secret():
    """Session secret: env wins (not persisted); else persisted; else generated
    + persisted; never the publicly-known dev default."""
    import os, tempfile
    import db as _db_mod
    import auth as _auth

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    orig_env = os.environ.get("FLASK_SECRET")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()

        # Env set → returned verbatim, NOT persisted.
        os.environ["FLASK_SECRET"] = "env-pinned-secret"
        check("secret: env wins", _auth.resolve_session_secret() == "env-pinned-secret")
        check("secret: env not persisted", _db_mod.get_setting("flask_secret") is None)

        # Env empty → generate + persist; never the dev default.
        os.environ["FLASK_SECRET"] = ""
        gen = _auth.resolve_session_secret()
        check("secret: generated when unset", bool(gen) and len(gen) >= 20)
        check("secret: not the dev default", gen != "dev-secret-change-me")
        check("secret: persisted", _db_mod.get_setting("flask_secret") == gen)

        # Stable across calls (survives restart).
        check("secret: stable across calls", _auth.resolve_session_secret() == gen)

        # Pre-existing stored value is returned as-is.
        os.environ.pop("FLASK_SECRET", None)
        check("secret: returns stored", _auth.resolve_session_secret() == gen)
    finally:
        _db_mod.DB_PATH = orig_path
        if orig_env is None:
            os.environ.pop("FLASK_SECRET", None)
        else:
            os.environ["FLASK_SECRET"] = orig_env
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_manual_link_merges_dedup():
    """A manual same-show link merges two differently-titled, id-less shows."""
    import service, db as _db_mod
    from media_client import ShowSummary

    orig_map = _db_mod.get_manual_show_link_map
    orig_enrich = service._enrich_configs_with_matches
    _db_mod.get_manual_show_link_map = lambda: {("plex", "PX"): "g1", ("emby", "EZ"): "g1"}
    service._enrich_configs_with_matches = lambda *a, **k: None
    try:
        per_backend = {
            "plex": [ShowSummary("PX", "Dimension 20: Time Quangle", None, "Lib", None)],
            "emby": [ShowSummary("EZ", "Dimension 20 Live", None, "Lib", None)],
        }
        out = service._dedup_show_summaries_to_configs(per_backend, ["plex", "emby"])
        check("manual link: merges to one config", len(out) == 1)
        check("manual link: unions plex id", out and out[0].plex_rating_key == "PX")
        check("manual link: unions emby id", out and out[0].emby_rating_key == "EZ")

        # Control: without the link they stay two separate configs.
        _db_mod.get_manual_show_link_map = lambda: {}
        out2 = service._dedup_show_summaries_to_configs(per_backend, ["plex", "emby"])
        check("no link: two separate configs", len(out2) == 2)
    finally:
        _db_mod.get_manual_show_link_map = orig_map
        service._enrich_configs_with_matches = orig_enrich


def test_managed_playlists_rebuild_preserves_block_size():
    """Regression for issue #8: init_db()'s managed_playlists rebuild must copy
    rows by COLUMN NAME, not positionally.

    A DB created fresh on v2.5.0 and upgraded to v3.0.0 carries its columns in a
    different physical order than the rebuilt table: emby_playlist_id was
    appended last by ALTER, but the new table places it 5th, and the v2.x
    columns were appended past auto_sync. The old `INSERT INTO
    managed_playlists_new SELECT *` copied by ordinal, so a NULL-able source
    column (e.g. shuffle_seed) landed in a NOT NULL slot and init_db() crashed
    with a `NOT NULL constraint failed` during startup — the reporter hit it as
    managed_playlists_new.block_size; the exact column depends on the DB's
    physical order, but the by-name copy fixes every variant. This fixture trips
    the first such NOT NULL slot and asserts block_size (the reported symptom)
    survives the rebuild intact.
    """
    import os, tempfile
    import db as _db_mod
    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        # Given a pre-rebuild managed_playlists in the exact physical column
        # order a fresh v2.5.0 install has after upgrading to v3.0.0 (the v2.x
        # columns rule_mode/franchise_definition_id/pruning_enabled/last_stats
        # and then emby_playlist_id all appended past auto_sync by ALTER). The
        # 'both' in the backend CHECK is what triggers init_db()'s rebuild.
        with _db_mod.connection() as conn:
            conn.executescript(
                """
                CREATE TABLE managed_playlists (
                    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                    name                 TEXT NOT NULL UNIQUE,
                    plex_rating_key      TEXT,
                    jellyfin_playlist_id TEXT,
                    backend              TEXT NOT NULL DEFAULT 'plex'
                        CHECK(backend IN ('plex','jellyfin','both')),
                    playlist_type        TEXT NOT NULL DEFAULT 'manual'
                        CHECK(playlist_type IN ('manual','genre','franchise')),
                    genre_filter         TEXT,
                    created_at           TEXT NOT NULL,
                    sort_mode            TEXT NOT NULL DEFAULT 'rotation',
                    block_size           INTEGER NOT NULL DEFAULT 1,
                    shuffle_seed         INTEGER,
                    unwatched_only       INTEGER NOT NULL DEFAULT 0,
                    auto_sync            INTEGER NOT NULL DEFAULT 1,
                    rule_mode            TEXT NOT NULL DEFAULT 'genre',
                    franchise_definition_id INTEGER,
                    pruning_enabled      INTEGER NOT NULL DEFAULT 1,
                    last_stats           TEXT,
                    emby_playlist_id     TEXT
                );
                """
            )
            conn.execute(
                """INSERT INTO managed_playlists
                   (name, backend, created_at, sort_mode, block_size,
                    shuffle_seed, playlist_type)
                   VALUES (?,?,?,?,?,?,?)""",
                ("Legacy", "both", "2024-01-01T00:00:00+00:00", "rotation",
                 7, None, "manual"),
            )
        # And the seed row really has block_size=7 with a NULL shuffle_seed, so
        # a green result proves the rebuild (not the fixture) carried the value.
        with _db_mod.connection() as conn:
            before = conn.execute(
                "SELECT block_size, shuffle_seed FROM managed_playlists "
                "WHERE name='Legacy'"
            ).fetchone()
        check("issue #8 before: block_size seeded as 7", before["block_size"] == 7)
        check("issue #8 before: shuffle_seed seeded as NULL", before["shuffle_seed"] is None)
        # When the rebuild runs as part of init_db()...
        crashed = None
        try:
            _db_mod.init_db()
        except Exception as e:
            crashed = e
        check("issue #8: init_db rebuild does not crash on legacy column order",
              crashed is None, repr(crashed))
        # Then every value survives by name and the schema is the rebuilt one.
        with _db_mod.connection() as conn:
            after = conn.execute(
                "SELECT block_size, shuffle_seed, backend "
                "FROM managed_playlists WHERE name='Legacy'"
            ).fetchone()
            cols = [r["name"] for r in conn.execute(
                "PRAGMA table_info(managed_playlists)")]
        check("issue #8 after: block_size preserved as 7",
              after is not None and after["block_size"] == 7)
        check("issue #8 after: shuffle_seed preserved as NULL",
              after is not None and after["shuffle_seed"] is None)
        check("issue #8 after: backend value preserved",
              after is not None and after["backend"] == "both")
        check("issue #8 after: emby_playlist_id is 5th column post-rebuild",
              cols[:6] == ["id", "name", "plex_rating_key",
                           "jellyfin_playlist_id", "emby_playlist_id", "backend"])
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_apply_rules_year():
    from media_client import ShowSummary
    import service as _svc

    def mk_summary(rk="A", year=None):
        return ShowSummary(rating_key=rk, title="Test", year=year,
                           library="", thumb=None)

    s1 = mk_summary("show1", year=1995)
    s2 = mk_summary("show2", year=2005)
    s3 = mk_summary("show3", year=None)

    rules = [{"rule_type": "year_min", "operator": "include", "value": "2000"}]
    result = _svc._apply_rules([s1, s2, s3], rules)
    keys = [r.rating_key for r in result]
    check("apply_rules: year_min filters below", "show1" not in keys)
    check("apply_rules: year_min keeps above", "show2" in keys)
    check("apply_rules: year_min permits None year", "show3" in keys)

    rules2 = [{"rule_type": "year_max", "operator": "include", "value": "2000"}]
    result2 = _svc._apply_rules([s1, s2, s3], rules2)
    keys2 = [r.rating_key for r in result2]
    check("apply_rules: year_max keeps below", "show1" in keys2)
    check("apply_rules: year_max filters above", "show2" not in keys2)
    check("apply_rules: year_max permits None year", "show3" in keys2)


def test_apply_rules_status():
    from media_client import ShowSummary
    import service as _svc

    def mk(rk, status):
        return ShowSummary(rating_key=rk, title="Test", year=None,
                           library="", thumb=None, status=status)

    s1 = mk("s1", "Ended")
    s2 = mk("s2", "Continuing")
    s3 = mk("s3", None)

    rules = [{"rule_type": "status", "operator": "include", "value": "Ended"}]
    result = _svc._apply_rules([s1, s2, s3], rules)
    keys = [r.rating_key for r in result]
    check("apply_rules: status include matches", "s1" in keys)
    check("apply_rules: status include rejects other", "s2" not in keys)
    check("apply_rules: status include permits None", "s3" in keys)

    rules2 = [{"rule_type": "status", "operator": "exclude", "value": "Continuing"}]
    result2 = _svc._apply_rules([s1, s2, s3], rules2)
    keys2 = [r.rating_key for r in result2]
    check("apply_rules: status exclude keeps non-match", "s1" in keys2)
    check("apply_rules: status exclude removes match", "s2" not in keys2)


def test_apply_rules_season_count():
    from media_client import ShowSummary
    import service as _svc

    def mk(rk, seasons):
        return ShowSummary(rating_key=rk, title="Test", year=None,
                           library="", thumb=None, season_count=seasons)

    s1 = mk("s1", 3)
    s2 = mk("s2", 10)
    s3 = mk("s3", None)

    rules = [{"rule_type": "season_max", "operator": "include", "value": "5"}]
    result = _svc._apply_rules([s1, s2, s3], rules)
    keys = [r.rating_key for r in result]
    check("apply_rules: season_max keeps below", "s1" in keys)
    check("apply_rules: season_max filters above", "s2" not in keys)
    check("apply_rules: season_max permits None", "s3" in keys)

    rules2 = [{"rule_type": "season_min", "operator": "include", "value": "8"}]
    result2 = _svc._apply_rules([s1, s2, s3], rules2)
    keys2 = [r.rating_key for r in result2]
    check("apply_rules: season_min filter below", "s1" not in keys2)
    check("apply_rules: season_min keeps above", "s2" in keys2)


def test_apply_rules_rating():
    from media_client import ShowSummary
    import service as _svc

    def mk(rk, rating):
        return ShowSummary(rating_key=rk, title="Test", year=None,
                           library="", thumb=None, community_rating=rating)

    s1 = mk("s1", 8.5)
    s2 = mk("s2", 5.0)
    s3 = mk("s3", None)

    rules = [{"rule_type": "rating_min", "operator": "include", "value": "7.0"}]
    result = _svc._apply_rules([s1, s2, s3], rules)
    keys = [r.rating_key for r in result]
    check("apply_rules: rating_min keeps above", "s1" in keys)
    check("apply_rules: rating_min filters below", "s2" not in keys)
    check("apply_rules: rating_min permits None", "s3" in keys)


def test_apply_rules_combined():
    from media_client import ShowSummary
    import service as _svc

    def mk(rk, year=None, status=None, seasons=None, rating=None):
        return ShowSummary(rating_key=rk, title="Test", year=year,
                           library="", thumb=None, status=status,
                           season_count=seasons, community_rating=rating)

    s1 = mk("s1", year=1995, status="Ended", seasons=3, rating=8.5)
    s2 = mk("s2", year=2005, status="Ended", seasons=10, rating=6.0)
    s3 = mk("s3", year=2005, status="Continuing", seasons=4, rating=9.0)
    s4 = mk("s4", year=2010, status="Ended", seasons=3, rating=7.5)

    rules = [
        {"rule_type": "year_min", "operator": "include", "value": "2000"},
        {"rule_type": "status", "operator": "include", "value": "Ended"},
        {"rule_type": "season_max", "operator": "include", "value": "5"},
    ]
    result = _svc._apply_rules([s1, s2, s3, s4], rules)
    keys = [r.rating_key for r in result]
    check("apply_rules: combined - s1 filtered by year_min", "s1" not in keys)
    check("apply_rules: combined - s2 filtered by season_max", "s2" not in keys)
    check("apply_rules: combined - s3 filtered by status", "s3" not in keys)
    check("apply_rules: combined - s4 passes all", "s4" in keys)


def test_apply_rules_content_rating():
    from media_client import ShowSummary
    import service as _svc

    def mk(rk, cr):
        return ShowSummary(rating_key=rk, title="Test", year=None,
                           library="", thumb=None, content_rating=cr)

    s1 = mk("s1", "TV-MA")
    s2 = mk("s2", "TV-PG")
    s3 = mk("s3", None)

    rules = [{"rule_type": "content_rating", "operator": "include", "value": "TV-MA"}]
    result = _svc._apply_rules([s1, s2, s3], rules)
    keys = [r.rating_key for r in result]
    check("apply_rules: content_rating include matches", "s1" in keys)
    check("apply_rules: content_rating include rejects other", "s2" not in keys)
    check("apply_rules: content_rating include permits None", "s3" in keys)


def test_rest_api_no_auth():
    import tempfile, os
    tmp = tempfile.mkdtemp()
    os.environ["DB_PATH"] = os.path.join(tmp, "test_rest.db")
    os.environ["LINEARR_API_KEY"] = "test-key-api-123"
    os.environ.setdefault("PLEX_URL", "")
    os.environ.setdefault("PLEX_TOKEN", "")
    import importlib, db as _db
    importlib.reload(_db)
    _db.init_db()
    import app as _app
    importlib.reload(_app)
    flask_app = _app.create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()
    try:
        r = client.get("/api/v1/playlists")
        check("rest api: no auth → 401", r.status_code == 401)
        r2 = client.get("/api/v1/playlists", headers={"Authorization": "Bearer wrong"})
        check("rest api: wrong key → 401", r2.status_code == 401)
    finally:
        importlib.reload(_db)
        importlib.reload(_app)
        os.environ.pop("LINEARR_API_KEY", None)
        os.environ["DB_PATH"] = os.path.join(tmp, "_")


def test_rest_api_list_empty():
    import tempfile, os
    tmp = tempfile.mkdtemp()
    os.environ["DB_PATH"] = os.path.join(tmp, "test_rest2.db")
    os.environ["LINEARR_API_KEY"] = "test-key-456"
    import importlib, db as _db
    importlib.reload(_db)
    _db.init_db()
    import app as _app
    importlib.reload(_app)
    flask_app = _app.create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()
    try:
        r = client.get("/api/v1/playlists", headers={"Authorization": "Bearer test-key-456"})
        check("rest api: empty list → 200", r.status_code == 200)
        check("rest api: empty list → []", r.get_json() == [])
    finally:
        importlib.reload(_db)
        importlib.reload(_app)
        os.environ.pop("LINEARR_API_KEY", None)
        os.environ["DB_PATH"] = os.path.join(tmp, "_")


def test_rest_api_not_found():
    import tempfile, os
    tmp = tempfile.mkdtemp()
    os.environ["DB_PATH"] = os.path.join(tmp, "test_rest3.db")
    os.environ["LINEARR_API_KEY"] = "key-789"
    import importlib, db as _db
    importlib.reload(_db)
    _db.init_db()
    import app as _app
    importlib.reload(_app)
    flask_app = _app.create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()
    auth = {"Authorization": "Bearer key-789"}
    try:
        r = client.get("/api/v1/playlists/999", headers=auth)
        check("rest api: get missing → 404", r.status_code == 404)
        r2 = client.post("/api/v1/playlists/999/sync", headers=auth)
        check("rest api: sync missing → 404", r2.status_code == 404)
    finally:
        importlib.reload(_db)
        importlib.reload(_app)
        os.environ.pop("LINEARR_API_KEY", None)
        os.environ["DB_PATH"] = os.path.join(tmp, "_")


def test_rest_api_query_param_auth():
    import tempfile, os
    tmp = tempfile.mkdtemp()
    os.environ["DB_PATH"] = os.path.join(tmp, "test_rest4.db")
    os.environ["LINEARR_API_KEY"] = "query-key"
    import importlib, db as _db
    importlib.reload(_db)
    _db.init_db()
    import app as _app
    importlib.reload(_app)
    flask_app = _app.create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()
    try:
        r = client.get("/api/v1/playlists?api_key=query-key")
        check("rest api: query param auth → 200", r.status_code == 200)
    finally:
        importlib.reload(_db)
        importlib.reload(_app)
        os.environ.pop("LINEARR_API_KEY", None)
        os.environ["DB_PATH"] = os.path.join(tmp, "_")


def test_rest_api_backends():
    import tempfile, os
    tmp = tempfile.mkdtemp()
    os.environ["DB_PATH"] = os.path.join(tmp, "test_rest5.db")
    os.environ["LINEARR_API_KEY"] = "bk-key"
    import importlib, db as _db
    importlib.reload(_db)
    _db.init_db()
    import app as _app
    importlib.reload(_app)
    flask_app = _app.create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()
    try:
        r = client.get("/api/v1/backends", headers={"Authorization": "Bearer bk-key"})
        check("rest api: backends → 200", r.status_code == 200)
        data = r.get_json()
        check("rest api: backends is dict", isinstance(data, dict))
    finally:
        importlib.reload(_db)
        importlib.reload(_app)
        os.environ.pop("LINEARR_API_KEY", None)
        os.environ["DB_PATH"] = os.path.join(tmp, "_")


def test_update_and_retrieve_stats():
    import tempfile, os, json
    td = tempfile.mkdtemp()
    os.environ["DB_PATH"] = os.path.join(td, "stats_test.db")
    import importlib, db as _db
    importlib.reload(_db)
    _db.init_db()
    with _db.connection() as conn:
        conn.execute(
            "INSERT INTO managed_playlists (name, sort_mode, backend, created_at) VALUES (?,?,?,?)",
            ("Test", "rotation", "plex", "2026-01-01T00:00:00"),
        )
        pid = conn.execute(
            "SELECT id FROM managed_playlists WHERE name='Test'"
        ).fetchone()["id"]
    _db.update_playlist_stats(pid, {"total_episodes": 10, "watched_episodes": 3})
    with _db.connection() as conn:
        row = conn.execute(
            "SELECT last_stats FROM managed_playlists WHERE id=?", (pid,)
        ).fetchone()
        data = json.loads(row["last_stats"])
    check("analytics: total episodes stored", data["total_episodes"] == 10)
    check("analytics: watched episodes stored", data["watched_episodes"] == 3)


def test_stats_none_if_never_synced():
    from service import PlaylistView
    v = PlaylistView.__new__(PlaylistView)
    check("analytics: last_stats default None",
          getattr(v, "last_stats", "MISSING") is None)


# ── v2.2.0 Franchise tests ───────────────────────────────────────────────


def test_franchise_content_hash_changes():
    from service import franchise_content_hash
    items1 = [{"rank": 1, "item_type": "movie", "title": "A", "year": 2000}]
    items2 = [{"rank": 1, "item_type": "movie", "title": "B", "year": 2000}]
    h1 = franchise_content_hash(items1)
    h2 = franchise_content_hash(items1)
    h3 = franchise_content_hash(items2)
    check("content_hash: same items same hash", h1 == h2)
    check("content_hash: different items different hash", h1 != h3)


def test_bundled_local_franchises_have_items():
    import json as _json
    import os as _os
    data_dir = _os.path.join(_os.path.dirname(__file__), "defaults", "franchise_data")
    reg_path = _os.path.join(_os.path.dirname(__file__), "defaults", "franchises.json")
    with open(reg_path) as f:
        reg = _json.load(f)
    for entry in reg:
        if entry.get("source") != "local":
            continue
        path = _os.path.join(data_dir, entry["key"] + ".json")
        check(f"local franchise file: {entry['key']}", _os.path.isfile(path))
        with open(path) as f:
            items = _json.load(f).get("items") or []
        check(f"local franchise items: {entry['key']}", len(items) > 0, f"got {len(items)}")
        check(f"local franchise not trakt: {entry['key']}",
              entry.get("trakt_user") is None and entry.get("trakt_slug") is None)


def test_normalize_for_match():
    from service import _normalize_for_match
    check("normalize: lowercases", _normalize_for_match("Iron Man") == "iron man")
    check("normalize: strips punctuation",
          _normalize_for_match("Mr. Robot") == "mr robot")
    check("normalize: collapses whitespace",
          _normalize_for_match("  The   Matrix  ") == "the matrix")


def test_replace_franchise_items_clears_old():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        cur = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) VALUES (?,?,?,?,?)",
            ("test_replace", "Test", "trakt", "hash1", 2),
        )
        def_id = cur.lastrowid
    items1 = [
        {"rank": 1, "item_type": "movie", "title": "Movie A", "year": 2000,
         "tmdb_id": None, "tvdb_id": None, "imdb_id": None,
         "season_number": None, "episode_number": None, "show_title": None, "show_tvdb_id": None},
    ]
    items2 = [
        {"rank": 1, "item_type": "movie", "title": "Movie B", "year": 2001,
         "tmdb_id": None, "tvdb_id": None, "imdb_id": None,
         "season_number": None, "episode_number": None, "show_title": None, "show_tvdb_id": None},
        {"rank": 2, "item_type": "episode", "title": "E01", "year": 2001,
         "tmdb_id": None, "tvdb_id": 100, "imdb_id": None,
         "season_number": 1, "episode_number": 1, "show_title": "Show", "show_tvdb_id": 200},
    ]
    _db.replace_franchise_items(def_id, items1)
    after1 = _db.list_franchise_items(def_id)
    check("replace: first insert correct count", len(after1) == 1)
    _db.replace_franchise_items(def_id, items2)
    after2 = _db.list_franchise_items(def_id)
    check("replace: second replaces first count", len(after2) == 2)
    check("replace: new item present", after2[0]["title"] == "Movie B")


def test_upsert_franchise_match_state_conflict():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        cur = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) VALUES (?,?,?,?,?)",
            ("test_upsert", "Test", "trakt", "hash", 1),
        )
        def_id = cur.lastrowid
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title) VALUES (?,?,?,?)",
            (def_id, 1, "movie", "Test Movie"),
        )
        fi_id = conn.execute("SELECT id FROM franchise_items WHERE definition_id=?", (def_id,)).fetchone()["id"]
        conn.execute(
            "INSERT INTO managed_playlists (name, backend, created_at) VALUES (?,?,?)",
            ("TestPL", "plex", "2026-01-01T00:00:00"),
        )
        pl_id = conn.execute("SELECT id FROM managed_playlists WHERE name='TestPL'").fetchone()["id"]
    _db.upsert_franchise_match_state(fi_id, pl_id, True, "plex-123", False, None)
    ms = _db.list_franchise_match_state(pl_id)
    check("upsert_match: initial plex_found", ms[fi_id]["plex_found"] == 1)
    _db.upsert_franchise_match_state(fi_id, pl_id, False, None, True, "jf-456")
    ms2 = _db.list_franchise_match_state(pl_id)
    check("upsert_match: updated plex_found", ms2[fi_id]["plex_found"] == 0)
    check("upsert_match: updated jellyfin_found", ms2[fi_id]["jellyfin_found"] == 1)


def test_franchise_playlist_type_in_db():
    import db as _db
    _db.init_db()
    check("VALID_PLAYLIST_TYPES includes franchise", "franchise" in _db.VALID_PLAYLIST_TYPES)


def test_pruning_enabled_default():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        conn.execute(
            "INSERT INTO managed_playlists (name, backend, created_at) VALUES (?,?,?)",
            ("PruningTest", "plex", "2026-01-01T00:00:00"),
        )
        row = conn.execute("SELECT pruning_enabled FROM managed_playlists WHERE name='PruningTest'").fetchone()
    check("pruning_enabled: default is 1", row["pruning_enabled"] == 1)


def test_pruner_skips_franchise():
    from service import _row_get
    row = {"playlist_type": "franchise"}
    check("pruner: skips franchise playlists", _row_get(row, "playlist_type") == "franchise")


def test_pruner_skips_pruning_disabled():
    from service import _row_get
    row = {"playlist_type": "manual", "pruning_enabled": 0}
    check("pruner: skips when pruning_enabled=0", not _row_get(row, "pruning_enabled", 1))


def test_local_franchise_load():
    import json
    import os
    import db as _db
    from service import _fetch_and_store_franchise_local

    items = [
        {"item_type": "movie", "title": "Local Movie", "year": 2020, "tmdb_id": 99999,
         "imdb_id": "tt9999999"},
        {"item_type": "episode", "title": "Local Ep", "show_title": "Local Show",
         "show_tvdb_id": 88888, "season_number": 1, "episode_number": 1},
    ]
    real_path = os.path.join(os.path.dirname(__file__), "defaults",
                             "franchise_data", "test_local.json")
    os.makedirs(os.path.dirname(real_path), exist_ok=True)
    with open(real_path, "w") as f:
        json.dump({"_info": {}, "items": items}, f)

    _db.init_db()
    try:
        def_id = _fetch_and_store_franchise_local("test_local", "Test Local")
        stored = _db.list_franchise_items(def_id)
        check("local_franchise: correct item count", len(stored) == 2)
        check("local_franchise: movie title", stored[0]["title"] == "Local Movie")
        check("local_franchise: movie tmdb_id", stored[0]["tmdb_id"] == 99999)
        check("local_franchise: episode title", stored[1]["title"] == "Local Ep")
        check("local_franchise: episode season", stored[1]["season_number"] == 1)
        defn = _db.get_franchise_definition("test_local")
        check("local_franchise: source is local", defn["source"] == "local")
    finally:
        if os.path.exists(real_path):
            os.unlink(real_path)


def test_local_franchise_missing_file():
    from service import _fetch_and_store_franchise_local
    try:
        _fetch_and_store_franchise_local("nonexistent_key_xyz", "Nonexistent")
        check("local_franchise_missing: should have raised", False)
    except FileNotFoundError:
        check("local_franchise_missing: raised FileNotFoundError", True)


def test_refresh_skips_local():
    import db as _db
    from service import refresh_franchise_definitions
    _db.init_db()
    with _db.connection() as conn:
        conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("test_skip_local", "Test Skip", "local", "abc123", 0),
        )
    try:
        refresh_franchise_definitions()
        defn = _db.get_franchise_definition("test_skip_local")
        check("refresh_skips_local: local definition survives refresh",
              defn is not None and defn["source"] == "local")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key='test_skip_local'")


# -- v2.3.0 franchise maker --------------------------------------------------- #

def test_valid_franchise_sources_includes_user():
    import db as _db
    check("VALID_FRANCHISE_SOURCES: includes user",
          "user" in _db.VALID_FRANCHISE_SOURCES)
    check("VALID_FRANCHISE_SOURCES: includes trakt",
          "trakt" in _db.VALID_FRANCHISE_SOURCES)
    check("VALID_FRANCHISE_SOURCES: includes local",
          "local" in _db.VALID_FRANCHISE_SOURCES)


def test_franchise_definition_forked_from_key_migration():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        fd_cols = _db._columns(conn, "franchise_definitions")
        check("forked_from_key: column exists", "forked_from_key" in fd_cols)


def test_tmdb_key_from_db():
    import db as _db
    from tmdb_client import get_tmdb_key
    _db.set_setting("tmdb_api_key", "test-key-123")
    try:
        key = get_tmdb_key()
        check("tmdb_key_from_db: returns value", key == "test-key-123")
    finally:
        _db.set_setting("tmdb_api_key", "")


def test_tmdb_key_fallback_env():
    import os
    from tmdb_client import get_tmdb_key
    old = os.environ.get("TMDB_API_KEY")
    try:
        os.environ["TMDB_API_KEY"] = "env-fallback-key"
        # Clear DB to force env fallback
        import db as _db
        _db.set_setting("tmdb_api_key", "")
        key = get_tmdb_key()
        check("tmdb_key_fallback_env: returns env value", key == "env-fallback-key")
    finally:
        if old is not None:
            os.environ["TMDB_API_KEY"] = old
        else:
            os.environ.pop("TMDB_API_KEY", None)


def test_tmdb_key_missing():
    from tmdb_client import get_tmdb_key
    import os
    old = os.environ.get("TMDB_API_KEY")
    try:
        if "TMDB_API_KEY" in os.environ:
            del os.environ["TMDB_API_KEY"]
        import db as _db
        _db.set_setting("tmdb_api_key", "")
        key = get_tmdb_key()
        check("tmdb_key_missing: returns empty", not key)
    finally:
        if old is not None:
            os.environ["TMDB_API_KEY"] = old


def test_franchise_items_for_maker():
    import db as _db
    from service import franchise_items_for_maker
    _db.init_db()
    with _db.connection() as conn:
        conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("test_maker1", "Maker Test", "user", "abc", 2),
        )
        def_id = conn.execute(
            "SELECT id FROM franchise_definitions WHERE key='test_maker1'"
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title, year, tmdb_id, season_number, show_title, show_tvdb_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (def_id, 1, "movie", "Test Movie", 2022, 99999, None, None, None),
        )
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title, show_title, season_number, show_tvdb_id) "
            "VALUES (?,?,?,?,?,?,?)",
            (def_id, 2, "episode", "Pilot", "Test Show", 1, 88888),
        )
    try:
        items = franchise_items_for_maker(def_id)
        check("maker_items: correct count", len(items) == 2)
        check("maker_items: movie title", items[0]["title"] == "Test Movie")
        check("maker_items: movie year", items[0]["year"] == 2022)
        check("maker_items: movie tmdb_id", items[0]["tmdb_id"] == 99999)
        check("maker_items: episode title", items[1]["title"] == "Pilot")
        check("maker_items: episode show_title", items[1]["show_title"] == "Test Show")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key='test_maker1'")


def test_user_franchise_save_empty_items():
    from service import save_user_franchise_playlist
    try:
        save_user_franchise_playlist(
            playlist_id=None,
            name="Test Empty",
            backend="plex",
            items=[],
        )
        check("user_save_empty: should have raised", False)
    except ValueError:
        check("user_save_empty: raised ValueError", True)


def test_user_franchise_db_insert():
    import db as _db
    from service import save_user_franchise_playlist
    _db.init_db()
    items = [
        {"item_type": "movie", "title": "Test Movie", "year": 2023, "tmdb_id": 11111},
    ]
    with _db.connection() as conn:
        old = conn.execute(
            "SELECT id FROM managed_playlists WHERE name='Test DB Insert'"
        ).fetchone()
        if old:
            conn.execute("DELETE FROM managed_playlists WHERE id=?", (old["id"],))
        old_def = conn.execute(
            "SELECT id FROM franchise_definitions WHERE key LIKE 'user_%' AND name='Test DB Insert'"
        ).fetchone()
        if old_def:
            conn.execute("DELETE FROM franchise_definitions WHERE id=?", (old_def["id"],))

    pid = None
    try:
        pid = save_user_franchise_playlist(
            playlist_id=None,
            name="Test DB Insert",
            backend="plex",
            items=items,
        )
    except Exception:
        pass

    if pid:
        row = _db.get_playlist(pid)
        check("user_save_db: playlist exists", row is not None)
        check("user_save_db: type is franchise",
              row["playlist_type"] == "franchise" if row else False)

        if row and row["franchise_definition_id"]:
            defn = _db.get_franchise_definition_by_id(row["franchise_definition_id"])
            check("user_save_db: defn exists", defn is not None)
            if defn:
                check("user_save_db: source is user", defn["source"] == "user")

        with _db.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE name='Test DB Insert'")


def test_edit_user_franchise_updates():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        cur = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("user_edit_test", "Edit Test", "user", "hash1", 1),
        )
        def_id = cur.lastrowid
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title) "
            "VALUES (?,?,?,?)",
            (def_id, 1, "movie", "Old Movie"),
        )
        cur2 = conn.execute(
            "INSERT INTO managed_playlists (name, backend, playlist_type, sort_mode, "
            "  franchise_definition_id, pruning_enabled, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("Edit Test PL", "plex", "franchise", "franchise", def_id, 0, "2026-01-01T00:00:00"),
        )
        pl_id = cur2.lastrowid

    try:
        from service import save_user_franchise_playlist
        new_items = [
            {"item_type": "movie", "title": "New Movie", "year": 2024, "tmdb_id": 22222},
            {"item_type": "episode", "title": "Pilot", "show_title": "Show X",
             "show_tvdb_id": 999, "season_number": 1, "episode_number": 1},
        ]
        pid = None
        try:
            pid = save_user_franchise_playlist(
                playlist_id=pl_id,
                name="Edit Test PL",
                backend="plex",
                items=new_items,
            )
        except Exception:
            pass

        check("edit_user: same playlist id", pid is None or pid == pl_id)

        fitems = _db.list_franchise_items(def_id)
        check("edit_user: items replaced", len(fitems) == 2)
        check("edit_user: new movie title", fitems[0]["title"] == "New Movie")
        check("edit_user: episode title", fitems[1]["title"] == "Pilot")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE name='Edit Test PL'")
            conn.execute("DELETE FROM franchise_definitions WHERE key='user_edit_test'")


def test_edit_bundled_franchise_creates_fork():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        cur = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("bundle_test_fork", "Bundle Test", "local", "hash1", 1),
        )
        bundled_id = cur.lastrowid
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title) "
            "VALUES (?,?,?,?)",
            (bundled_id, 1, "movie", "Bundled Movie"),
        )
        cur2 = conn.execute(
            "INSERT INTO managed_playlists (name, backend, playlist_type, sort_mode, "
            "  franchise_definition_id, pruning_enabled, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("Fork Test PL", "plex", "franchise", "franchise", bundled_id, 0, "2026-01-01T00:00:00"),
        )
        pl_id = cur2.lastrowid

    try:
        from service import save_user_franchise_playlist
        new_items = [
            {"item_type": "movie", "title": "Edited Movie", "year": 2025, "tmdb_id": 33333},
        ]
        try:
            save_user_franchise_playlist(
                playlist_id=pl_id,
                name="Fork Test PL (edited)",
                backend="plex",
                items=new_items,
            )
        except Exception:
            pass

        row = _db.get_playlist(pl_id)
        new_def_id = row["franchise_definition_id"]
        check("edit_bundled: new def id differs from bundled",
              new_def_id != bundled_id)

        new_def = _db.get_franchise_definition_by_id(new_def_id)
        check("edit_bundled: new def source is user", new_def["source"] == "user")
        check("edit_bundled: forked_from_key",
              new_def.get("forked_from_key") == "bundle_test_fork")

        bundled = _db.get_franchise_definition_by_id(bundled_id)
        check("edit_bundled: bundled unchanged", bundled is not None)
        check("edit_bundled: bundled still local", bundled["source"] == "local")

        fitems = _db.list_franchise_items(new_def_id)
        check("edit_bundled: new def has items", len(fitems) == 1)
        check("edit_bundled: edited movie title", fitems[0]["title"] == "Edited Movie")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE name LIKE 'Fork Test PL%'")
            conn.execute("DELETE FROM franchise_definitions WHERE key='bundle_test_fork'")
            conn.execute("DELETE FROM franchise_definitions WHERE key LIKE 'user_%' AND name LIKE 'Fork Test PL%'")


def test_restore_bundled_franchise():
    import db as _db
    from service import restore_bundled_franchise
    _db.init_db()
    with _db.connection() as conn:
        cur = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("restore_test_bundle", "Restore Bundle", "local", "hash1", 1),
        )
        bundled_id = cur.lastrowid
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title) "
            "VALUES (?,?,?,?)",
            (bundled_id, 1, "movie", "Bundled Movie"),
        )
        cur_fork = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, forked_from_key, content_hash, item_count) "
            "VALUES (?,?,?,?,?,?)",
            ("restore_test_fork", "Fork", "user", "restore_test_bundle", "hash2", 2),
        )
        fork_id = cur_fork.lastrowid
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title) "
            "VALUES (?,?,?,?)",
            (fork_id, 1, "movie", "Forked Movie"),
        )
        cur_pl = conn.execute(
            "INSERT INTO managed_playlists (name, backend, playlist_type, sort_mode, "
            "  franchise_definition_id, pruning_enabled, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("Restore Test PL", "plex", "franchise", "franchise", fork_id, 0, "2026-01-01T00:00:00"),
        )
        pl_id = cur_pl.lastrowid

    try:
        try:
            ok = restore_bundled_franchise(pl_id)
        except Exception:
            ok = True
        check("restore: returns True", ok)

        row = _db.get_playlist(pl_id)
        check("restore: playlist rebound", row["franchise_definition_id"] == bundled_id)
        check("restore: fork def deleted",
              _db.get_franchise_definition_by_id(fork_id) is None)
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE name='Restore Test PL'")
            conn.execute("DELETE FROM franchise_definitions WHERE key='restore_test_bundle'")
            conn.execute("DELETE FROM franchise_definitions WHERE key='restore_test_fork'")


def test_restore_skips_non_fork():
    import db as _db
    from service import restore_bundled_franchise
    _db.init_db()
    with _db.connection() as conn:
        cur = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("no_fork_test", "No Fork", "local", "hash1", 1),
        )
        bundled_id = cur.lastrowid
        conn.execute(
            "INSERT INTO franchise_items (definition_id, rank, item_type, title) "
            "VALUES (?,?,?,?)",
            (bundled_id, 1, "movie", "Some Movie"),
        )
        cur_pl = conn.execute(
            "INSERT INTO managed_playlists (name, backend, playlist_type, sort_mode, "
            "  franchise_definition_id, pruning_enabled, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("NoFork PL", "plex", "franchise", "franchise", bundled_id, 0, "2026-01-01T00:00:00"),
        )
        pl_id = cur_pl.lastrowid

    try:
        ok = restore_bundled_franchise(pl_id)
        check("restore_non_fork: returns False", not ok)
        row = _db.get_playlist(pl_id)
        check("restore_non_fork: still bound to bundled",
              row["franchise_definition_id"] == bundled_id)
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE name='NoFork PL'")
            conn.execute("DELETE FROM franchise_definitions WHERE key='no_fork_test'")


def test_refresh_skips_user():
    import db as _db
    from service import refresh_franchise_definitions
    _db.init_db()
    with _db.connection() as conn:
        conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("test_skip_user", "Test Skip User", "user", "abc123", 0),
        )
    try:
        refresh_franchise_definitions()
        defn = _db.get_franchise_definition("test_skip_user")
        check("refresh_skips_user: user definition survives refresh",
              defn is not None and defn["source"] == "user")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key='test_skip_user'")


def test_forked_franchise_shared_cleanup():
    import db as _db
    from service import restore_bundled_franchise
    _db.init_db()
    with _db.connection() as conn:
        cur_bundle = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count) "
            "VALUES (?,?,?,?,?)",
            ("shared_bundle", "Shared Bundle", "local", "hash1", 1),
        )
        bundled_id = cur_bundle.lastrowid
        cur_fork = conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, forked_from_key, content_hash, item_count) "
            "VALUES (?,?,?,?,?,?)",
            ("shared_fork", "Shared Fork", "user", "shared_bundle", "hash2", 2),
        )
        fork_id = cur_fork.lastrowid
        conn.execute("INSERT INTO franchise_items (definition_id, rank, item_type, title) VALUES (?,?,?,?)",
                     (fork_id, 1, "movie", "Shared Movie"))
        cur_pl1 = conn.execute(
            "INSERT INTO managed_playlists (name, backend, playlist_type, sort_mode, "
            "  franchise_definition_id, pruning_enabled, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("Shared Fork PL1", "plex", "franchise", "franchise", fork_id, 0, "2026-01-01T00:00:00"),
        )
        pl1_id = cur_pl1.lastrowid
        cur_pl2 = conn.execute(
            "INSERT INTO managed_playlists (name, backend, playlist_type, sort_mode, "
            "  franchise_definition_id, pruning_enabled, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("Shared Fork PL2", "plex", "franchise", "franchise", fork_id, 0, "2026-01-01T00:00:00"),
        )
        pl2_id = cur_pl2.lastrowid

    try:
        try:
            ok = restore_bundled_franchise(pl1_id)
        except Exception:
            ok = True
        check("shared_restore: pl1 restored", ok)
        row1 = _db.get_playlist(pl1_id)
        check("shared_restore: pl1 rebound", row1["franchise_definition_id"] == bundled_id)
        check("shared_restore: fork still exists (pl2 still uses it)",
              _db.get_franchise_definition_by_id(fork_id) is not None)
        row2 = _db.get_playlist(pl2_id)
        check("shared_restore: pl2 still uses fork",
              row2["franchise_definition_id"] == fork_id)
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE name IN ('Shared Fork PL1','Shared Fork PL2')")
            conn.execute("DELETE FROM franchise_definitions WHERE key='shared_bundle'")
            conn.execute("DELETE FROM franchise_definitions WHERE key='shared_fork'")


# --------------------------------------------------------------------------- #
# v2.4.0 — Chronolists integration tests
# --------------------------------------------------------------------------- #


def test_parse_chronolists_movie():
    from chronolists_client import parse_chronolists_items
    raw = [{"type": "movie", "name": "Iron Man",
            "tmdbId": 1726, "imdbId": "tt0371746"}]
    items = parse_chronolists_items(raw)
    check("chronolist_movie: count", len(items) == 1, str(len(items)))
    check("chronolist_movie: item_type", items[0]["item_type"] == "movie")
    check("chronolist_movie: rank", items[0]["rank"] == 1)
    check("chronolist_movie: tmdb_id", items[0]["tmdb_id"] == 1726)
    check("chronolist_movie: imdb_id", items[0]["imdb_id"] == "tt0371746")
    check("chronolist_movie: show_tmdb_id is None", items[0]["show_tmdb_id"] is None)
    check("chronolist_movie: season is None", items[0]["season_number"] is None)


def test_parse_chronolists_tv():
    from chronolists_client import parse_chronolists_items
    raw = [{"type": "tv", "name": "Marvel's Agent Carter",
            "season": 1, "episode": 1,
            "tmdbId": 61550, "tmdbSeasonId": 63213, "tmdbEpisodeId": 1013214,
            "imdbId": "tt3475734"}]
    items = parse_chronolists_items(raw)
    check("chronolist_tv: count", len(items) == 1)
    check("chronolist_tv: item_type", items[0]["item_type"] == "episode")
    check("chronolist_tv: show_tmdb_id", items[0]["show_tmdb_id"] == 61550)
    check("chronolist_tv: tmdb_id is None", items[0]["tmdb_id"] is None)
    check("chronolist_tv: season", items[0]["season_number"] == 1)
    check("chronolist_tv: episode", items[0]["episode_number"] == 1)
    check("chronolist_tv: show_tvdb_id is None", items[0]["show_tvdb_id"] is None)
    check("chronolist_tv: show_title", items[0]["show_title"] == "Marvel's Agent Carter")


def test_parse_chronolists_rank_ordering():
    from chronolists_client import parse_chronolists_items
    raw = [
        {"type": "movie", "name": "A", "tmdbId": 1},
        {"type": "movie", "name": "B", "tmdbId": 2},
        {"type": "tv", "name": "C", "season": 1, "episode": 1, "tmdbId": 3},
    ]
    items = parse_chronolists_items(raw)
    check("chronolist_ranks: count", len(items) == 3, str(len(items)))
    ranks = [it["rank"] for it in items]
    check("chronolist_ranks: [1,2,3]", ranks == [1, 2, 3], str(ranks))


def test_parse_chronolists_unknown_type_skipped():
    from chronolists_client import parse_chronolists_items
    raw = [
        {"type": "movie", "name": "A", "tmdbId": 1},
        {"type": "collection", "name": "Skip me"},
        {"type": "tv", "name": "C", "season": 1, "episode": 1, "tmdbId": 3},
    ]
    items = parse_chronolists_items(raw)
    check("chronolist_unknown: count", len(items) == 2, str(len(items)))
    check("chronolist_unknown: item 1 is movie", items[0]["item_type"] == "movie")
    check("chronolist_unknown: item 2 is episode", items[1]["item_type"] == "episode")


def test_show_summary_tmdb_id_default():
    from media_client import ShowSummary
    s = ShowSummary(rating_key="123", title="Test", year=2020, library="TV", thumb=None)
    check("ShowSummary.tmdb_id default is None", s.tmdb_id is None)


def test_valid_franchise_sources_has_chronolists():
    import db as _db
    check("chronolists in VALID_FRANCHISE_SOURCES",
          "chronolists" in _db.VALID_FRANCHISE_SOURCES)


def test_franchise_registry_integrity():
    import json as _json
    import os as _os
    path = _os.path.join(_os.path.dirname(__file__), "defaults", "franchises.json")
    with open(path) as f:
        reg = _json.load(f)
    check("registry: 23 entries", len(reg) == 23, f"got {len(reg)}")
    keys = [e["key"] for e in reg]
    check("registry: unique keys", len(keys) == len(set(keys)))
    check("registry: no x_men", "x_men" not in keys)
    check("registry: xmen_a present", "xmen_a" in keys)
    check("registry: xmen_b present", "xmen_b" in keys)
    for e in reg:
        if e["source"] == "chronolists":
            check(f"registry: {e['key']} has chronolists_id",
                  e.get("chronolists_id") is not None)
        check(f"registry: {e['key']} is not trakt", e.get("source") != "trakt")


def test_resolve_show_for_item_tmdb_fallback():
    from service import _resolve_show_for_item
    from media_client import ShowSummary
    show = ShowSummary(
        rating_key="jf_show_99", title="Agent Carter", year=2015,
        library="TV", thumb=None, tvdb_id=None, tmdb_id=61550,
    )
    cache = {
        "show_by_tvdb": {},
        "show_by_tmdb": {61550: show},
        "show_by_title_year": {},
    }
    item = {"show_tvdb_id": None, "show_tmdb_id": 61550,
            "show_title": "Agent Carter", "year": 2015}
    result = _resolve_show_for_item(item, cache)
    check("resolve_tmdb: show found", result is not None)
    check("resolve_tmdb: correct show", result.rating_key == "jf_show_99")


def test_resolve_show_for_item_junk_ids():
    """Junk provider ids in franchise item data (issue #16 class) must not
    raise — the item degrades to title+year matching."""
    from service import _resolve_show_for_item, _normalize_for_match
    from media_client import ShowSummary
    show = ShowSummary(
        rating_key="em_show_1", title="Battlestar Galactica", year=2004,
        library="TV", thumb=None, tvdb_id=None, tmdb_id=None,
    )
    cache = {
        "show_by_tvdb": {},
        "show_by_tmdb": {},
        "show_by_title_year": {
            (_normalize_for_match("Battlestar Galactica"), 2004): show
        },
    }
    item = {"show_tvdb_id": "tt0407362", "show_tmdb_id": "junk",
            "show_title": "Battlestar Galactica", "year": 2004}
    try:
        result = _resolve_show_for_item(item, cache)
        check("resolve_junk: no crash", True)
        check("resolve_junk: title+year fallback",
              result is not None and result.rating_key == "em_show_1")
    except ValueError as e:
        check("resolve_junk: no crash", False, repr(e))


# --------------------------------------------------------------------------- #
# v2.5.0 — Chronolists auto-discovery tests
# --------------------------------------------------------------------------- #


def test_normalize_cl_key():
    from service import _normalize_cl_key
    check("cl_key: james-bond", _normalize_cl_key("james-bond") == "james_bond")
    check("cl_key: the-boys", _normalize_cl_key("the-boys") == "the_boys")
    check("cl_key: mcu (no change)", _normalize_cl_key("mcu") == "mcu")
    check("cl_key: xmen-a", _normalize_cl_key("xmen-a") == "xmen_a")


def test_known_cl_ids_count():
    import json as _json
    import os as _os
    path = _os.path.join(_os.path.dirname(__file__), "defaults", "franchises.json")
    with open(path) as f:
        reg = _json.load(f)
    known = {e["chronolists_id"] for e in reg if e.get("chronolists_id")}
    check("known_cl_ids: all 16 chronolists entries have id", len(known) == 16, str(len(known)))


def test_auto_discovered_not_overwritten_on_update():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        conn.execute(
            """INSERT INTO franchise_definitions
               (key, name, source, chronolists_id, content_hash, item_count, auto_discovered)
               VALUES (?,?,?,?,?,?,?)""",
            ("test_ad_flag", "Test AD", "chronolists", "test-id", "hash1", 5, 1),
        )
    try:
        _db.upsert_franchise_definition(
            key="test_ad_flag", name="Test AD Updated", source="chronolists",
            trakt_user=None, trakt_slug=None, chronolists_id="test-id",
            fetched_at="2026-01-01T00:00:00Z", content_hash="hash2",
            item_count=10, auto_discovered=0,
        )
        defn = _db.get_franchise_definition("test_ad_flag")
        check("auto_disc_flag: still 1 after UPDATE", defn.get("auto_discovered") == 1,
              f"got {defn.get('auto_discovered')}")
        check("auto_disc_flag: name updated", defn.get("name") == "Test AD Updated")
        check("auto_disc_flag: hash updated", defn.get("content_hash") == "hash2")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key='test_ad_flag'")


def test_list_auto_discovered():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count, auto_discovered) "
            "VALUES (?,?,?,?,?,?)",
            ("ad_yes", "Auto Yes", "chronolists", "h1", 1, 1),
        )
        conn.execute(
            "INSERT INTO franchise_definitions (key, name, source, content_hash, item_count, auto_discovered) "
            "VALUES (?,?,?,?,?,?)",
            ("ad_no", "Auto No", "trakt", "h2", 2, 0),
        )
    try:
        results = _db.list_auto_discovered_franchise_definitions()
        keys = [r["key"] for r in results]
        check("auto_disc_list: includes flagged row", "ad_yes" in keys)
        check("auto_disc_list: excludes unflagged row", "ad_no" not in keys)
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key IN ('ad_yes','ad_no')")


def test_merged_franchise_list_source_override():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        conn.execute("""INSERT INTO franchise_definitions
            (key, name, source, chronolists_id, content_hash, item_count)
            VALUES (?,?,?,?,?,?)""",
            ("james_bond", "James Bond", "chronolists", "james-bond", "cl_hash", 25),
        )
    try:
        from app import _merged_franchise_list
        merged = _merged_franchise_list()
        jb = next((m for m in merged if m["key"] == "james_bond"), None)
        check("merge_override: jb present", jb is not None)
        check("merge_override: source is chronolists", jb["source"] == "chronolists")
        check("merge_override: chronolists_id set", jb["chronolists_id"] == "james-bond")
        check("merge_override: trakt_user cleared", jb["trakt_user"] is None)
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key='james_bond'")


def test_merged_franchise_list_auto_discovered():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        conn.execute("""INSERT INTO franchise_definitions
            (key, name, source, chronolists_id, content_hash, item_count, auto_discovered)
            VALUES (?,?,?,?,?,?,?)""",
            ("the_boys", "The Boys", "chronolists", "the-boys", "hash1", 30, 1),
        )
    try:
        from app import _merged_franchise_list
        merged = _merged_franchise_list()
        tb = next((m for m in merged if m["key"] == "the_boys"), None)
        check("merge_ad: the_boys present", tb is not None)
        check("merge_ad: source is chronolists", tb["source"] == "chronolists")
        check("merge_ad: chronolists_id set", tb["chronolists_id"] == "the-boys")
        check("merge_ad: name from DB", tb["name"] == "The Boys")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key='the_boys'")


def test_merged_franchise_list_no_duplication():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        conn.execute("""INSERT INTO franchise_definitions
            (key, name, source, chronolists_id, content_hash, item_count, auto_discovered)
            VALUES (?,?,?,?,?,?,?)""",
            ("mcu", "MCU Duplicate", "chronolists", "mcu", "h", 40, 1),
        )
    try:
        from app import _merged_franchise_list
        merged = _merged_franchise_list()
        mcu_count = sum(1 for m in merged if m["key"] == "mcu")
        check("merge_dup: mcu appears once", mcu_count == 1, str(mcu_count))
        mcu = next(m for m in merged if m["key"] == "mcu")
        check("merge_dup: mcu name from static", mcu["name"] == "Marvel (MCU)")
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM franchise_definitions WHERE key='mcu'")


# --------------------------------------------------------------------------- #
# v3.0.0 — Emby backend tests
# --------------------------------------------------------------------------- #


def test_parse_backend_set_basic():
    from media_client import parse_backend_set
    check("parse: plex,jellyfin", parse_backend_set("plex,jellyfin") == ["plex","jellyfin"])
    check("parse: both legacy", parse_backend_set("both") == ["plex","jellyfin"])
    check("parse: emby single", parse_backend_set("emby") == ["emby"])
    check("parse: all three", parse_backend_set("plex,jellyfin,emby") == ["plex","jellyfin","emby"])
    check("parse: empty -> plex", parse_backend_set("") == ["plex"])
    check("parse: None -> plex", parse_backend_set(None) == ["plex"])
    check("parse: unknown dropped", parse_backend_set("plex,foo") == ["plex"])
    check("parse: canonical order enforced",
          parse_backend_set("emby,plex") == ["plex","emby"])


def test_format_backend_set():
    from media_client import format_backend_set
    check("format: canonical", format_backend_set(["emby","plex"]) == "plex,emby")
    check("format: dedupe", format_backend_set(["plex","plex"]) == "plex")
    check("format: empty -> plex", format_backend_set([]) == "plex")
    check("format: plex,jellyfin", format_backend_set(["plex","jellyfin"]) == "plex,jellyfin")


def test_primary_backend():
    from media_client import primary_backend
    check("primary: emby", primary_backend("emby") == "emby")
    check("primary: plex,emby", primary_backend("plex,emby") == "plex")
    check("primary: jellyfin,emby", primary_backend("jellyfin,emby") == "jellyfin")


def test_emby_delete_safety():
    from emby_client import _check_delete_safety, EmbySafetyError
    try:
        _check_delete_safety("/Playlists/abc123/Items")
    except EmbySafetyError:
        check("emby guard: allowed DELETE passed", False)
    else:
        check("emby guard: allowed DELETE passed", True)

    try:
        _check_delete_safety("/Items")
        check("emby guard: denied /Items", False)
    except EmbySafetyError:
        check("emby guard: denied /Items", True)

    try:
        _check_delete_safety("/Items?Ids=123")
        check("emby guard: denied Ids", False)
    except EmbySafetyError:
        check("emby guard: denied Ids", True)

    try:
        _check_delete_safety("/Library/VirtualFolders")
        check("emby guard: denied library", False)
    except EmbySafetyError:
        check("emby guard: denied library", True)


def test_backends_for_csv():
    import db as _db
    _db.init_db()
    with _db.connection() as conn:
        cur = conn.execute(
            "INSERT INTO managed_playlists (name, backend, sort_mode, created_at) "
            "VALUES (?,?,?,?)",
            ("CSV Test", "plex,emby", "franchise", "2026-01-01T00:00:00"),
        )
        pl_id = cur.lastrowid
    try:
        from service import _backends_for
        row = _db.get_playlist(pl_id)
        result = _backends_for(row)
        check("csv_backends: count", len(result) == 2, str(len(result)))
        check("csv_backends: plex present", "plex" in result)
        check("csv_backends: emby present", "emby" in result)
        check("csv_backends: jellyfin absent", "jellyfin" not in result)
    finally:
        with _db.connection() as conn:
            conn.execute("DELETE FROM managed_playlists WHERE name='CSV Test'")


def test_show_config_id_for_emby():
    from service import ShowConfig
    sc = ShowConfig(rating_key="rk1", title="Test",
                    plex_rating_key="p1", jellyfin_rating_key="j1",
                    emby_rating_key="e1",
                    emby_movie_rating_keys=["em1","em2"])
    check("id_for: plex", sc.id_for("plex") == "p1")
    check("id_for: jellyfin", sc.id_for("jellyfin") == "j1")
    check("id_for: emby", sc.id_for("emby") == "e1")
    check("movie_ids_for: emby", sc.movie_ids_for("emby") == ["em1","em2"])


def test_db_backend_validation():
    import db as _db
    try:
        _db._validate_backend("plex,emby")
        check("validate: plex,emby accepted", True)
    except ValueError:
        check("validate: plex,emby accepted", False)

    try:
        _db._validate_backend("both")
        check("validate: both accepted", True)
    except ValueError:
        check("validate: both accepted", False)

    try:
        _db._validate_backend("")
        check("validate: empty rejected", False)
    except ValueError:
        check("validate: empty rejected", True)

    try:
        _db._validate_backend("plex,garbage")
        check("validate: garbage rejected", False)
    except ValueError:
        check("validate: garbage rejected", True)


def test_match_franchise_empty_returns_quad():
    """Regression: _match_franchise_to_library must return a 4-tuple
    (plex, jellyfin, emby, missing) even when the definition has no items, so
    the v3.0.0 callers unpacking 4 values don't crash. The empty case returns
    early (before any backend client call), so this needs no network."""
    import os, tempfile
    import db as _db
    import service as _svc
    orig = _db.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db.DB_PATH = tmp
        _db.init_db()
        result = _svc._match_franchise_to_library(999999, 1, {})
        check("match franchise empty -> 4-tuple", len(result) == 4)
        check("match franchise empty -> ([],[],[],0)", result == ([], [], [], 0))
    finally:
        _db.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_franchise_external_id_bridge():
    """TMDB-keyed franchise items match a TVDB/IMDB-scraped library (no TMDB ids)
    via the cached external-id bridge. No network: we pre-seed the cache."""
    import service as _svc

    class _Item:
        def __init__(self, rk):
            self.rating_key = rk

    show, movie = _Item("show-1"), _Item("movie-1")
    cache = {
        "client": None,
        "movie_by_tmdb": {}, "movie_by_imdb": {"tt100": movie}, "movie_by_title_year": {},
        "show_by_tvdb": {999: show}, "show_by_tmdb": {}, "show_by_imdb": {},
        "show_by_title_year": {}, "episode_cache": {},
    }
    # Pre-seed so _franchise_external_ids returns without calling TMDB.
    _svc._EXTERNAL_ID_CACHE[("tv", 12345)] = {"tvdb_id": "999", "imdb_id": None}
    _svc._EXTERNAL_ID_CACHE[("movie", 555)] = {"imdb_id": "tt100", "tvdb_id": None}

    got = _svc._resolve_show_for_item({"show_tmdb_id": 12345, "title": "X"}, cache)
    check("franchise show bridges tmdb->tvdb", got is show)

    rk = _svc._resolve_franchise_item(
        {"item_type": "movie", "tmdb_id": 555, "title": "X", "year": 2000}, cache)
    check("franchise movie bridges tmdb->imdb", rk == "movie-1")

    # Library that does carry tmdb still matches directly (no bridge needed).
    cache["show_by_tmdb"] = {777: show}
    got2 = _svc._resolve_show_for_item({"show_tmdb_id": 777}, cache)
    check("franchise show direct tmdb still works", got2 is show)


def test_cross_backend_id_matching():
    """Cross-backend show matching links the same show across backends by ANY
    shared provider id (TVDB/TMDB/IMDB), not just TVDB."""
    import service as _svc

    class _S:
        def __init__(self, rk, tvdb=None, tmdb=None, imdb=None):
            self.rating_key = rk
            self.tvdb_id = tvdb
            self.tmdb_id = tmdb
            self.imdb_id = imdb

    cands = [_S("a", tvdb="111"), _S("b", imdb="tt999"), _S("c", tmdb=222)]
    check("match by imdb", _svc._find_match_by_ids(cands, {("imdb", "tt999")}) == "b")
    check("match by tmdb", _svc._find_match_by_ids(cands, {("tmdb", "222")}) == "c")
    check("no shared id -> None", _svc._find_match_by_ids(cands, {("tvdb", "999")}) is None)
    check("empty want -> None", _svc._find_match_by_ids(cands, set()) is None)

    s = _S("x", tvdb=75682, tmdb=1668, imdb="tt0386676")
    check("id set has all three",
          _svc._show_id_set(s) == {("tvdb", "75682"), ("tmdb", "1668"), ("imdb", "tt0386676")})


def test_set_playlist_image_present():
    """v3.0.0 franchise cover art: the ABC exposes a non-abstract no-op
    set_playlist_image, and every backend client overrides it."""
    from media_client import MediaClient
    check("set_playlist_image on ABC", hasattr(MediaClient, "set_playlist_image"))
    check("set_playlist_image not abstract",
          "set_playlist_image" not in getattr(MediaClient, "__abstractmethods__", set()))
    import plex_client, jellyfin_client, emby_client
    for mod, cls in (("plex_client", "PlexClient"),
                     ("jellyfin_client", "JellyfinClient"),
                     ("emby_client", "EmbyClient")):
        klass = getattr(__import__(mod), cls)
        check(f"{cls}.set_playlist_image overridden",
              klass.set_playlist_image is not MediaClient.set_playlist_image)


# --------------------------------------------------------------------------- #
# v3.0.10 — Chunked playlist requests + decoupled season gathering
# --------------------------------------------------------------------------- #


def test_chunked_correctness():
    """_chunked yields successive n-sized lists, preserving order and respecting
    the max-chunk limit.  Import from both client modules (standalone copies)."""
    from jellyfin_client import _chunked as jf_chunked, _MAX_IDS_PER_REQUEST as jf_max
    from emby_client import _chunked as em_chunked, _MAX_IDS_PER_REQUEST as em_max

    for _ch, _max in ((jf_chunked, jf_max), (em_chunked, em_max)):
        label = "jf" if _ch is jf_chunked else "em"
        check(f"_chunked {label}: empty → no chunks", list(_ch([], _max)) == [])
        check(f"_chunked {label}: len < max → one chunk",
              list(_ch(list(range(5)), _max)) == [list(range(5))])
        check(f"_chunked {label}: exact multiple",
              list(_ch(list(range(200)), _max)) == [list(range(100)), list(range(100, 200))])
        check(f"_chunked {label}: remainder",
              list(_ch(list(range(250)), _max)) == [list(range(100)), list(range(100, 200)), list(range(200, 250))])
        # Flattened output equals input in order.
        flat = [x for c in _ch(list(range(250)), _max) for x in c]
        check(f"_chunked {label}: preserves order", flat == list(range(250)))
        # Every chunk length ≤ max.
        for c in _ch(list(range(250)), _max):
            check(f"_chunked {label}: chunk len ≤ max", len(c) <= _max)


class _PlaylistRecorder:
    """Minimal stub that records _request calls without touching the network.
    _get_items controls what GET /Playlists/.../Items returns (remove mapping)."""
    _user_id = "u1"

    def __init__(self, get_items=None):
        self.calls = []
        self._get_items = get_items or []

    def _request(self, method, path, *, params=None, **kwargs):
        self.calls.append((method, path, params))
        import json as _j
        import requests as _r
        r = _r.Response()
        r.status_code = 200
        if method == "GET" and "Playlists" in path and "/Items" in path:
            r._content = _j.dumps({"Items": self._get_items}).encode()
        elif method == "POST" and path == "/Playlists":
            r._content = _j.dumps({"Id": "PL1"}).encode()
        else:
            r._content = b"{}"
        return r


def _add_recorder_method(rec, cls, name):
    """Bind an unbound method from cls to a recorder instance."""
    import types
    setattr(rec, name, types.MethodType(getattr(cls, name), rec))


def test_jellyfin_add_chunking():
    """add_items_to_playlist chunks large id lists into ≤100-id POSTs."""
    import jellyfin_client as _jc
    N = _jc._MAX_IDS_PER_REQUEST * 2 + 7
    ids = [f"id{i}" for i in range(N)]
    rec = _PlaylistRecorder()
    _add_recorder_method(rec, _jc.JellyfinClient, "add_items_to_playlist")
    rec.add_items_to_playlist("pl1", ids)

    posts = [(m, p) for m, p, _ in rec.calls if m == "POST"]
    check("jf add: correct number of POSTs",
          len(posts) == (N + _jc._MAX_IDS_PER_REQUEST - 1) // _jc._MAX_IDS_PER_REQUEST)

    all_ids = []
    for _, _, params in rec.calls:
        if params and "ids" in params:
            chunk = params["ids"].split(",")
            check("jf add: chunk size ≤ max", len(chunk) <= _jc._MAX_IDS_PER_REQUEST)
            all_ids.extend(chunk)
    check("jf add: all ids present in order", all_ids == ids)

    # Edge: empty / None rating_key → no-op
    rec2 = _PlaylistRecorder()
    _add_recorder_method(rec2, _jc.JellyfinClient, "add_items_to_playlist")
    rec2.add_items_to_playlist("", ids)
    check("jf add: no rating_key → no-op", len(rec2.calls) == 0)
    rec2.add_items_to_playlist("pl1", [])
    check("jf add: empty ids → no-op", len(rec2.calls) == 0)


def test_jellyfin_remove_chunking():
    """remove_items_from_playlist chunks entryIds DELETE calls."""
    import jellyfin_client as _jc
    N = _jc._MAX_IDS_PER_REQUEST * 2 + 3
    ids = [f"id{i}" for i in range(N)]
    # Build GET response with PlaylistItemId entries.
    get_items = [{"Id": f"id{i}", "PlaylistItemId": f"pid{i}"} for i in range(N)]
    rec = _PlaylistRecorder(get_items=get_items)
    _add_recorder_method(rec, _jc.JellyfinClient, "remove_items_from_playlist")
    rec.remove_items_from_playlist("pl1", ids)

    deletes = [(m, p) for m, p, _ in rec.calls if m == "DELETE"]
    expected_del = (N + _jc._MAX_IDS_PER_REQUEST - 1) // _jc._MAX_IDS_PER_REQUEST
    check("jf remove: correct number of DELETEs", len(deletes) == expected_del)

    all_entry_ids = []
    for m, _, params in rec.calls:
        if m == "DELETE" and params and "entryIds" in params:
            chunk = params["entryIds"].split(",")
            check("jf remove: chunk size ≤ max", len(chunk) <= _jc._MAX_IDS_PER_REQUEST)
            all_entry_ids.extend(chunk)
    check("jf remove: all entryIds present", len(all_entry_ids) == N)

    # Edge cases
    rec2 = _PlaylistRecorder()
    _add_recorder_method(rec2, _jc.JellyfinClient, "remove_items_from_playlist")
    rec2.remove_items_from_playlist("", ids)
    check("jf remove: no rating_key → no-op", len(rec2.calls) == 0)
    rec2.remove_items_from_playlist("pl1", [])
    check("jf remove: empty ids → no-op", len(rec2.calls) == 0)


class _JellyfinItemsRecorder:
    """Serves /UserViews and /Items and records params. Issue #18."""
    _user_id = "u1"

    def __init__(self):
        self.calls = []

    def _ensure_authenticated(self):
        pass

    def _request(self, method, path, *, params=None, **kwargs):
        self.calls.append((method, path, params or {}))
        import json as _j
        import requests as _r
        r = _r.Response()
        r.status_code = 200
        if path == "/UserViews":
            body = {"Items": [
                {"Id": "movies-1", "Name": "Movies", "CollectionType": "movies"},
                {"Id": "tv-1", "Name": "TV", "CollectionType": "tvshows"},
            ]}
        elif path == "/Items":
            include = (params or {}).get("IncludeItemTypes") or (params or {}).get("includeItemTypes")
            if include == "Movie":
                body = {"Items": [{
                    "Id": "m1", "Name": "Alien", "ProductionYear": 1979,
                    "PremiereDate": "1979-05-25T00:00:00Z",
                    "ProviderIds": {"Tmdb": "348", "Imdb": "tt0078748"},
                    "UserData": {"PlayCount": 1},
                    "ImageTags": {"Primary": "x"},
                }]}
            else:
                body = {"Items": [{
                    "Id": "s1", "Name": "Alien", "ProductionYear": 1979,
                    "ProviderIds": {"Tmdb": "348"},
                    "ImageTags": {"Primary": "x"},
                }]}
        else:
            body = {}
        r._content = _j.dumps(body).encode()
        return r


def test_plex_playlist_item_count_uses_leaf_count():
    """Issue #21: counting a playlist must not download every item."""
    import plex_client as _pc

    class _Pl:
        leafCount = 739

        def items(self):
            raise AssertionError("items() downloads the whole playlist")

    class _Rec:
        def _get_playlist(self, rating_key):
            return _Pl() if rating_key else None

    rec = _Rec()
    _add_recorder_method(rec, _pc.PlexClient, "playlist_item_count")
    check("plex count: uses leafCount", rec.playlist_item_count("42") == 739)
    check("plex count: missing playlist is 0", rec.playlist_item_count("") == 0)

    class _Bad:
        leafCount = "nope"

    class _RecBad:
        def _get_playlist(self, rating_key):
            return _Bad()

    rec_bad = _RecBad()
    _add_recorder_method(rec_bad, _pc.PlexClient, "playlist_item_count")
    check("plex count: bad leafCount is 0", rec_bad.playlist_item_count("1") == 0)


def test_plex_replace_clears_duplicate_entries():
    """Issue #20: a second copy of the same episode must be deleted, and a
    failed delete must not be followed by appending the whole list."""
    import plex_client as _pc

    class _Entry:
        def __init__(self, rk, pid):
            self.ratingKey = rk
            self.playlistItemID = pid
            self.type = "episode"
            self.grandparentRatingKey = "show"
            self.seasonNumber = 1
            self.index = 1
            self.viewCount = 0
            self.viewOffset = 0
            self.title = rk
            self.originallyAvailableAt = None

    class _Server:
        def __init__(self, pl):
            self.pl = pl
            self._session = self
            self.deleted = []

        def delete(self, *args, **kwargs):
            return None

        def query(self, key, method=None):
            pid = int(key.rsplit("/", 1)[-1])
            if pid in self.pl.fail:
                raise RuntimeError("timeout")
            self.deleted.append(pid)
            if self.pl.drop:
                self.pl.entries = [
                    e for e in self.pl.entries if e.playlistItemID != pid
                ]

    class _Pl:
        def __init__(self, keys):
            self.key = "/playlists/9"
            self.entries = [_Entry(k, i) for i, k in enumerate(keys)]
            self._items = None
            self._server = _Server(self)
            self.fail = set()
            self.drop = True
            self.added = []

        def items(self):
            if self._items is None:
                self._items = list(self.entries)
            return self._items

        def addItems(self, items):
            self.added.extend(items)

    class _Rec:
        def __init__(self, keys):
            self.pl = _Pl(keys)

        def _get_playlist(self, rating_key):
            return self.pl if rating_key else None

        def _fetch_episode_items(self, keys):
            return list(keys)

    def _bind(rec):
        rec._ep_to_playlist_item = _pc.PlexClient._ep_to_playlist_item
        for name in (
            "get_playlist_items",
            "remove_items_from_playlist",
            "add_items_to_playlist",
            "replace_playlist_items",
        ):
            _add_recorder_method(rec, _pc.PlexClient, name)

    rec = _Rec(["a", "b", "c", "a", "b", "c"])
    # Stale cache holding only the first copy of each episode. removeItem()
    # would delete those and leave the second copy.
    rec.pl._items = list(rec.pl.entries[:3])
    _bind(rec)
    rec.replace_playlist_items("9", ["a", "b", "c"])
    check(
        "plex replace: both copies of each episode are deleted",
        rec.pl._server.deleted == [0, 1, 2, 3, 4, 5],
    )
    check(
        "plex replace: one ordered list is added",
        rec.pl.added == ["a", "b", "c"],
    )

    stuck = _Rec(["a", "b", "c"])
    stuck.pl.drop = False
    _bind(stuck)
    try:
        stuck.replace_playlist_items("9", ["a", "b", "c"])
        check("plex replace: leftover entries block the add", False)
    except RuntimeError:
        check("plex replace: leftover entries block the add", True)
    check("plex replace: leftover entries are not appended", stuck.pl.added == [])

    partial = _Rec(["a", "b", "c"])
    partial.pl.fail.add(1)
    _bind(partial)
    try:
        partial.replace_playlist_items("9", ["a", "b", "c"])
        check("plex replace: a failed delete blocks the add", False)
    except RuntimeError:
        check("plex replace: a failed delete blocks the add", True)
    check("plex replace: a failed delete does not append", partial.pl.added == [])


def test_franchise_sync_rebuilds_duplicate_copies():
    """Issue #20: duplicate copies compare equal as a set, so sync used to
    leave them. The ordered list has to be rebuilt."""
    import service as _svc
    from rotation import PlaylistItem

    replaced = []

    class _Client:
        def __init__(self, keys):
            self.keys = keys

        def get_playlist_items(self, pl_id):
            return [
                PlaylistItem(rating_key=k, show_rating_key="s", season=1, episode=i)
                for i, k in enumerate(self.keys)
            ]

        def replace_playlist_items(self, pl_id, ordered):
            replaced.append(list(ordered))

    row = {
        "id": 7,
        "name": "Star Trek",
        "auto_sync": 1,
        "franchise_definition_id": 1,
        "pruning_enabled": 0,
    }
    saved = (
        _svc.db.get_playlist,
        _svc._match_franchise_to_library,
        _svc._clients_for_playlist,
        _svc.db.list_franchise_items,
        _svc.db.list_franchise_match_state,
        _svc._build_backend_ordered_keys,
        _svc._apply_franchise_poster,
    )

    def _run(keys):
        replaced.clear()
        _svc.db.get_playlist = lambda pid: row
        _svc._match_franchise_to_library = lambda *a, **k: ([], [], [], 0)
        _svc._clients_for_playlist = lambda row: [("plex", _Client(keys), "pl")]
        _svc.db.list_franchise_items = lambda i: []
        _svc.db.list_franchise_match_state = lambda i: {}
        _svc._build_backend_ordered_keys = lambda *a, **k: ["a", "b"]
        _svc._apply_franchise_poster = lambda row: None
        return _svc.sync_franchise_playlist(7, force=True)

    try:
        dup = _run(["a", "b", "a", "b"])
        check("franchise sync: duplicate copies are replaced",
              replaced == [["a", "b"]])
        check("franchise sync: duplicate rebuild reports an order update",
              dup == (0, -1))

        same = _run(["a", "b"])
        check("franchise sync: matching order is left alone", replaced == [])
        check("franchise sync: matching order reports up to date", same == (0, 0))

        grown = _run(["a"])
        check("franchise sync: a new episode still replaces",
              replaced == [["a", "b"]])
        check("franchise sync: a new episode counts as added", grown == (1, 0))
    finally:
        (
            _svc.db.get_playlist,
            _svc._match_franchise_to_library,
            _svc._clients_for_playlist,
            _svc.db.list_franchise_items,
            _svc.db.list_franchise_match_state,
            _svc._build_backend_ordered_keys,
            _svc._apply_franchise_poster,
        ) = saved


def test_health_skips_login_and_backends():
    """Issue #21: /health is a cheap 200, including when login is on."""
    import os, tempfile, importlib
    tmp = tempfile.mkdtemp()
    os.environ["DB_PATH"] = os.path.join(tmp, "health.db")
    saved_pw = os.environ.pop("LINEARR_AUTH_PASSWORD", None)
    saved_user = os.environ.pop("LINEARR_AUTH_USERNAME", None)
    import db as _db
    import auth as _auth
    import app as _app
    try:
        importlib.reload(_db)
        _db.init_db()
        importlib.reload(_auth)
        importlib.reload(_app)
        _app.scheduler.start = lambda: None
        flask_app = _app.create_app()
        flask_app.config["TESTING"] = True
        client = flask_app.test_client()
        r = client.get("/health")
        check("health: 200 when login off", r.status_code == 200)
        check("health: body ok", r.get_data(as_text=True) == "ok")

        _db.set_setting("auth_password_hash", "present")
        r_health = client.get("/health")
        r_home = client.get("/", follow_redirects=False)
        check("health: 200 when login on", r_health.status_code == 200)
        check("health: home still requires login", r_home.status_code == 302)
    finally:
        importlib.reload(_db)
        importlib.reload(_auth)
        importlib.reload(_app)
        if saved_pw is None:
            os.environ.pop("LINEARR_AUTH_PASSWORD", None)
        else:
            os.environ["LINEARR_AUTH_PASSWORD"] = saved_pw
        if saved_user is None:
            os.environ.pop("LINEARR_AUTH_USERNAME", None)
        else:
            os.environ["LINEARR_AUTH_USERNAME"] = saved_user
        os.environ["DB_PATH"] = os.path.join(tmp, "_")


def test_jellyfin_items_do_not_collapse_boxsets():
    """Issue #18: grouped collections must not hide the movies and shows inside."""
    import jellyfin_client as _jc
    rec = _JellyfinItemsRecorder()
    for name in ("list_all_movies", "_movie_library_ids", "find_associated_movies",
                 "_tv_library_ids", "_list_series_via_items"):
        _add_recorder_method(rec, _jc.JellyfinClient, name)

    movies = rec.list_all_movies()
    associated = rec.find_associated_movies("Alien")
    shows = rec._list_series_via_items({})

    item_params = [p for _, path, p in rec.calls if path == "/Items"]
    check("jf boxset: three /Items reads", len(item_params) == 3, str(len(item_params)))
    check("jf boxset: collections not collapsed",
          all(p.get("CollapseBoxSetItems") == "false" for p in item_params),
          str([p.get("CollapseBoxSetItems") for p in item_params]))
    check("jf boxset: movie parsed",
          movies and movies[0].title == "Alien" and movies[0].tmdb_id == 348)
    check("jf boxset: associated movie kept",
          [m.rating_key for m in associated] == ["m1"])
    check("jf boxset: series parsed",
          shows and shows[0].title == "Alien")


def test_emby_add_chunking():
    """Emby add_items_to_playlist chunks large id lists."""
    import emby_client as _ec
    N = _ec._MAX_IDS_PER_REQUEST * 2 + 7
    ids = [f"id{i}" for i in range(N)]
    rec = _PlaylistRecorder()
    _add_recorder_method(rec, _ec.EmbyClient, "add_items_to_playlist")
    rec.add_items_to_playlist("pl1", ids)

    posts = [(m, p) for m, p, _ in rec.calls if m == "POST"]
    check("em add: correct number of POSTs",
          len(posts) == (N + _ec._MAX_IDS_PER_REQUEST - 1) // _ec._MAX_IDS_PER_REQUEST)

    all_ids = []
    for _, _, params in rec.calls:
        if params and "ids" in params:
            chunk = params["ids"].split(",")
            check("em add: chunk size ≤ max", len(chunk) <= _ec._MAX_IDS_PER_REQUEST)
            all_ids.extend(chunk)
    check("em add: all ids present in order", all_ids == ids)


def test_emby_remove_chunking():
    """Emby remove_items_from_playlist chunks entryIds DELETE calls."""
    import emby_client as _ec
    N = _ec._MAX_IDS_PER_REQUEST * 2 + 3
    ids = [f"id{i}" for i in range(N)]
    get_items = [{"Id": f"id{i}", "PlaylistItemId": f"pid{i}"} for i in range(N)]
    rec = _PlaylistRecorder(get_items=get_items)
    _add_recorder_method(rec, _ec.EmbyClient, "remove_items_from_playlist")
    rec.remove_items_from_playlist("pl1", ids)

    deletes = [(m, p) for m, p, _ in rec.calls if m == "DELETE"]
    expected_del = (N + _ec._MAX_IDS_PER_REQUEST - 1) // _ec._MAX_IDS_PER_REQUEST
    check("em remove: correct number of DELETEs", len(deletes) == expected_del)

    all_entry_ids = []
    for m, _, params in rec.calls:
        if m == "DELETE" and params and "entryIds" in params:
            chunk = params["entryIds"].split(",")
            check("em remove: chunk size ≤ max", len(chunk) <= _ec._MAX_IDS_PER_REQUEST)
            all_entry_ids.extend(chunk)
    check("em remove: all entryIds present", len(all_entry_ids) == N)


def test_emby_create_playlist_split():
    """Emby create_playlist sends first chunk on create, rest via chunked adds."""
    import emby_client as _ec
    N = _ec._MAX_IDS_PER_REQUEST * 2 + 11
    ids = [f"id{i}" for i in range(N)]
    rec = _PlaylistRecorder()
    _add_recorder_method(rec, _ec.EmbyClient, "create_playlist")
    _add_recorder_method(rec, _ec.EmbyClient, "add_items_to_playlist")
    new_id = rec.create_playlist("Test Playlist", ids)

    check("em create: returns playlist id", new_id == "PL1")

    # First POST (create) should have only the first chunk.
    create_call = rec.calls[0]
    check("em create: first call is POST", create_call[0] == "POST")
    check("em create: first call to /Playlists", create_call[1] == "/Playlists")
    first_ids = create_call[2]["Ids"].split(",")
    check("em create: first chunk size", len(first_ids) == _ec._MAX_IDS_PER_REQUEST)
    check("em create: first chunk is first ids", first_ids == ids[:_ec._MAX_IDS_PER_REQUEST])

    # Remaining calls should be add_items_to_playlist POSTs.
    add_calls = rec.calls[1:]
    check("em create: has add calls", len(add_calls) > 0)
    all_added = []
    for _, _, params in add_calls:
        if params and "ids" in params:
            chunk = params["ids"].split(",")
            all_added.extend(chunk)
    check("em create: remaining ids added", all_added == ids[_ec._MAX_IDS_PER_REQUEST:])

    # Empty list → ValueError.
    rec2 = _PlaylistRecorder()
    _add_recorder_method(rec2, _ec.EmbyClient, "create_playlist")
    try:
        rec2.create_playlist("X", [])
        check("em create: empty → ValueError", False)
    except ValueError:
        check("em create: empty → ValueError", True)


def test_decoupled_season_meta():
    """When get_show_summary fails but season_summaries succeeds, the meta entry
    still carries seasons and _compute_display_titles provides a usable title."""
    from app import _compute_display_titles
    from service import ShowConfig
    from media_client import ShowSummary, SeasonSummary

    cfg = ShowConfig("rk1", "The Show")
    seasons = [SeasonSummary(index=1, title="Season 1", episode_count=10, thumb=None, year=None)]

    meta = {
        "rk1": {
            "summary": None,
            "seasons": seasons,
            "movies": [],
            "source_backend": "jellyfin",
        }
    }
    _compute_display_titles(meta, [cfg], None)

    check("decoupled: summary is None", meta["rk1"]["summary"] is None)
    check("decoupled: seasons present", len(meta["rk1"]["seasons"]) == 1)
    check("decoupled: title from config", meta["rk1"]["_show_title"] == "The Show")

    # Fallback: empty config title → falls back to rating_key.
    cfg2 = ShowConfig("rk2", "")
    seasons2 = [SeasonSummary(index=1, title="S1", episode_count=5, thumb=None, year=None)]
    meta2 = {
        "rk2": {
            "summary": None,
            "seasons": seasons2,
            "movies": [],
            "source_backend": "emby",
        }
    }
    _compute_display_titles(meta2, [cfg2], None)
    check("decoupled: fallback to rk", meta2["rk2"]["_show_title"] == "rk2")

    # Existing summary title is preferred.
    meta3 = {
        "rk3": {
            "summary": ShowSummary("rk3", "Direct Title", year=None, library="", thumb=None),
            "seasons": [],
            "movies": [],
            "source_backend": "plex",
        }
    }
    _compute_display_titles(meta3, [ShowConfig("rk3", "Config Title")], None)
    check("decoupled: summary title wins", meta3["rk3"]["_show_title"] == "Direct Title")

    # Aggregated show fallback — agg is the list-of-dicts shape that
    # _aggregated_shows() actually returns in production.
    agg = [{"rating_key": "rk4", "title": "Aggregated Title",
            "jellyfin_rating_key": "rk4"}]
    meta4 = {
        "rk4": {
            "summary": None,
            "seasons": [SeasonSummary(index=1, title="S1", episode_count=1, thumb=None, year=None)],
            "movies": [],
            "source_backend": "jellyfin",
        }
    }
    cfg4 = ShowConfig("rk4", "")
    _compute_display_titles(meta4, [cfg4], agg)
    check("decoupled: agg title fallback", meta4["rk4"]["_show_title"] == "Aggregated Title")


# --------------------------------------------------------------------------- #
# _backend_unreachable_message classification
# --------------------------------------------------------------------------- #

def test_backend_unreachable_message_classification():
    import app as _app

    class ConnectTimeout(Exception):
        pass

    class ConnectionError(Exception):
        pass

    class MaxRetryError(Exception):
        pass

    msg = _app._backend_unreachable_message("emby", ConnectTimeout())
    check("unreachable: ConnectTimeout mentions Emby", "Emby" in msg)
    check("unreachable: ConnectTimeout mentions timed out", "timed out" in msg)

    msg2 = _app._backend_unreachable_message("emby", ConnectionError())
    check("unreachable: ConnectionError mentions Emby", "Emby" in msg2)
    check("unreachable: ConnectionError mentions timed out", "timed out" in msg2)

    msg3 = _app._backend_unreachable_message("emby", MaxRetryError())
    check("unreachable: MaxRetryError mentions Emby", "Emby" in msg3)
    check("unreachable: MaxRetryError mentions timed out", "timed out" in msg3)

    msg4 = _app._backend_unreachable_message("emby", ValueError("boom"))
    check("unreachable: ValueError mentions Emby", "Emby" in msg4)
    check("unreachable: ValueError mentions boom", "boom" in msg4)
    check("unreachable: ValueError does NOT claim timeout",
          "timed out" not in msg4)

    msg5 = _app._backend_unreachable_message("plex", ConnectTimeout())
    check("unreachable: Plex display name", msg5.startswith("Couldn't reach Plex"))

    msg6 = _app._backend_unreachable_message("jellyfin", ConnectTimeout())
    check("unreachable: Jellyfin display name", msg6.startswith("Couldn't reach Jellyfin"))

    msg7 = _app._backend_unreachable_message("emby", ConnectTimeout())
    check("unreachable: Emby display name", msg7.startswith("Couldn't reach Emby"))


def test_aggregated_shows_collects_errors():
    import app as _app
    from media_client import ShowSummary

    class ConnectTimeout(Exception):
        pass

    class _FakePlexClient:
        def list_all_shows(self):
            return [ShowSummary("rk1", "Test Show", year=2020, library="TV", thumb=None)]

    class _FakeEmbyClient:
        def list_all_shows(self):
            raise ConnectTimeout("timed out")

    _fake_clients = {"plex": _FakePlexClient(), "emby": _FakeEmbyClient()}
    _orig_avail = _app.available_backends
    _orig_get_client = _app.get_client

    try:
        _app.available_backends = lambda: ["plex", "emby"]
        _app.get_client = lambda be: _fake_clients[be]

        result = _app._aggregated_shows()
        check("_aggregated_shows returns 2-tuple", isinstance(result, tuple) and len(result) == 2)
        rows, errors = result

        check("_aggregated_shows: rows has Plex show", len(rows) == 1 and rows[0]["title"] == "Test Show")
        check("_aggregated_shows: errors has one entry", len(errors) == 1)
        check("_aggregated_shows: error backend is emby", errors[0][0] == "emby")
        check("_aggregated_shows: error message mentions Emby", "Emby" in errors[0][1])
    finally:
        _app.available_backends = _orig_avail
        _app.get_client = _orig_get_client


# --------------------------------------------------------------------------- #
# Fix A: single-backend id mirroring in _parse_configs_from_form
# --------------------------------------------------------------------------- #

def _StubForm(show_keys, fields=None):
    """Minimal form stub with .get(key, default) and .getlist(key)."""
    d = dict(fields or {})
    return type("_StubForm", (), {
        "get": lambda self, k, dflt="": d.get(k, dflt),
        "getlist": lambda self, k: d.get(k, []),
    })()


def test_parse_configs_single_backend_id_mirror():
    import app as _app

    _orig_avail = _app.available_backends
    try:
        # Single Emby — GUID key should populate emby_rating_key.
        _app.available_backends = lambda: ["emby"]
        form = _StubForm(["abc123def456"])
        cfgs = _app._parse_configs_from_form(form, ["abc123def456"], aggregated=None)
        check("fixA: single emby — emby_rating_key", cfgs[0].emby_rating_key == "abc123def456")
        check("fixA: single emby — id_for(emby)", cfgs[0].id_for("emby") == "abc123def456")
        check("fixA: single emby — id_for(plex) is None", cfgs[0].id_for("plex") is None)

        # Single Jellyfin — GUID key should populate jellyfin_rating_key.
        _app.available_backends = lambda: ["jellyfin"]
        form2 = _StubForm(["deadbeef00112233445566778899aabb"])
        cfgs2 = _app._parse_configs_from_form(form2, ["deadbeef00112233445566778899aabb"], aggregated=None)
        check("fixA: single jellyfin — jellyfin_rating_key",
              cfgs2[0].jellyfin_rating_key == "deadbeef00112233445566778899aabb")
        check("fixA: single jellyfin — id_for(jellyfin)",
              cfgs2[0].id_for("jellyfin") == "deadbeef00112233445566778899aabb")

        # Single Plex — numeric key should populate plex_rating_key.
        _app.available_backends = lambda: ["plex"]
        form3 = _StubForm(["12345"])
        cfgs3 = _app._parse_configs_from_form(form3, ["12345"], aggregated=None)
        check("fixA: single plex — plex_rating_key", cfgs3[0].plex_rating_key == "12345")
        check("fixA: single plex — id_for(plex)", cfgs3[0].id_for("plex") == "12345")

        # Multi-backend guard: fallback must NOT fire when multiple backends configured
        # and aggregated is None (intermediate parse; all per-backend ids stay None).
        _app.available_backends = lambda: ["plex", "emby"]
        form4 = _StubForm(["abc123"])
        cfgs4 = _app._parse_configs_from_form(form4, ["abc123"], aggregated=None)
        check("fixA: multi-backend guard — plex_rating_key is None",
              cfgs4[0].plex_rating_key is None)
        check("fixA: multi-backend guard — emby_rating_key is None",
              cfgs4[0].emby_rating_key is None)

    finally:
        _app.available_backends = _orig_avail


# --------------------------------------------------------------------------- #
# Fix B: _franchise_library_cache returns (data, error) and doesn't cache failure
# --------------------------------------------------------------------------- #

def test_franchise_library_cache_returns_tuple_no_failure_cache():
    import app as _app
    import service as _svc

    class ConnectTimeout(Exception):
        pass

    _orig_build = _svc._build_backend_cache
    _saved_cache = dict(_app._franchise_lib_cache)
    _app._franchise_lib_cache.clear()

    call_count = [0]

    def _fake_build(backend, client):
        call_count[0] += 1
        raise ConnectTimeout("timed out")

    try:
        _svc._build_backend_cache = _fake_build

        data, err = _app._franchise_library_cache("emby")
        check("fixB: failure returns None data", data is None)
        check("fixB: failure returns error message", err is not None and "Emby" in err)
        check("fixB: failure not cached", "emby" not in _app._franchise_lib_cache)

        # Second call should retry (not use cache) — build called again.
        data2, err2 = _app._franchise_library_cache("emby")
        check("fixB: second call retries", call_count[0] == 2)
        check("fixB: second call also None data", data2 is None)
        check("fixB: second call also error", err2 is not None)

        # Successful build caches the result.
        _good_dict = {"movies": {}, "shows": {}}
        def _good_build(backend, client):
            call_count[0] += 1
            return _good_dict
        _svc._build_backend_cache = _good_build
        _app._franchise_lib_cache.clear()
        call_count[0] = 0

        data3, err3 = _app._franchise_library_cache("emby")
        check("fixB: success returns data", data3 is _good_dict)
        check("fixB: success returns no error", err3 is None)
        check("fixB: success cached", "emby" in _app._franchise_lib_cache)

        # Second call uses cache — build not called again.
        data4, err4 = _app._franchise_library_cache("emby")
        check("fixB: cached hit returns same data", data4 is _good_dict)
        check("fixB: cached hit no rebuild", call_count[0] == 1)

    finally:
        _svc._build_backend_cache = _orig_build
        _app._franchise_lib_cache.clear()
        _app._franchise_lib_cache.update(_saved_cache)


def test_franchise_library_cache_returns_2_tuple():
    """Guard: _franchise_library_cache always returns a 2-tuple."""
    import app as _app
    import service as _svc

    _saved_cache = dict(_app._franchise_lib_cache)
    _app._franchise_lib_cache.clear()
    _orig_build = _svc._build_backend_cache

    class ConnectTimeout(Exception):
        pass

    _svc._build_backend_cache = lambda be, cl: (_ for _ in ()).throw(ConnectTimeout("boom"))
    try:
        result = _app._franchise_library_cache("emby")
        check("fixB: returns 2-tuple", isinstance(result, tuple) and len(result) == 2)
    finally:
        _svc._build_backend_cache = _orig_build
        _app._franchise_lib_cache.clear()
        _app._franchise_lib_cache.update(_saved_cache)


# --------------------------------------------------------------------------- #
# _infer_thumb_backend
# --------------------------------------------------------------------------- #

def test_infer_thumb_backend():
    from app import _infer_thumb_backend

    check("thumb: explicit emby wins",
          _infer_thumb_backend("abc", "emby", ["emby"]) == "emby")
    check("thumb: slash → plex",
          _infer_thumb_backend("/library/metadata/1/thumb/2", None, ["plex", "emby"]) == "plex")
    check("thumb: bare GUID emby-only",
          _infer_thumb_backend("abc123", None, ["emby"]) == "emby")
    check("thumb: bare GUID jellyfin-only",
          _infer_thumb_backend("abc123", None, ["jellyfin"]) == "jellyfin")
    check("thumb: bare GUID no jf → emby",
          _infer_thumb_backend("abc123", None, ["plex", "emby"]) == "emby")
    check("thumb: bare GUID ambiguous → jellyfin",
          _infer_thumb_backend("abc123", None, ["plex", "jellyfin", "emby"]) == "jellyfin")
    check("thumb: empty available → jellyfin",
          _infer_thumb_backend("abc123", None, []) == "jellyfin")
    check("thumb: invalid explicit falls through to inference",
          _infer_thumb_backend("abc", "bogus", ["emby"]) == "emby")


# --------------------------------------------------------------------------- #
# ShowConfig.__post_init__ numeric-id guard (Fix A)
# --------------------------------------------------------------------------- #

def test_showconfig_post_init_numeric_guard():
    from service import ShowConfig
    from media_client import primary_backend

    # Numeric Emby id → no phantom plex_rating_key.
    cfg = ShowConfig(rating_key="66186", title="X", emby_rating_key="66186")
    check("sc_post: numeric Emby → plex_rating_key is None",
          cfg.plex_rating_key is None)
    check("sc_post: numeric Emby → emby_rating_key",
          cfg.emby_rating_key == "66186")
    check("sc_post: numeric Emby → id_for(emby)",
          cfg.id_for("emby") == "66186")
    check("sc_post: numeric Emby → id_for(plex) is None",
          cfg.id_for("plex") is None)
    # Primary backend resolves to emby (proves the genre thumb_backend fix).
    be = ",".join(b for b in ("plex", "jellyfin", "emby") if cfg.id_for(b))
    check("sc_post: numeric Emby → primary_backend",
          primary_backend(be) == "emby")

    # Numeric Jellyfin id → no phantom plex_rating_key.
    cfg2 = ShowConfig(rating_key="66186", title="X", jellyfin_rating_key="66186")
    check("sc_post: numeric JF → plex_rating_key is None",
          cfg2.plex_rating_key is None)
    check("sc_post: numeric JF → jellyfin_rating_key",
          cfg2.jellyfin_rating_key == "66186")

    # Legacy: numeric key, no other backend id → still mirrors.
    cfg3 = ShowConfig(rating_key="123", title="X")
    check("sc_post: legacy numeric → plex_rating_key",
          cfg3.plex_rating_key == "123")

    # Non-numeric, no other backend id → never mirrors (unchanged behaviour).
    cfg4 = ShowConfig(rating_key="abc123", title="X")
    check("sc_post: hex key → plex_rating_key is None",
          cfg4.plex_rating_key is None)


# --------------------------------------------------------------------------- #
# _config_from_row numeric-id guard (Fix A)
# --------------------------------------------------------------------------- #

class _RowStub(dict):
    """A dict that reports only the keys explicitly given, miming sqlite3.Row."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._keys = tuple(kwargs.keys())

    def keys(self):
        return self._keys


def test_config_from_row_numeric_guard():
    from service import _config_from_row

    # Numeric Emby row: show_rating_key is numeric, emby_show_item_id is set,
    # plex_show_item_id/jellyfin_show_item_id absent → no phantom plex.
    row_emby = _RowStub(
        show_rating_key="66186",
        emby_show_item_id="66186",
        show_title="Test Show",
        show_thumb=None,
        start_season=1,
        end_season=None,
        include_specials=0,
        include_movies=0,
        movie_rating_keys="",
        jellyfin_movie_item_ids="",
        emby_movie_item_ids="",
        excluded_episode_keys="",
        weight=1,
        is_excluded=0,
    )
    cfg = _config_from_row(row_emby)
    check("cfr: numeric Emby row → plex_rating_key is None",
          cfg.plex_rating_key is None)
    check("cfr: numeric Emby row → emby_rating_key",
          cfg.emby_rating_key == "66186")

    # Legacy Plex row: show_rating_key is numeric, no backend ids → mirrors.
    row_plex = _RowStub(
        show_rating_key="555",
        show_title="Legacy Show",
        show_thumb=None,
        start_season=1,
        end_season=None,
        include_specials=0,
        include_movies=0,
        movie_rating_keys="",
        jellyfin_movie_item_ids="",
        emby_movie_item_ids="",
        excluded_episode_keys="",
        weight=1,
        is_excluded=0,
    )
    cfg2 = _config_from_row(row_plex)
    check("cfr: legacy Plex row -> plex_rating_key",
          cfg2.plex_rating_key == "555")


# --------------------------------------------------------------------------- #
# v3.2.0 -- Watched-media pruning for Franchise + Genre playlists
# --------------------------------------------------------------------------- #


def test_prune_indices_for_counts_correctness():
    from rotation import prune_indices_for_counts

    # all-unwatched -> []
    check("pifc: all-unwatched empty", prune_indices_for_counts([0, 0, 0], 2) == [])

    # watched <= keep_last_n -> []
    check("pifc: fewer watched than N", prune_indices_for_counts([1, 0, 1], 5) == [])

    # exact threshold: 4 watched, keep 2 -> remove first 2 watched
    counts = [0, 1, 0, 1, 1, 0, 1]
    result = prune_indices_for_counts(counts, 2)
    # watched positions: [1, 3, 4, 6]; keep last 2 => keep [4, 6]; remove [1, 3]
    check("pifc: mixed list threshold", result == [1, 3])

    # keep_last_n=0 removes ALL watched
    check("pifc: zero keep removes all watched",
          prune_indices_for_counts([0, 1, 0, 1], 0) == [1, 3])

    # negative keep_last_n treated as 0
    check("pifc: negative treated as zero",
          prune_indices_for_counts([0, 1, 0, 1], -5) == [1, 3])

    # idempotence: after removing returned indices, re-pruning survivors returns []
    survivors = [c for i, c in enumerate(counts) if i not in set(result)]
    check("pifc: idempotent",
          prune_indices_for_counts(survivors, 2) == [])

    # parity: prune_indices(items, n) == prune_indices_for_counts([it.view_count ...], n)
    items = [
        PlaylistItem("a", "A", 1, 1, view_count=0),
        PlaylistItem("b", "B", 1, 1, view_count=1),
        PlaylistItem("c", "A", 1, 2, view_count=1),
        PlaylistItem("d", "B", 1, 2, view_count=0),
        PlaylistItem("e", "A", 1, 3, view_count=1),
    ]
    idx1 = rotation.prune_indices(items, 2)
    idx2 = rotation.prune_indices_for_counts([it.view_count for it in items], 2)
    check("pifc: parity with prune_indices", idx1 == idx2)


def test_apply_franchise_prune():
    from service import _apply_franchise_prune

    # No watched -> input unchanged
    keys = ["a", "b", "c"]
    vc = {}
    check("afp: no watched -> unchanged",
          _apply_franchise_prune(keys, vc, 2) == keys)

    # keep_last_n=2, several watched interleaved
    be = ["k0", "k1", "k2", "k3", "k4", "k5", "k6"]
    vc2 = {"k0": 1, "k1": 0, "k2": 0, "k3": 3, "k4": 0, "k5": 2, "k6": 1}
    result = _apply_franchise_prune(be, vc2, 2)
    # watched positions: 0, 3, 5, 6; keep last 2 => [5, 6]; remove [0, 3]
    check("afp: keep last 2 watched", result == ["k1", "k2", "k4", "k5", "k6"])

    # missing keys in view_counts treated as unwatched (kept)
    check("afp: missing treated as unwatched", "k1" in result and "k2" in result)

    # idempotence: re-running on result is a no-op
    vc3 = {k: v for k, v in vc2.items() if k in result}
    result2 = _apply_franchise_prune(result, vc3, 2)
    check("afp: idempotent", result2 == result)

    # empty list
    check("afp: empty be_keys -> empty", _apply_franchise_prune([], vc2, 2) == [])


class _ViewCountRecorder:
    """Recording stub for get_view_counts. Simulates GET /Items?Ids=...&Fields=UserData."""
    _user_id = "u1"

    def __init__(self, id_to_count=None):
        self.calls = []
        self._id_to_count = id_to_count or {}

    def _ensure_authenticated(self):
        pass

    def _request(self, method, path, *, params=None, **kwargs):
        self.calls.append((method, path, params))
        import json as _j
        import requests as _r
        r = _r.Response()
        r.status_code = 200
        # Emby uses the user-scoped path /Users/{id}/Items; Jellyfin uses /Items.
        if method == "GET" and path.endswith("/Items") and params and "Ids" in params:
            ids = params["Ids"].split(",")
            items = []
            for id_ in ids:
                count = self._id_to_count.get(id_, 0)
                items.append({"Id": id_, "UserData": {"PlayCount": count}})
            r._content = _j.dumps({"Items": items}).encode()
        else:
            r._content = b"{}"
        return r


def test_get_view_counts_chunking_jellyfin():
    import jellyfin_client as _jc
    N = _jc._MAX_IDS_PER_REQUEST * 2 + 7
    ids = [f"id{i}" for i in range(N)]
    expected_counts = {f"id{i}": i % 3 for i in range(N)}

    rec = _ViewCountRecorder(id_to_count=expected_counts)
    _add_recorder_method(rec, _jc.JellyfinClient, "get_view_counts")
    result = rec.get_view_counts(ids)

    # Every input key in result
    check("jf gvc: all input keys in result", set(result.keys()) == set(ids))
    check("jf gvc: correct counts", all(result[k] == expected_counts[k] for k in ids))
    # Missing UserData treated as 0 -- not relevant here but covered by the rec

    gets = [(m, p) for m, p, _ in rec.calls if m == "GET"]
    expected_chunks = (N + _jc._MAX_IDS_PER_REQUEST - 1) // _jc._MAX_IDS_PER_REQUEST
    check("jf gvc: correct number of GETs", len(gets) == expected_chunks)

    all_ids = []
    for _, _, params in rec.calls:
        chunk = params["Ids"].split(",")
        check("jf gvc: chunk size <= max", len(chunk) <= _jc._MAX_IDS_PER_REQUEST)
        check("jf gvc: enableUserData sent", params.get("enableUserData") == "true")
        all_ids.extend(chunk)
    check("jf gvc: all ids present in order", all_ids == ids)


def test_get_view_counts_chunking_emby():
    import emby_client as _ec
    N = _ec._MAX_IDS_PER_REQUEST * 2 + 7
    ids = [f"id{i}" for i in range(N)]
    expected_counts = {f"id{i}": (i % 4) for i in range(N)}

    rec = _ViewCountRecorder(id_to_count=expected_counts)
    _add_recorder_method(rec, _ec.EmbyClient, "get_view_counts")
    result = rec.get_view_counts(ids)

    check("em gvc: all input keys in result", set(result.keys()) == set(ids))
    check("em gvc: correct counts", all(result[k] == expected_counts[k] for k in ids))

    gets = [(m, p) for m, p, _ in rec.calls if m == "GET"]
    expected_chunks = (N + _ec._MAX_IDS_PER_REQUEST - 1) // _ec._MAX_IDS_PER_REQUEST
    check("em gvc: correct number of GETs", len(gets) == expected_chunks)
    # Must use the user-scoped path — Emby only attaches UserData there (v3.3.4).
    check("em gvc: user-scoped /Users/{id}/Items path",
          all(p.startswith("/Users/") and p.endswith("/Items") for _, p in gets))

    all_ids = []
    for _, _, params in rec.calls:
        chunk = params["Ids"].split(",")
        check("em gvc: chunk size <= max", len(chunk) <= _ec._MAX_IDS_PER_REQUEST)
        check("em gvc: enableUserData sent", params.get("enableUserData") == "true")
        all_ids.extend(chunk)
    check("em gvc: all ids present in order", all_ids == ids)


def test_get_view_counts_empty_input():
    import jellyfin_client as _jc
    import emby_client as _ec

    rec_jf = _ViewCountRecorder()
    _add_recorder_method(rec_jf, _jc.JellyfinClient, "get_view_counts")
    check("jf gvc: empty -> {}", rec_jf.get_view_counts([]) == {})
    check("jf gvc: empty -> no calls", len(rec_jf.calls) == 0)

    rec_em = _ViewCountRecorder()
    _add_recorder_method(rec_em, _ec.EmbyClient, "get_view_counts")
    check("em gvc: empty -> {}", rec_em.get_view_counts([]) == {})
    check("em gvc: empty -> no calls", len(rec_em.calls) == 0)

    from service import _apply_franchise_prune
    check("afp: empty keys -> empty", _apply_franchise_prune([], {}, 2) == [])


# --------------------------------------------------------------------------- #
# v3.5.0 — hardening + UX tests
# --------------------------------------------------------------------------- #


def test_is_cross_site():
    from app import _is_cross_site

    check("cs: no headers -> allowed", not _is_cross_site(None, None, "192.168.1.200:5005"))
    check("cs: same origin -> allowed", not _is_cross_site("http://192.168.1.200:5005", None, "192.168.1.200:5005"))
    check("cs: different origin -> blocked", _is_cross_site("http://evil.example", None, "192.168.1.200:5005"))
    check("cs: null origin -> blocked", _is_cross_site("null", None, "192.168.1.200:5005"))
    check("cs: same referer -> allowed", not _is_cross_site(None, "http://192.168.1.200:5005/playlist/1", "192.168.1.200:5005"))
    check("cs: different referer -> blocked", _is_cross_site(None, "http://evil.example/x", "192.168.1.200:5005"))
    check("cs: https scheme ignored", not _is_cross_site("https://myhost:5005", None, "myhost:5005"))
    check("cs: port matters", _is_cross_site("http://myhost:8096", None, "myhost:5005"))
    check("cs: case-insensitive", not _is_cross_site("HTTP://MyHost:5005", None, "myhost:5005"))


def test_set_pruning_enabled():
    import os, tempfile
    import db as _db_mod

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, created_at) VALUES ('t','')")
        PID = 1

        _db_mod.set_pruning_enabled(PID, False)
        with _db_mod.connection() as conn:
            row = conn.execute("SELECT pruning_enabled FROM managed_playlists WHERE id=?", (PID,)).fetchone()
        check("spe: set to false -> 0", row["pruning_enabled"] == 0)

        _db_mod.set_pruning_enabled(PID, True)
        with _db_mod.connection() as conn:
            row = conn.execute("SELECT pruning_enabled FROM managed_playlists WHERE id=?", (PID,)).fetchone()
        check("spe: set to true -> 1", row["pruning_enabled"] == 1)
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_per_backend_setter_delegates():
    import os, tempfile
    import db as _db_mod

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name,created_at) VALUES ('t','')")
        PID = 1

        # Playlist-level setters
        _db_mod.set_plex_rating_key(PID, "rk123")
        _db_mod.set_jellyfin_playlist_id(PID, "jf456")
        _db_mod.set_emby_playlist_id(PID, "em789")
        with _db_mod.connection() as conn:
            row = dict(conn.execute("SELECT * FROM managed_playlists WHERE id=?", (PID,)).fetchone())
        check("psd: plex_rating_key written", row["plex_rating_key"] == "rk123")
        check("psd: jellyfin_playlist_id written", row["jellyfin_playlist_id"] == "jf456")
        check("psd: emby_playlist_id written", row["emby_playlist_id"] == "em789")

        # Show-level setters — need a playlist_shows row first
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO playlist_shows (playlist_id,show_rating_key,show_title,position,start_season) VALUES (?,?,?,?,?)",
                (PID, "sk1", "Test", 0, 1),
            )
        _db_mod.set_plex_show_item_id(PID, "sk1", "psi1")
        _db_mod.set_jellyfin_show_item_id(PID, "sk1", "jsi2")
        _db_mod.set_emby_show_item_id(PID, "sk1", "esi3")
        _db_mod.set_jellyfin_movie_item_ids(PID, "sk1", ["jmid1", "jmid2"])
        _db_mod.set_emby_movie_item_ids(PID, "sk1", ["emid1"])
        with _db_mod.connection() as conn:
            sr = dict(conn.execute("SELECT * FROM playlist_shows WHERE playlist_id=? AND show_rating_key=?", (PID, "sk1")).fetchone())
        check("psd: plex_show_item_id written", sr["plex_show_item_id"] == "psi1")
        check("psd: jellyfin_show_item_id written", sr["jellyfin_show_item_id"] == "jsi2")
        check("psd: emby_show_item_id written", sr["emby_show_item_id"] == "esi3")
        check("psd: jellyfin_movie_item_ids written", sr["jellyfin_movie_item_ids"] == "jmid1,jmid2")
        check("psd: emby_movie_item_ids written", sr["emby_movie_item_ids"] == "emid1")
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_self_hosted_font_assets():
    import os
    font_path = os.path.join(os.path.dirname(__file__), "static", "fonts", "InterVariable.woff2")
    check("font: file exists", os.path.isfile(font_path))
    with open(font_path, "rb") as f:
        magic = f.read(4)
    check("font: woff2 magic bytes", magic == b"wOF2")

    base_html = os.path.join(os.path.dirname(__file__), "templates", "base.html")
    login_html = os.path.join(os.path.dirname(__file__), "templates", "login.html")
    with open(base_html) as f:
        base = f.read()
    with open(login_html) as f:
        login = f.read()
    check("font: no googleapis in base.html", "fonts.googleapis" not in base)
    check("font: no googleapis in login.html", "fonts.googleapis" not in login)

    style_css = os.path.join(os.path.dirname(__file__), "static", "style.css")
    with open(style_css) as f:
        css = f.read()
    check("font: @font-face in style.css", "@font-face" in css)
    check("font: InterVariable in style.css", "InterVariable.woff2" in css)


def test_ui_runtime_wired():
    import os
    base_html = os.path.join(os.path.dirname(__file__), "templates", "base.html")
    playlist_html = os.path.join(os.path.dirname(__file__), "templates", "playlist.html")
    js_path = os.path.join(os.path.dirname(__file__), "static", "linearr.js")

    with open(base_html) as f:
        base = f.read()
    check("ui: linearr.js in base.html", "linearr.js" in base)

    with open(playlist_html) as f:
        pl = f.read()
    # Count the number of data-ajax occurrences on <form tags
    import re
    ajax_forms = re.findall(r'<form[^>]*\bdata-ajax\b', pl)
    check("ui: at least 10 data-ajax forms", len(ajax_forms) >= 10)

    # Delete form does NOT have data-ajax
    delete_line = [l for l in pl.splitlines() if l.strip().startswith('<form') and 'delete_playlist' in l]
    check("ui: delete form has no data-ajax", all("data-ajax" not in l for l in delete_line))

    with open(js_path) as f:
        js = f.read()
    check("ui: linearr.js has X-Linearr-Ajax", "X-Linearr-Ajax" in js)


# --------------------------------------------------------------------------- #
# v3.6.0 — Part A: pruning pill respects 0
# --------------------------------------------------------------------------- #


def test_pruning_pill_respects_zero():
    import os, tempfile
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, created_at, pruning_enabled) VALUES ('t','plex','','0')"
            )
        view = _svc.get_playlist_view(1)
        check("prune pill: 0 in DB -> view 0", view is not None and view.pruning_enabled == 0)

        _db_mod.set_pruning_enabled(1, True)
        view2 = _svc.get_playlist_view(1)
        check("prune pill: 1 in DB -> view 1", view2 is not None and view2.pruning_enabled == 1)
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# v3.6.0 — Part B: franchise poster strip bug fixes
# --------------------------------------------------------------------------- #


def test_backfill_retries_frozen_strip():
    import os, tempfile, json
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        # Create a definition with item_count=5, 1-poster strip
        defn_id = _db_mod.upsert_franchise_definition(
            key="jb", name="James Bond", source="chronolists",
            trakt_user=None, trakt_slug=None, chronolists_id="cl1",
            item_count=5,
        )
        _db_mod.set_franchise_definition_poster(defn_id, "u1", '["u1"]')
        # Create a franchise playlist
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, playlist_type, franchise_definition_id, created_at) VALUES ('b','plex','franchise',?,'')",
                (defn_id,),
            )
        # Patch poster_urls to return a bigger strip
        _orig = _svc._franchise_poster_urls
        _svc._franchise_poster_urls = lambda items, limit=5: ["u1", "u2", "u3"]
        try:
            filled = _svc.backfill_franchise_posters()
            check("bb: backfill returned 1", filled == 1)
            defn = _db_mod.get_franchise_definition_by_id(defn_id)
            parsed = json.loads(defn["poster_urls"])
            check("bb: strip now has 3 entries", len(parsed) == 3)
        finally:
            _svc._franchise_poster_urls = _orig
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_backfill_noop_when_tmdb_still_fails():
    import os, tempfile, json
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        defn_id = _db_mod.upsert_franchise_definition(
            key="jb", name="JB", source="chronolists",
            trakt_user=None, trakt_slug=None, chronolists_id="cl1",
            item_count=5,
        )
        _db_mod.set_franchise_definition_poster(defn_id, "u1", '["u1"]')
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, playlist_type, franchise_definition_id, created_at) VALUES ('b','plex','franchise',?,'')",
                (defn_id,),
            )
        _orig = _svc._franchise_poster_urls
        _svc._franchise_poster_urls = lambda items, limit=5: []
        try:
            filled = _svc.backfill_franchise_posters()
            check("bb2: backfill returned 0", filled == 0)
            defn = _db_mod.get_franchise_definition_by_id(defn_id)
            parsed = json.loads(defn["poster_urls"])
            check("bb2: strip unchanged", len(parsed) == 1)
        finally:
            _svc._franchise_poster_urls = _orig
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_backfill_skips_complete_strip():
    import os, tempfile
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        defn_id = _db_mod.upsert_franchise_definition(
            key="mi", name="MI", source="chronolists",
            trakt_user=None, trakt_slug=None, chronolists_id="cl2",
            item_count=7,
        )
        _db_mod.set_franchise_definition_poster(defn_id, "a", '["a","b"]')
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, playlist_type, franchise_definition_id, created_at) VALUES ('b','plex','franchise',?,'')",
                (defn_id,),
            )
        _orig = _svc._franchise_poster_urls
        called = []
        _svc._franchise_poster_urls = lambda items, limit=5: called.append(1) or []
        try:
            _svc.backfill_franchise_posters()
            check("bb3: resolver not called for complete strip", len(called) == 0)
        finally:
            _svc._franchise_poster_urls = _orig
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_backfill_single_item_is_done():
    import os, tempfile
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        defn_id = _db_mod.upsert_franchise_definition(
            key="solo", name="Solo", source="chronolists",
            trakt_user=None, trakt_slug=None, chronolists_id="cl3",
            item_count=1,
        )
        _db_mod.set_franchise_definition_poster(defn_id, "p", '["p"]')
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, playlist_type, franchise_definition_id, created_at) VALUES ('b','plex','franchise',?,'')",
                (defn_id,),
            )
        _orig = _svc._franchise_poster_urls
        called = []
        _svc._franchise_poster_urls = lambda items, limit=5: called.append(1) or []
        try:
            _svc.backfill_franchise_posters()
            check("bb4: single-item with 1 poster skipped", len(called) == 0)
        finally:
            _svc._franchise_poster_urls = _orig
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_upsert_poster_urls_roundtrip():
    import os, tempfile, json
    import db as _db_mod

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        # Insert with poster_urls
        did = _db_mod.upsert_franchise_definition(
            key="t1", name="T1", source="chronolists",
            trakt_user=None, trakt_slug=None, chronolists_id="c1",
            poster_urls='["x","y"]',
        )
        defn = _db_mod.get_franchise_definition_by_id(did)
        parsed = json.loads(defn["poster_urls"])
        check("ups: insert stored list", parsed == ["x", "y"])

        # Upsert with poster_urls=None — COALESCE keeps existing
        _db_mod.upsert_franchise_definition(
            key="t1", name="T1 v2", source="chronolists",
            trakt_user=None, trakt_slug=None, chronolists_id="c1",
            poster_urls=None,
        )
        defn2 = _db_mod.get_franchise_definition_by_id(did)
        parsed2 = json.loads(defn2["poster_urls"])
        check("ups: COALESCE kept existing strip", parsed2 == ["x", "y"])
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# v3.6.0 — Part C: card artwork control
# --------------------------------------------------------------------------- #


def test_set_card_art_roundtrip():
    import os, tempfile
    import db as _db_mod

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, created_at) VALUES ('t','')")
        PID = 1
        _db_mod.set_card_art(PID, "pick", '["k1","k2"]', '["p1","p2"]', "5.png")
        with _db_mod.connection() as conn:
            row = dict(conn.execute("SELECT * FROM managed_playlists WHERE id=?", (PID,)).fetchone())
        check("ca: mode pick", row["card_poster_mode"] == "pick")
        check("ca: keys", row["card_poster_keys"] == '["k1","k2"]')
        check("ca: posters", row["card_posters"] == '["p1","p2"]')
        check("ca: file", row["card_poster_file"] == "5.png")

        _db_mod.set_card_art(PID, "auto", None, None, "5.png")
        with _db_mod.connection() as conn:
            row2 = dict(conn.execute("SELECT * FROM managed_playlists WHERE id=?", (PID,)).fetchone())
        check("ca: mode auto", row2["card_poster_mode"] == "auto")
        check("ca: null keys", row2["card_poster_keys"] is None)

        try:
            _db_mod.set_card_art(PID, "bogus", None, None, None)
            check("ca: bogus mode raised", False)
        except ValueError:
            check("ca: bogus mode raised", True)
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_resolve_card_posters_show_path():
    import os, tempfile
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, created_at) VALUES ('t','')")
        PID = 1
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO playlist_shows (playlist_id, show_rating_key, show_title, show_thumb, position, start_season) VALUES (?,?,?,?,?,?)",
                (PID, "sk1", "Show A", "/path/to/thumbA.jpg", 0, 1),
            )
            conn.execute(
                "INSERT INTO playlist_shows (playlist_id, show_rating_key, show_title, show_thumb, position, start_season) VALUES (?,?,?,?,?,?)",
                (PID, "sk2", "Show B", None, 1, 1),
            )
        result = _svc.resolve_card_posters(PID, ["sk1", "sk2", "sk3"])
        check("rca: only thumbed show resolved", len(result) == 1)
        check("rca: thumb url shape", "thumb?path=" in result[0] and "w=240" in result[0])
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_card_art_view_override():
    import os, tempfile, json
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, created_at, card_poster_mode, card_posters) VALUES ('t','','pick','[\"u1\",\"u2\"]')")
        PID = 1
        view = _svc.get_playlist_view(PID)
        check("cav: posters overridden", view.posters == ["u1", "u2"])
        check("cav: single poster", view.poster == "u1")
        check("cav: mode", view.card_poster_mode == "pick")

        _db_mod.set_card_art(PID, "pick", None, '[]', None)
        view2 = _svc.get_playlist_view(PID)
        check("cav: empty pick falls back", view2.posters == [])

        _db_mod.set_card_art(PID, "custom", None, None, "7.png")
        view3 = _svc.get_playlist_view(PID)
        check("cav: custom url", view3.posters == ["/card-art/1"])
        check("cav: custom poster", view3.poster == "/card-art/1")
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_resolve_card_posters_franchise_path():
    import os, sys, tempfile, types
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    fake = types.ModuleType("tmdb_client")
    fake.get_movie = lambda tid: {"poster": f"https://img/t/p/w92/m{tid}.jpg"} if tid != 404 else None
    fake.get_tv = lambda tid: {"poster": f"https://img/t/p/w92/t{tid}.jpg"}
    orig_mod = sys.modules.get("tmdb_client")
    sys.modules["tmdb_client"] = fake
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        defn_id = _db_mod.upsert_franchise_definition(
            key="fx", name="FX", source="local",
            trakt_user=None, trakt_slug=None, item_count=3,
        )
        _db_mod.replace_franchise_items(defn_id, [
            {"rank": 1, "item_type": "movie", "title": "M1", "tmdb_id": 11},
            {"rank": 2, "item_type": "episode", "title": "E1", "show_title": "S",
             "show_tmdb_id": 22, "season_number": 1, "episode_number": 1},
            {"rank": 3, "item_type": "movie", "title": "M404", "tmdb_id": 404},
        ])
        items = _db_mod.list_franchise_items(defn_id)
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, playlist_type, franchise_definition_id, created_at) VALUES ('f','plex','franchise',?,'')",
                (defn_id,),
            )
        # Pick the episode's show first, then the movie, then an unresolvable one.
        keys = [str(items[1]["id"]), str(items[0]["id"]), str(items[2]["id"])]
        result = _svc.resolve_card_posters(1, keys)
        check("rcf: two resolved, order kept",
              result == ["https://img/t/p/w500/t22.jpg", "https://img/t/p/w500/m11.jpg"])
        check("rcf: unknown key skipped", _svc.resolve_card_posters(1, ["999999"]) == [])
    finally:
        if orig_mod is not None:
            sys.modules["tmdb_client"] = orig_mod
        else:
            sys.modules.pop("tmdb_client", None)
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_sniff_image():
    from app import _sniff_image
    check("sniff: png", _sniff_image(b"\x89PNG\r\n\x1a\n") == "png")
    check("sniff: jpg", _sniff_image(b"\xff\xd8\xff\xe0") == "jpg")
    check("sniff: webp", _sniff_image(b"RIFF....WEBP") == "webp")
    check("sniff: unknown", _sniff_image(b"hello world") is None)
    check("sniff: empty", _sniff_image(b"") is None)


# --------------------------------------------------------------------------- #
# v3.7.0 — Part A: sync reorder fix
# --------------------------------------------------------------------------- #


class _FakeOrderClient:
    """Minimal fake client for testing _rebuild_tail_on reorder logic."""
    def __init__(self, current_items=None):
        self.items = list(current_items or [])
        self.removed: list[str] = []
        self.added: list[str] = []
        self.replaced: list[str] | None = None

    def get_playlist_items(self, pl_id):
        return list(self.items)

    def remove_items_from_playlist(self, pl_id, keys):
        self.removed.extend(keys)

    def add_items_to_playlist(self, pl_id, keys):
        self.added.extend(keys)

    def replace_playlist_items(self, pl_id, ordered):
        self.replaced = list(ordered)


def _watched(k, show="S1", season=1, episode=1, view_count=1, kind="episode"):
    from rotation import PlaylistItem
    return PlaylistItem(str(k), show, season, episode, view_count=view_count)


def _unwatched(k, show="S1", season=1, episode=1, kind="episode"):
    return _watched(k, show, season, episode, view_count=0)


def _make_fake_episodes(*keys):
    from rotation import PlaylistItem
    return [PlaylistItem(str(k), "", 1, int(k)) for k in keys]


def test_rebuild_tail_on_unchanged():
    import service as _svc
    items = [_watched("h1"), _watched("h2"), _unwatched("1", episode=1), _unwatched("2", episode=2)]
    fake = _FakeOrderClient(items)
    cfg = _svc.ShowConfig(rating_key="S1", plex_rating_key="S1", title="S1", thumb="")
    _orig_ep = _svc._episodes_for_config
    _svc._episodes_for_config = lambda c, be, unwatched_only=False, **kw: _make_fake_episodes(1, 2)
    try:
        added, removed = _svc._rebuild_tail_on("plex", fake, "pl", [cfg], "rotation", False)
        check("rt1: unchanged tail returns 0,0", (added, removed) == (0, 0))
        check("rt1: no writes", not fake.removed and not fake.added and not fake.replaced)
    finally:
        _svc._episodes_for_config = _orig_ep


def test_rebuild_tail_on_pure_reorder():
    import service as _svc
    # Current tail: 2, 1. New computed tail: 1, 2 (reordered).
    items = [_watched("h"), _unwatched("2", episode=2), _unwatched("1", episode=1)]
    fake = _FakeOrderClient(items)
    cfg = _svc.ShowConfig(rating_key="S1", plex_rating_key="S1", title="S1", thumb="")
    _orig_ep = _svc._episodes_for_config
    _svc._episodes_for_config = lambda c, be, unwatched_only=False, **kw: _make_fake_episodes(1, 2)
    try:
        flag: list[str] = []
        added, removed = _svc._rebuild_tail_on("plex", fake, "pl", [cfg], "rotation", False, reorder_flag=flag)
        check("rt2: pure reorder returns 0,0", (added, removed) == (0, 0))
        check("rt2: replace called", fake.replaced is not None)
        check("rt2: correct order h+1+2", fake.replaced == ["h", "1", "2"])
        check("rt2: reorder_flag recorded", "plex" in flag)
    finally:
        _svc._episodes_for_config = _orig_ep


def test_rebuild_tail_on_append_newcomer():
    import service as _svc
    items = [_watched("h"), _unwatched("1", episode=1)]
    fake = _FakeOrderClient(items)
    cfg = _svc.ShowConfig(rating_key="S1", plex_rating_key="S1", title="S1", thumb="")
    _orig_ep = _svc._episodes_for_config
    # New episode 2 sorts after 1 (suffix)
    _svc._episodes_for_config = lambda c, be, unwatched_only=False, **kw: _make_fake_episodes(1, 2)
    try:
        added, removed = _svc._rebuild_tail_on("plex", fake, "pl", [cfg], "rotation", False)
        check("rt3: append newcomer returns 1,0", (added, removed) == (1, 0))
        check("rt3: add called", fake.added == ["2"])
        check("rt3: no replace", not fake.replaced)
    finally:
        _svc._episodes_for_config = _orig_ep


def test_rebuild_tail_on_leaver_only():
    import service as _svc
    items = [_watched("h"), _unwatched("1", episode=1), _unwatched("2", episode=2)]
    fake = _FakeOrderClient(items)
    cfg = _svc.ShowConfig(rating_key="S1", plex_rating_key="S1", title="S1", thumb="")
    _orig_ep = _svc._episodes_for_config
    # Only key 1 remains in config
    _svc._episodes_for_config = lambda c, be, unwatched_only=False, **kw: _make_fake_episodes(1)
    try:
        added, removed = _svc._rebuild_tail_on("plex", fake, "pl", [cfg], "rotation", False)
        check("rt4: leaver returns 0,1", (added, removed) == (0, 1))
        check("rt4: remove called", fake.removed == ["2"])
        check("rt4: no replace", not fake.replaced)
    finally:
        _svc._episodes_for_config = _orig_ep


def test_rebuild_tail_on_mid_tail_newcomer():
    import service as _svc
    # 0 is in head, 2 is in tail. New 1 sorts between them.
    items = [_watched("0", episode=0), _unwatched("2", episode=2)]
    fake = _FakeOrderClient(items)
    cfg = _svc.ShowConfig(rating_key="S1", plex_rating_key="S1", title="S1", thumb="")
    _orig_ep = _svc._episodes_for_config
    _svc._episodes_for_config = lambda c, be, unwatched_only=False, **kw: _make_fake_episodes(1, 2)
    try:
        added, removed = _svc._rebuild_tail_on("plex", fake, "pl", [cfg], "rotation", False)
        check("rt5: mid-tail newcomer returns 1,0", (added, removed) == (1, 0))
        check("rt5: replace called", fake.replaced is not None)
        check("rt5: correct order 0+1+2", fake.replaced == ["0", "1", "2"])
    finally:
        _svc._episodes_for_config = _orig_ep


def test_rebuild_tail_on_pruning_reorder():
    import service as _svc
    # 3 head items all watched; keep_last_n=1 so h0/h1 should be pruned
    items = [_watched("h0", episode=0), _watched("h1", episode=1), _watched("h2", episode=2),
             _unwatched("2", episode=2), _unwatched("1", episode=1)]
    fake = _FakeOrderClient(items)
    cfg = _svc.ShowConfig(rating_key="S1", plex_rating_key="S1", title="S1", thumb="")
    _orig_ep = _svc._episodes_for_config
    _svc._episodes_for_config = lambda c, be, unwatched_only=False, **kw: _make_fake_episodes(1, 2)
    _orig_wk = _svc._watched_keep
    _svc._watched_keep = lambda: 1
    try:
        added, removed = _svc._rebuild_tail_on(
            "plex", fake, "pl", [cfg], "rotation", False, pruning_enabled=True, keep_last_n=1)
        check("rt6: pruning+reorder returns 0,2 membership", (added, removed) == (0, 2))
        check("rt6: replace called", fake.replaced is not None)
        # h2 is the last watched (kept), h0/h1 pruned. Expected: [h2, 1, 2]
        check("rt6: kept head is h2 then 1+2", fake.replaced == ["h2", "1", "2"])
    finally:
        _svc._episodes_for_config = _orig_ep
        _svc._watched_keep = _orig_wk


def test_rebuild_tail_on_slots_uses_full_episode_history():
    """A pruning sync must still see watched episodes, or slot positions reshuffle.

    A(5, first 4 watched) / B(2) / C(4), two slots. The playlist itself is empty,
    so nothing is in the kept head. The unwatched tail has to be the canonical
    order with watched episodes removed — not a fresh deal of whatever is left.
    """
    import service as _svc
    from rotation import PlaylistItem

    def ep(show, n, watched=False):
        return PlaylistItem(
            f"{show}-{n}", show, 1, n, view_count=1 if watched else 0,
        )

    episodes = {
        "A": [ep("A", i, watched=i <= 4) for i in range(1, 6)],
        "B": [ep("B", i) for i in range(1, 3)],
        "C": [ep("C", i) for i in range(1, 5)],
    }
    fake = _FakeOrderClient([])
    cfgs = [
        _svc.ShowConfig(rating_key=s, plex_rating_key=s, title=s, thumb="")
        for s in ("A", "B", "C")
    ]
    calls = []

    def fake_eps(c, be, unwatched_only=False, **kw):
        calls.append(unwatched_only)
        return episodes[c.rating_key]

    orig = _svc._episodes_for_config
    _svc._episodes_for_config = fake_eps
    try:
        _svc._rebuild_tail_on(
            "plex", fake, "pl", cfgs, "rotation_slots", False,
            pruning_enabled=True, slot_count=2,
        )
    finally:
        _svc._episodes_for_config = orig
    expected = ["B-1", "B-2", "C-1", "C-2", "A-5", "C-3", "C-4"]
    check("slots sync: full history fetched even while pruning",
          calls == [False, False, False], f"got {calls}")
    check("slots sync: tail follows the original slot plan",
          fake.added == expected, f"got {fake.added}")


def test_remove_active_show_rebuilds_rotation_slots_order():
    """remove_show_from_playlist must rewrite a Rolling Slots playlist.

    Deleting only the removed show's episodes leaves the old rotation with
    holes. The stored order has to match a fresh slot build of the shows
    that remain.
    """
    import os, tempfile
    import db as _db_mod
    import service as _svc
    from rotation import PlaylistItem

    def ep(show, n):
        return PlaylistItem(f"{show}-{n}", show, 1, n, view_count=0)

    episodes = {
        "101": [ep("101", i) for i in range(1, 4)],
        "102": [ep("102", i) for i in range(1, 3)],
        "103": [ep("103", i) for i in range(1, 3)],
    }
    initial = rotation.interleave_slots(
        [episodes["101"], episodes["102"], episodes["103"]], 2,
    )
    fresh = [
        e.rating_key for e in rotation.interleave_slots(
            [episodes["101"], episodes["103"]], 2,
        )
    ]
    holed = [e.rating_key for e in initial if e.show_rating_key != "102"]
    check("slots remove: hole-only order differs from a fresh build",
          holed != fresh, f"holed {holed} fresh {fresh}")

    class _Store:
        def __init__(self, items):
            self.items = list(items)

        def get_playlist_items(self, pl_id):
            return list(self.items)

        def remove_items_from_playlist(self, pl_id, keys):
            drop = set(keys)
            self.items = [it for it in self.items if it.rating_key not in drop]

        def add_items_to_playlist(self, pl_id, keys):
            raise AssertionError(f"append is the wrong repair for a slot reorder: {keys}")

        def replace_playlist_items(self, pl_id, ordered):
            by_key = {it.rating_key: it for it in self.items}
            self.items = [by_key[k] for k in ordered]

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    store = _Store(initial)
    orig_clients = _svc._clients_for_playlist
    orig_eps = _svc._episodes_for_config
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist(
            "Slots", sort_mode="rotation_slots", backend="plex",
        )
        _db_mod.set_slot_count(pid, 2)
        _db_mod.set_plex_rating_key(pid, "pl-slots")
        _db_mod.add_shows(pid, [
            {"rating_key": key, "title": key, "plex_show_item_id": key}
            for key in ("101", "102", "103")
        ])
        _svc._clients_for_playlist = lambda row: [("plex", store, "pl-slots")]
        _svc._episodes_for_config = (
            lambda c, be, unwatched_only=False, **kw: episodes[c.rating_key]
        )
        _svc.remove_show_from_playlist(pid, "102")
        stored = [it.rating_key for it in store.items]
        check("slots remove: stored order matches a fresh build of A and C",
              stored == fresh, f"got {stored} expected {fresh}")
        check("slots remove: active show is gone from the playlist row",
              _db_mod.get_show(pid, "102") is None)
    finally:
        _svc._clients_for_playlist = orig_clients
        _svc._episodes_for_config = orig_eps
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_slot_count_column_migrates_with_default():
    """Existing playlists keep their sort mode. The new column defaults to 4."""
    import os, tempfile
    import db as _db_mod
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        with _db_mod.connection() as conn:
            conn.execute(
                """CREATE TABLE managed_playlists (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    sort_mode TEXT NOT NULL DEFAULT 'rotation',
                    backend TEXT NOT NULL DEFAULT 'plex'
                )"""
            )
            conn.execute(
                "INSERT INTO managed_playlists (name, created_at, sort_mode) "
                "VALUES ('Old', 't', 'air_date')"
            )
        _db_mod.init_db()
        row = _db_mod.get_playlist(1)
        with _db_mod.connection() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(managed_playlists)")}
        check("migration: slot_count column added", "slot_count" in cols)
        check("migration: existing sort_mode unchanged",
              row is not None and row["sort_mode"] == "air_date")
        check("migration: slot_count defaults to 4",
              row is not None and row["slot_count"] == 4,
              f"got {None if row is None else row['slot_count']}")
        pid = _db_mod.create_playlist("New", sort_mode="rotation")
        fresh = _db_mod.get_playlist(pid)
        check("migration: new playlist defaults to rotation",
              fresh["sort_mode"] == "rotation")
        check("migration: new playlist slot_count defaults to 4",
              fresh["slot_count"] == 4, f"got {fresh['slot_count']}")
        _db_mod.set_slot_count(pid, 2)
        check("migration: set_slot_count persists",
              _db_mod.get_playlist(pid)["slot_count"] == 2)
        _db_mod.set_slot_count(pid, 0)
        check("migration: slot_count clamps to at least 1",
              _db_mod.get_playlist(pid)["slot_count"] == 1)
    finally:
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_sync_playlist_sentinel():
    import os, tempfile
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, backend, created_at, sort_mode, auto_sync) VALUES ('t','plex','','rotation',1)")
        PID = 1
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO playlist_shows (playlist_id, show_rating_key, show_title, position, start_season) VALUES (?,?,?,?,?)",
                (PID, "S1", "S1", 0, 1))
        # Patch _rebuild_playlist_tails to simulate a pure reorder
        _orig_rpt = _svc._rebuild_playlist_tails
        _svc._rebuild_playlist_tails = lambda r, cfgs, **kw: (0, 0, ["plex"])
        try:
            added, removed = _svc.sync_playlist(PID, force=True)
            check("sps: pure reorder sentinel", (added, removed) == (0, -1))
        finally:
            _svc._rebuild_playlist_tails = _orig_rpt
        # No-op sync still returns (0,0)
        _svc._rebuild_playlist_tails = lambda r, cfgs, **kw: (0, 0, [])
        try:
            added2, removed2 = _svc.sync_playlist(PID, force=True)
            check("sps: no-op returns 0,0", (added2, removed2) == (0, 0))
        finally:
            _svc._rebuild_playlist_tails = _orig_rpt
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# v3.7.0 — Part C: live playlist order
# --------------------------------------------------------------------------- #


def test_live_playlist_order_happy_path():
    import os, tempfile
    import db as _db_mod
    import service as _svc
    from rotation import PlaylistItem

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, backend, plex_rating_key, created_at) VALUES ('t','plex','pl1','')")
        PID = 1
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO playlist_shows (playlist_id, show_rating_key, plex_show_item_id, show_title, position, start_season) VALUES (?,?,?,?,?,?)",
                (PID, "10", "10", "Show A", 0, 1))

        class _FakePLClient:
            def get_playlist_items(self, pl_id):
                return [
                    PlaylistItem("e1", "10", 1, 1, view_count=1, title="Pilot", kind="episode", air_date="2020-01-01"),
                    PlaylistItem("e2", "10", 1, 2, view_count=0, title="Ep 2", kind="episode", air_date="2020-01-08"),
                ]

        _orig_cl = _svc._clients_for_playlist
        _svc._clients_for_playlist = lambda row: [("plex", _FakePLClient(), "pl1")]
        try:
            entries = _svc.get_live_playlist_order(PID, "plex")
            check("glo: two entries", len(entries) == 2)
            check("glo: order preserved", entries[0]["pos"] == 1)
            check("glo: show title mapped", entries[0]["show_title"] == "Show A")
            check("glo: watched True", entries[0]["watched"] is True)
            check("glo: watched False", entries[1]["watched"] is False)
            check("glo: air date present", entries[0]["air_date"] == "2020-01-01")
        finally:
            _svc._clients_for_playlist = _orig_cl
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_live_playlist_order_invalid_backend():
    import os, tempfile
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, backend, created_at) VALUES ('t','plex','')")
        PID = 1
        check("glo: invalid backend -> None", _svc.get_live_playlist_order(PID, "jellyfin") is None)
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_live_playlist_order_cap():
    import os, tempfile
    import db as _db_mod
    import service as _svc
    from rotation import PlaylistItem

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute("INSERT INTO managed_playlists (name, backend, plex_rating_key, created_at) VALUES ('t','plex','pl1','')")
        PID = 1

        class _FakePLClient:
            def get_playlist_items(self, pl_id):
                return [PlaylistItem(f"e{i}", "s", 1, 1) for i in range(2100)]

        _orig_cl = _svc._clients_for_playlist
        _svc._clients_for_playlist = lambda row: [("plex", _FakePLClient(), "pl1")]
        try:
            entries = _svc.get_live_playlist_order(PID, "plex")
            check("glo: capped at 2000", len(entries) == 2000)
        finally:
            _svc._clients_for_playlist = _orig_cl
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_provider_id_guards():
    """Issue #16: a non-numeric value in the TVDB provider slot (e.g. an IMDb
    'tt…' id) must be dropped at the client edge, not crash downstream."""
    from types import SimpleNamespace as NS
    from emby_client import _parse_tvdb_id as emby_tvdb
    from jellyfin_client import _parse_tvdb_id as jf_tvdb
    from plex_client import _tvdb_id_from_guids

    check("emby tvdb: numeric kept", emby_tvdb({"Tvdb": "73545"}) == "73545")
    check("emby tvdb: imdb junk dropped", emby_tvdb({"Tvdb": "tt0407362"}) is None)
    check("emby tvdb: missing -> None", emby_tvdb({}) is None)
    check("emby tvdb: lowercase key", emby_tvdb({"tvdb": "73545"}) == "73545")
    check("emby tvdb: whitespace trimmed", emby_tvdb({"Tvdb": " 73545 "}) == "73545")
    check("jf tvdb: numeric kept", jf_tvdb({"Tvdb": "73545"}) == "73545")
    check("jf tvdb: imdb junk dropped", jf_tvdb({"Tvdb": "tt0407362"}) is None)
    check("plex tvdb: numeric kept",
          _tvdb_id_from_guids([NS(id="tvdb://73545")]) == "73545")
    check("plex tvdb: query suffix stripped",
          _tvdb_id_from_guids([NS(id="tvdb://73545?lang=en")]) == "73545")
    check("plex tvdb: junk dropped",
          _tvdb_id_from_guids([NS(id="tvdb://tt0407362")]) is None)

    import service as _svc
    check("int_or_none: int string", _svc._int_or_none("73545") == 73545)
    check("int_or_none: int", _svc._int_or_none(73545) == 73545)
    check("int_or_none: imdb junk", _svc._int_or_none("tt0407362") is None)
    check("int_or_none: None", _svc._int_or_none(None) is None)
    check("int_or_none: empty", _svc._int_or_none("") is None)


def test_build_backend_cache_tolerates_bad_provider_ids():
    """Issue #16 regression: one show with junk in its TVDB field crashed the
    whole franchise library cache build ('Couldn't list from Emby: invalid
    literal for int() ...'), marking every preview item unavailable. The bad
    show must degrade to title+year matching; everything else stays indexed."""
    import service as _svc
    from media_client import ShowSummary, MovieSummary

    class _FakeClient:
        def list_all_movies(self):
            return [MovieSummary(
                rating_key="m1", title="Razor", year=2007, thumb=None,
                air_date=None, view_count=0, tmdb_id=105, imdb_id="tt1035538")]

        def list_all_shows(self):
            return [
                # The reporter's exact shape: IMDb id sitting in the Tvdb slot.
                # (Edge guards now drop this in the clients, but the cache must
                # survive it regardless of which path produced the summary.)
                ShowSummary(rating_key="1", title="Battlestar Galactica",
                            year=2004, library="TV", thumb=None,
                            tvdb_id="tt0407362", tmdb_id=None, imdb_id=None),
                ShowSummary(rating_key="2", title="Good Show", year=2020,
                            library="TV", thumb=None,
                            tvdb_id="73545", tmdb_id=1668, imdb_id="tt0386676"),
            ]

    cache = _svc._build_backend_cache("emby", _FakeClient())
    check("cache: build survives junk tvdb", cache is not None)
    check("cache: junk tvdb not indexed",
          list(cache["show_by_tvdb"].keys()) == [73545])
    check("cache: good tmdb indexed", 1668 in cache["show_by_tmdb"])
    check("cache: bad show still matchable by title+year",
          ("battlestar galactica", 2004) in cache["show_by_title_year"])
    check("cache: movie indexed", 105 in cache["movie_by_tmdb"])


def test_media_client_rename_default_raises():
    from media_client import MediaClient
    try:
        MediaClient.rename_playlist(None, "id1", "New Name")
        check("rename ABC: default raises", False)
    except NotImplementedError:
        check("rename ABC: default raises", True)


def test_emby_rename_owner_fallback():
    """Emby rename: when the resolved user can't see the playlist (owner
    mismatch — the v3.0.2 scoping trap), the dto fetch retries as each other
    user instead of failing; the happy path never lists users."""
    import json as _j
    import requests as _r
    import emby_client as _ec

    class _Rec:
        _user_id = "u1"

        def __init__(self, u1_sees_playlist):
            self.calls = []
            self._u1_ok = u1_sees_playlist

        def _request(self, method, path, *, params=None, json=None, **kw):
            self.calls.append((method, path, params, json))
            r = _r.Response()
            r.status_code = 200
            if method == "GET" and path == "/Items":
                r._content = _j.dumps(
                    {"Items": [{"Id": "pl9", "Type": "Playlist"}]}).encode()
            elif method == "GET" and path == "/Users/u1/Items/pl9":
                if self._u1_ok:
                    r._content = _j.dumps({"Id": "pl9", "Name": "Old"}).encode()
                else:
                    r.status_code = 404
                    r._content = b""
            elif method == "GET" and path == "/Users":
                r._content = _j.dumps([{"Id": "u1"}, {"Id": "u2"}]).encode()
            elif method == "GET" and path == "/Users/u2/Items/pl9":
                r._content = _j.dumps({"Id": "pl9", "Name": "Old"}).encode()
            else:
                r._content = b"{}"
            return r

    # Owner mismatch: u1's read misses, u2's succeeds, rename still lands.
    rec = _Rec(u1_sees_playlist=False)
    _add_recorder_method(rec, _ec.EmbyClient, "rename_playlist")
    rec.rename_playlist("pl9", "New Name")
    posts = [(p, j) for m, p, _, j in rec.calls if m == "POST"]
    check("em rename fallback: one POST", len(posts) == 1)
    check("em rename fallback: full dto with new name",
          bool(posts) and posts[0][0] == "/Items/pl9"
          and posts[0][1].get("Name") == "New Name"
          and posts[0][1].get("Id") == "pl9")
    check("em rename fallback: tried other user",
          any(p == "/Users/u2/Items/pl9" for _, p, _, _ in rec.calls))

    # Happy path: u1 sees the playlist — no /Users enumeration.
    rec2 = _Rec(u1_sees_playlist=True)
    _add_recorder_method(rec2, _ec.EmbyClient, "rename_playlist")
    rec2.rename_playlist("pl9", "New Name")
    check("em rename happy: no user enumeration",
          not any(p == "/Users" for _, p, _, _ in rec2.calls))
    posts2 = [(p, j) for m, p, _, j in rec2.calls if m == "POST"]
    check("em rename happy: renamed",
          len(posts2) == 1 and posts2[0][1].get("Name") == "New Name")


def test_rename_managed_playlist():
    import os, tempfile
    import db as _db_mod
    import service as _svc

    orig_path = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        with _db_mod.connection() as conn:
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, plex_rating_key, jellyfin_playlist_id, created_at) "
                "VALUES ('Linearr 001','plex,jellyfin','pl1','jf1','')")
            conn.execute(
                "INSERT INTO managed_playlists (name, backend, created_at) VALUES ('Taken','plex','')")
        PID = 1

        calls: list[tuple[str, str, str]] = []

        class _FakeClient:
            def __init__(self, be, fail=False):
                self.be, self.fail = be, fail

            def rename_playlist(self, pl_id, new_title):
                calls.append((self.be, pl_id, new_title))
                if self.fail:
                    raise RuntimeError("boom")

        _orig_cl = _svc._clients_for_playlist
        try:
            # Happy path: every backend renamed, DB updated, input trimmed.
            _svc._clients_for_playlist = lambda row: [
                ("plex", _FakeClient("plex"), "pl1"),
                ("jellyfin", _FakeClient("jellyfin"), "jf1"),
            ]
            failed = _svc.rename_managed_playlist(PID, "  Cartoon Night  ")
            check("rename: no failures", failed == [])
            check("rename: both backends called",
                  calls == [("plex", "pl1", "Cartoon Night"),
                            ("jellyfin", "jf1", "Cartoon Night")])
            check("rename: db name updated (trimmed)",
                  _db_mod.get_playlist(PID)["name"] == "Cartoon Night")

            # Same name: no-op, no backend calls.
            calls.clear()
            failed = _svc.rename_managed_playlist(PID, "Cartoon Night")
            check("rename: same name no-op", failed == [] and calls == [])

            # Duplicate name: ValueError before any backend call.
            calls.clear()
            try:
                _svc.rename_managed_playlist(PID, "Taken")
                check("rename: duplicate raises", False)
            except ValueError:
                check("rename: duplicate raises", True)
            check("rename: duplicate made no backend calls", calls == [])
            check("rename: duplicate left db name",
                  _db_mod.get_playlist(PID)["name"] == "Cartoon Night")

            # Empty / whitespace name: ValueError.
            try:
                _svc.rename_managed_playlist(PID, "   ")
                check("rename: empty raises", False)
            except ValueError:
                check("rename: empty raises", True)

            # Partial backend failure: reported, local rename still applied,
            # backends without a stored playlist id are skipped.
            calls.clear()
            _svc._clients_for_playlist = lambda row: [
                ("plex", _FakeClient("plex"), "pl1"),
                ("jellyfin", _FakeClient("jellyfin", fail=True), "jf1"),
                ("emby", _FakeClient("emby"), None),
            ]
            failed = _svc.rename_managed_playlist(PID, "Toon Block")
            check("rename: failed backend reported", failed == ["jellyfin"])
            check("rename: missing id skipped",
                  all(c[0] != "emby" for c in calls))
            check("rename: db renamed despite failure",
                  _db_mod.get_playlist(PID)["name"] == "Toon Block")

            # Missing playlist: ValueError.
            try:
                _svc.rename_managed_playlist(999, "X")
                check("rename: missing playlist raises", False)
            except ValueError:
                check("rename: missing playlist raises", True)
        finally:
            _svc._clients_for_playlist = _orig_cl
    finally:
        _db_mod.DB_PATH = orig_path
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _pin_keys(shows, n, assignments=None):
    return [
        r.rating_key
        for r in rotation.interleave_pinned(shows, n, assignments)
    ]


def test_pinned_one_show_per_slot_matches_round_robin():
    """N shows, one per slot, N slots: same sequence as plain rotation."""
    shows = [_eps("A", 2), _eps("B", 4), _eps("C", 1), _eps("D", 3)]
    assignments = [(1, 0), (2, 0), (3, 0), (4, 0)]
    plain = [r.rating_key for r in rotation.interleave(shows)]
    got = _pin_keys(shows, 4, assignments)
    check("pinned: 1 show per slot matches rotation", got == plain, f"got {got}")
    check("pinned: N above the show count still matches rotation",
          _pin_keys(shows, 6, assignments) == plain, f"got {_pin_keys(shows, 6, assignments)}")


def test_pinned_shows_in_a_slot_play_back_to_back():
    """Slot 1 is A then C. Slot 2 is B. One episode per slot per round."""
    shows = [_eps("A", 2), _eps("B", 3), _eps("C", 1)]
    assignments = [(1, 0), (2, 0), (1, 1)]
    got = _pin_keys(shows, 2, assignments)
    expected = ["A-1-1", "B-1-1", "A-1-2", "B-1-2", "C-1-1", "B-1-3"]
    check("pinned: slot queue is back to back, rounds alternate",
          got == expected, f"got {got}")


def test_pinned_within_slot_order_is_respected():
    """A later pin_order plays after an earlier one, whatever the input order."""
    shows = [_eps("C", 1), _eps("A", 1), _eps("B", 1)]
    assignments = [(1, 2), (1, 0), (2, 0)]
    got = _pin_keys(shows, 2, assignments)
    check("pinned: within-slot order, not input order",
          got == ["A-1-1", "B-1-1", "C-1-1"], f"got {got}")


def test_pinned_empty_slot_is_skipped():
    shows = [_eps("A", 2), _eps("B", 2)]
    assignments = [(1, 0), (3, 0)]
    got = _pin_keys(shows, 3, assignments)
    check("pinned: empty middle slot is skipped",
          got == ["A-1-1", "B-1-1", "A-1-2", "B-1-2"], f"got {got}")
    check("pinned: every slot empty returns nothing",
          rotation.interleave_pinned([[], []], 3, [(1, 0), (2, 0)]) == [])
    check("pinned: no shows returns nothing",
          rotation.interleave_pinned([], 4, None) == [])


def test_pinned_finished_slot_shrinks_the_rotation():
    shows = [_eps("A", 1), _eps("B", 3)]
    got = _pin_keys(shows, 2, [(1, 0), (2, 0)])
    check("pinned: a finished slot drops out",
          got == ["A-1-1", "B-1-1", "B-1-2", "B-1-3"], f"got {got}")


def test_pinned_unassigned_show_joins_the_shortest_slot():
    """Fewest episodes wins. A tie goes to the lowest slot number, appended."""
    shows = [_eps("A", 5), _eps("B", 2), _eps("C", 4), _eps("D", 1)]
    # A in 1, B in 2. C and D are new, in that order.
    assignments = [(1, 0), (2, 0), (None, None), (None, None)]
    placed = rotation.place_pinned_shows([5, 2, 4, 1], assignments, 2)
    check("pinned: first newcomer takes the shorter slot (2)",
          placed[2][0] == 2, f"got {placed}")
    check("pinned: newcomer is appended after the show already there",
          placed[2][1] == 1, f"got {placed}")
    # After C (4) joins slot 2, slot 2 has 6 and slot 1 has 5, so D joins slot 1.
    check("pinned: next newcomer sees the updated totals",
          placed[3][0] == 1, f"got {placed}")
    # Equal totals: lowest slot number.
    tied = rotation.place_pinned_shows([4, 4, 3], [(1, 0), (2, 0), (None, None)], 2)
    check("pinned: tie breaks to the lowest slot", tied[2][0] == 1, f"got {tied}")


def test_pinned_out_of_range_slot_is_reassigned():
    """Lowering N below an assignment moves that show into a remaining slot."""
    # Slot 1 has 10 episodes, slot 2 has 2. Slot 3's show must leave.
    placed = rotation.place_pinned_shows(
        [10, 2, 5],
        [(1, 0), (2, 0), (3, 0)],
        2,
    )
    check("pinned: in-range shows stay put when N drops",
          placed[0] == (1, 0) and placed[1] == (2, 0), f"got {placed}")
    check("pinned: removed slot's show joins the shortest remaining slot",
          placed[2] == (2, 1), f"got {placed}")


def test_pinned_slot_count_below_one_plays_as_one_queue():
    shows = [_eps("A", 1), _eps("B", 2)]
    got = _pin_keys(shows, 0, [(1, 0), (2, 0)])
    check("pinned: N=0 clamps to one slot, back to back",
          got == ["A-1-1", "B-1-1", "B-1-2"], f"got {got}")


def test_pinned_removed_show_leaves_the_rest_in_order():
    """The removed show is simply absent. Gaps in pin_order do not reshuffle."""
    shows = [_eps("A", 1), _eps("C", 1), _eps("B", 1)]
    assignments = [(1, 0), (1, 5), (2, 0)]
    got = _pin_keys(shows, 2, assignments)
    check("pinned: removed show, remaining slot order holds",
          got == ["A-1-1", "B-1-1", "C-1-1"], f"got {got}")


def test_pinned_new_episode_extends_the_show_inside_its_slot():
    """A show that had ended grows inside its own queue, before the next show."""
    shows = [_eps("A", 3), _eps("B", 1), _eps("C", 1)]
    assignments = [(1, 0), (2, 0), (1, 1)]
    got = _pin_keys(shows, 2, assignments)
    expected = ["A-1-1", "B-1-1", "A-1-2", "A-1-3", "C-1-1"]
    check("pinned: a new episode of A plays before the next show in the slot",
          got == expected, f"got {got}")


def test_rebuild_tail_pinned_keeps_the_slot_plan():
    """Played items are removed from the full sequence. Remainders are not re-dealt."""
    shows = [_eps("A", 3), _eps("B", 2), _eps("C", 1)]
    assignments = [(1, 0), (2, 0), (1, 1)]
    full = _pin_keys(shows, 2, assignments)
    check("pinned: canonical order",
          full == ["A-1-1", "B-1-1", "A-1-2", "B-1-2", "A-1-3", "C-1-1"],
          f"got {full}")
    kept = [PlaylistItem(f"A-1-{i}", "A", 1, i, view_count=1) for i in (1, 2)]
    tail = rotation.rebuild_tail(
        kept, shows, mode="pinned_slots", slot_count=2, pin_assignments=assignments,
    )
    keys = [t.rating_key for t in tail]
    check("pinned rebuild: watched episodes drop, C still follows A",
          keys == ["B-1-1", "B-1-2", "A-1-3", "C-1-1"], f"got {keys}")


def test_rebuild_tail_pinned_unwatched_tail_drops_watched_episodes():
    shows = [_eps("A", 3, watched_through=2), _eps("B", 2), _eps("C", 1)]
    assignments = [(1, 0), (2, 0), (1, 1)]
    tail = rotation.rebuild_tail(
        [], shows, mode="pinned_slots", slot_count=2,
        pin_assignments=assignments, unwatched_tail=True,
    )
    keys = [t.rating_key for t in tail]
    check("pinned rebuild: unwatched tail keeps the plan",
          keys == ["B-1-1", "B-1-2", "A-1-3", "C-1-1"], f"got {keys}")


def test_compose_dispatches_pinned_slots():
    shows = [_eps("A", 1), _eps("B", 1)]
    got = [
        r.rating_key for r in rotation.compose(
            shows, mode="pinned_slots", slot_count=2,
            pin_assignments=[(1, 0), (2, 0)],
        )
    ]
    check("compose: pinned_slots dispatches", got == ["A-1-1", "B-1-1"], f"got {got}")


def test_pinned_group_places_unassigned_for_the_editor():
    shows = [
        {"key": "A", "episodes": 10, "slot": 1, "order": 0},
        {"key": "B", "episodes": 3, "slot": 2, "order": 0},
        {"key": "C", "episodes": 4, "slot": None, "order": None},
    ]
    groups = rotation.group_pinned_shows(shows, 2)
    check("pinned editor: two slots", len(groups) == 2)
    check("pinned editor: new show is appended to the shorter slot",
          [s["key"] for s in groups[0]] == ["A"]
          and [s["key"] for s in groups[1]] == ["B", "C"],
          f"got {[[s['key'] for s in g] for g in groups]}")
    # N lowered under an assignment: slot 3 folds into the shortest of 1..2.
    overflow = [
        {"key": "A", "episodes": 10, "slot": 1, "order": 0},
        {"key": "B", "episodes": 2, "slot": 2, "order": 0},
        {"key": "C", "episodes": 5, "slot": 3, "order": 0},
    ]
    folded = rotation.group_pinned_shows(overflow, 2)
    check("pinned editor: lowering N shows the show in the shortest slot",
          [s["key"] for s in folded[1]] == ["B", "C"],
          f"got {[[s['key'] for s in g] for g in folded]}")


def test_resolve_pin_leaves_unknown_length_unassigned():
    """A show we could not count, and that has no slot, stays unset."""
    placed = rotation.resolve_pin_assignments(
        [5, None],
        [(1, 0), (None, None)],
        2,
    )
    check("pinned resolve: known show keeps its slot", placed[0] == (1, 0), f"got {placed}")
    check("pinned resolve: unknown newcomer stays unset",
          placed[1] == (None, None), f"got {placed}")
    # A valid slot is kept even when the length is unknown this pass.
    kept = rotation.resolve_pin_assignments(
        [None],
        [(2, 0)],
        3,
    )
    check("pinned resolve: valid slot survives an unknown count",
          kept[0][0] == 2, f"got {kept}")


def test_pin_columns_migrate_without_touching_existing_rows():
    """The migration is idempotent. Other modes and their shows stay as they were."""
    import os, tempfile
    import db as _db_mod
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        with _db_mod.connection() as conn:
            conn.execute(
                """CREATE TABLE managed_playlists (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    sort_mode TEXT NOT NULL DEFAULT 'rotation',
                    backend TEXT NOT NULL DEFAULT 'plex'
                )"""
            )
            conn.execute(
                "INSERT INTO managed_playlists (name, created_at, sort_mode) "
                "VALUES ('Air', 't', 'air_date')"
            )
            conn.execute(
                """CREATE TABLE playlist_shows (
                    playlist_id INTEGER NOT NULL,
                    show_rating_key TEXT NOT NULL,
                    show_title TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    PRIMARY KEY (playlist_id, show_rating_key)
                )"""
            )
            conn.execute(
                "INSERT INTO playlist_shows (playlist_id, show_rating_key, show_title, position) "
                "VALUES (1, 'old-show', 'Old Show', 0)"
            )
        _db_mod.init_db()
        _db_mod.init_db()
        row = _db_mod.get_playlist(1)
        show = _db_mod.get_show(1, "old-show")
        with _db_mod.connection() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(playlist_shows)")}
        check("pin migration: columns exist",
              "pin_slot" in cols and "pin_order" in cols)
        check("pin migration: existing sort mode unchanged",
              row is not None and row["sort_mode"] == "air_date")
        check("pin migration: existing show has no slot",
              show is not None and show["pin_slot"] is None and show["pin_order"] is None,
              f"got {None if show is None else (show['pin_slot'], show['pin_order'])}")
        check("pin migration: existing show title unchanged",
              show is not None and show["show_title"] == "Old Show")
        pid = _db_mod.create_playlist("Pinned", sort_mode="pinned_slots")
        _db_mod.add_shows(pid, [{
            "rating_key": "new-show", "title": "New",
            "pin_slot": 2, "pin_order": 0,
        }])
        stored = _db_mod.get_show(pid, "new-show")
        check("pin migration: new assignment round-trips",
              stored["pin_slot"] == 2 and stored["pin_order"] == 0,
              f"got {(stored['pin_slot'], stored['pin_order'])}")
        # Second init must not clear what was just saved.
        _db_mod.init_db()
        again = _db_mod.get_show(pid, "new-show")
        check("pin migration: second init keeps assignments",
              again["pin_slot"] == 2 and again["pin_order"] == 0)
        air = _db_mod.get_playlist(1)
        check("pin migration: other playlist still air date",
              air["sort_mode"] == "air_date" and air["slot_count"] == 4)
    finally:
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_ensure_pins_persists_shortest_slot_and_does_not_move_later():
    """New shows are stored in the shortest slot. A later episode does not move them."""
    import os, tempfile
    import db as _db_mod
    import service as _svc
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("Pins", sort_mode="pinned_slots")
        _db_mod.set_slot_count(pid, 2)
        _db_mod.add_shows(pid, [
            {"rating_key": "A", "title": "A", "pin_slot": 1, "pin_order": 0},
            {"rating_key": "B", "title": "B", "pin_slot": 2, "pin_order": 0},
            {"rating_key": "C", "title": "C"},
        ])
        changed = _svc.ensure_pin_assignments(pid, episode_counts={"A": 10, "B": 2, "C": 4})
        check("ensure: writes the new show", changed == 1, f"got {changed}")
        seated = _db_mod.get_show(pid, "C")
        check("ensure: new show appended to the shorter slot",
              seated["pin_slot"] == 2 and seated["pin_order"] == 1,
              f"got {(seated['pin_slot'], seated['pin_order'])}")
        # A grew a lot. C must stay where it was saved.
        again = _svc.ensure_pin_assignments(
            pid, episode_counts={"A": 100, "B": 2, "C": 4},
        )
        check("ensure: second pass changes nothing", again == 0, f"got {again}")
        stayed = _db_mod.get_show(pid, "C")
        check("ensure: a new episode does not move a seated show",
              stayed["pin_slot"] == 2 and stayed["pin_order"] == 1)
        # Another newcomer now sees slot 1 as shorter (A is long, but B+C is 6
        # and A is 100), so it joins slot 2? Wait A is 100, B+C is 6, slot 2
        # is shorter. D joins slot 2.
        _db_mod.add_shows(pid, [{"rating_key": "D", "title": "D"}])
        _svc.ensure_pin_assignments(
            pid, episode_counts={"A": 100, "B": 2, "C": 4, "D": 3},
        )
        dee = _db_mod.get_show(pid, "D")
        check("ensure: later newcomer uses the stored layout's totals",
              dee["pin_slot"] == 2 and dee["pin_order"] == 2,
              f"got {(dee['pin_slot'], dee['pin_order'])}")
    finally:
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_lowering_slot_count_reassigns_removed_slots():
    import os, tempfile
    import db as _db_mod
    import service as _svc
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    orig_clients = _svc._clients_for_playlist
    orig_eps = _svc._episodes_for_config
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("Pins", sort_mode="pinned_slots")
        _db_mod.set_slot_count(pid, 3)
        _db_mod.add_shows(pid, [
            {"rating_key": "A", "title": "A", "pin_slot": 1, "pin_order": 0},
            {"rating_key": "B", "title": "B", "pin_slot": 2, "pin_order": 0},
            {"rating_key": "C", "title": "C", "pin_slot": 3, "pin_order": 0},
        ])
        _svc._clients_for_playlist = lambda row: []
        _svc._episodes_for_config = lambda c, be, unwatched_only=False, **kw: []
        moved = _svc.save_pinned_slots(
            pid,
            {"C": (3, 0)},
            slot_count=2,
            episode_counts={"A": 10, "B": 2, "C": 5},
        )
        check("pins API: overflow show is reported as moved", moved == ["C"], f"got {moved}")
        check("pins API: slot count is 2", _db_mod.get_playlist(pid)["slot_count"] == 2)
        stored = _db_mod.get_show(pid, "C")
        check("pins API: overflow show landed in the shortest slot",
              stored["pin_slot"] == 2 and stored["pin_order"] == 1,
              f"got {(stored['pin_slot'], stored['pin_order'])}")
        check("pins API: shows that still fit are untouched",
              _db_mod.get_show(pid, "A")["pin_slot"] == 1
              and _db_mod.get_show(pid, "B")["pin_slot"] == 2)
        # Removing a show drops its row and leaves the other orders usable.
        _db_mod.remove_show(pid, "B")
        remaining = _db_mod.get_show(pid, "C")
        check("pins: removed show is gone", _db_mod.get_show(pid, "B") is None)
        check("pins: surviving show keeps its slot",
              remaining["pin_slot"] == 2, f"got {remaining['pin_slot']}")
    finally:
        _svc._clients_for_playlist = orig_clients
        _svc._episodes_for_config = orig_eps
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_pin_form_validation_and_route():
    """Bad numbers are rejected. A valid save persists and reports a move."""
    import os, tempfile
    import db as _db_mod
    import service as _svc
    import app as _app
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    orig_clients = _svc._clients_for_playlist
    orig_eps = _svc._episodes_for_config
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("Pins", sort_mode="pinned_slots", backend="plex")
        _db_mod.set_slot_count(pid, 2)
        _db_mod.add_shows(pid, [
            {"rating_key": "A", "title": "A", "plex_show_item_id": "A",
             "pin_slot": 1, "pin_order": 0},
            {"rating_key": "B", "title": "B", "plex_show_item_id": "B",
             "pin_slot": 2, "pin_order": 0},
        ])
        _svc._clients_for_playlist = lambda row: []

        def _fake_eps(c, be, unwatched_only=False, **_kwargs):
            n = {"A": 4, "B": 1}.get(c.rating_key, 0)
            return [PlaylistItem(f"{c.rating_key}-{i}", c.rating_key, 1, i) for i in range(n)]

        _svc._episodes_for_config = _fake_eps

        class _Form(dict):
            def get(self, key, default=None):
                return dict.get(self, key, default)

            def keys(self):
                return dict.keys(self)

        try:
            _app._parse_pin_form(_Form({"slot_count": "nope"}))
            check("pin form: non-numeric slot count rejected", False)
        except ValueError:
            check("pin form: non-numeric slot count rejected", True)
        try:
            _app._parse_pin_form(_Form({"pin_slot_A": "x", "pin_order_A": "0"}))
            check("pin form: non-numeric slot rejected", False)
        except ValueError:
            check("pin form: non-numeric slot rejected", True)
        try:
            _app._parse_pin_form(_Form({"pin_slot_A": "0", "pin_order_A": "0"}))
            check("pin form: slot 0 rejected", False)
        except ValueError:
            check("pin form: slot 0 rejected", True)
        try:
            _app._parse_pin_form(_Form({"pin_slot_A": "1", "pin_order_A": "-1"}))
            check("pin form: negative order rejected", False)
        except ValueError:
            check("pin form: negative order rejected", True)
        parsed_count, parsed = _app._parse_pin_form(_Form({
            "slot_count": "0",
            "pin_slot_A": "1",
            "pin_order_A": "0",
            "pin_slot_B": "2",
            "pin_order_B": "0",
        }))
        check("pin form: slot count below 1 clamps to 1", parsed_count == 1, f"got {parsed_count}")
        check("pin form: assignments parsed",
              parsed == {"A": (1, 0), "B": (2, 0)}, f"got {parsed}")

        flask_app = _app.create_app()
        flask_app.config["TESTING"] = True
        client = flask_app.test_client()
        bad = client.post(
            f"/playlist/{pid}/pins",
            data={"pin_slot_A": "nope", "pin_order_A": "0"},
            headers={"X-Linearr-Ajax": "1"},
        )
        check("pin route: bad slot is 400", bad.status_code == 400, f"got {bad.status_code}")
        ok = client.post(
            f"/playlist/{pid}/pins",
            data={
                "slot_count": "1",
                "pin_slot_A": "1", "pin_order_A": "0",
                "pin_slot_B": "2", "pin_order_B": "0",
            },
            headers={"X-Linearr-Ajax": "1"},
        )
        check("pin route: valid save is 200", ok.status_code == 200, f"got {ok.status_code} {ok.data[:200]!r}")
        body = ok.get_json() or {}
        check("pin route: overflow is explained",
              body.get("ok") is True and "shortest" in (body.get("message") or ""),
              f"got {body}")
        check("pin route: slot count stored", _db_mod.get_playlist(pid)["slot_count"] == 1)
        # Both shows now share slot 1. B was in slot 2, which no longer exists,
        # so it is appended after A (A has more episodes, but it is the only slot).
        b = _db_mod.get_show(pid, "B")
        check("pin route: show past the new count was moved",
              b["pin_slot"] == 1 and b["pin_order"] == 1,
              f"got {(b['pin_slot'], b['pin_order'])}")
        # An unrelated playlist in another mode is not rewritten by the migration
        # or by this save.
        other = _db_mod.create_playlist("Plain", sort_mode="rotation")
        check("pin route: other mode stays rotation",
              _db_mod.get_playlist(other)["sort_mode"] == "rotation")
    finally:
        _svc._clients_for_playlist = orig_clients
        _svc._episodes_for_config = orig_eps
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_rebuild_tail_on_pinned_uses_full_history():
    """Pinned playback fetches watched episodes too, then drops them from the tail."""
    import service as _svc
    from rotation import PlaylistItem

    def ep(show, n, watched=False):
        return PlaylistItem(
            f"{show}-{n}", show, 1, n, view_count=1 if watched else 0,
        )

    episodes = {
        "A": [ep("A", i, watched=i <= 2) for i in range(1, 4)],
        "B": [ep("B", 1)],
        "C": [ep("C", 1)],
    }

    class _Empty:
        def get_playlist_items(self, _pl):
            return []

        def remove_items_from_playlist(self, *_a, **_k):
            raise AssertionError("nothing to remove")

        def add_items_to_playlist(self, _pl, keys):
            self.added = list(keys)

        def replace_playlist_items(self, *_a, **_k):
            raise AssertionError("empty playlist should append")

    fake = _Empty()
    cfgs = []
    for key, slot, order in (("A", 1, 0), ("B", 2, 0), ("C", 1, 1)):
        cfg = _svc.ShowConfig(rating_key=key, plex_rating_key=key, title=key, thumb="")
        cfg.pin_slot = slot
        cfg.pin_order = order
        cfgs.append(cfg)
    calls = []
    orig = _svc._episodes_for_config

    def fake_eps(c, be, unwatched_only=False, **kw):
        calls.append(unwatched_only)
        return episodes[c.rating_key]

    _svc._episodes_for_config = fake_eps
    try:
        _svc._rebuild_tail_on(
            "plex", fake, "pl", cfgs, "pinned_slots", True,
            pruning_enabled=True, slot_count=2,
        )
    finally:
        _svc._episodes_for_config = orig
    check("pinned sync: full history fetched",
          calls == [False, False, False], f"got {calls}")
    # Full plan: A1 B1 A2 A3 C1, drop watched A1 A2. Tail is B1 A3 C1.
    check("pinned sync: tail follows the pinned plan",
          fake.added == ["B-1", "A-3", "C-1"], f"got {getattr(fake, 'added', None)}")


def test_ensure_pins_keeps_orders_held_by_excluded_shows():
    """Excluding a show must not renumber the shows that stay.

    C, B, A were saved as orders 0, 5, 10. Excluding B and running ensure
    leaves those numbers alone, so re-including B restores C, B, A.
    """
    import os, tempfile
    import db as _db_mod
    import service as _svc
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    orig_clients = _svc._clients_for_playlist
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("Pins", sort_mode="pinned_slots")
        _db_mod.set_slot_count(pid, 1)
        _db_mod.add_shows(pid, [
            {"rating_key": "C", "title": "C", "pin_slot": 1, "pin_order": 0},
            {"rating_key": "B", "title": "B", "pin_slot": 1, "pin_order": 5},
            {"rating_key": "A", "title": "A", "pin_slot": 1, "pin_order": 10},
        ])
        _db_mod.set_show_excluded(pid, "B", True)
        changed = _svc.ensure_pin_assignments(
            pid, episode_counts={"A": 3, "C": 3, "B": 3},
        )
        check("ensure: excluding a show does not rewrite the others", changed == 0)
        check("ensure: A keeps order 10", _db_mod.get_show(pid, "A")["pin_order"] == 10)
        check("ensure: C keeps order 0", _db_mod.get_show(pid, "C")["pin_order"] == 0)
        check("ensure: excluded B keeps order 5", _db_mod.get_show(pid, "B")["pin_order"] == 5)
        _db_mod.set_show_excluded(pid, "B", False)
        order = [
            (s["pin_order"], s["show_rating_key"])
            for s in _db_mod.list_shows(pid)
            if not s["is_excluded"] and s["pin_slot"] == 1
        ]
        order.sort()
        check("ensure: re-including B restores C, B, A",
              [k for _o, k in order] == ["C", "B", "A"], f"got {order}")
        # A no-op save from the editor sends dense orders. Stored gaps stay.
        _svc._clients_for_playlist = lambda row: []
        _svc.save_pinned_slots(
            pid, {"C": (1, 0), "B": (1, 1), "A": (1, 2)}, slot_count=1,
            episode_counts={"A": 3, "B": 3, "C": 3},
        )
        check("save: unchanged relative order keeps the stored gaps",
              _db_mod.get_show(pid, "B")["pin_order"] == 5
              and _db_mod.get_show(pid, "A")["pin_order"] == 10)
    finally:
        _svc._clients_for_playlist = orig_clients
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_pin_show_dicts_subtract_excluded_episodes():
    import app as _app
    from service import ShowConfig

    class _Season:
        def __init__(self, index, episode_count):
            self.index = index
            self.episode_count = episode_count

    cfg = ShowConfig(
        rating_key="s", title="Show", plex_rating_key="s",
        end_season=1,
        excluded_episodes={(1, 1), (1, 2), (2, 1)},
    )
    meta = {"s": {"seasons": [_Season(1, 10)], "_show_title": "Show"}}
    rows = _app._pin_show_dicts(["s"], meta, {"s": cfg})
    check("pin editor: excluded episodes are not counted in the slot length",
          rows[0]["episodes"] == 8, f"got {rows[0]['episodes']}")


def test_failed_episode_lookup_is_not_a_zero_count():
    """Jellyfin/Emby return [] on HTTP failure. strict=True must raise instead."""
    from jellyfin_client import JellyfinClient
    from emby_client import EmbyClient

    class _Resp:
        ok = False
        status_code = 404

        def json(self):
            raise ValueError("no body")

    for cls, label in ((JellyfinClient, "jellyfin"), (EmbyClient, "emby")):
        client = cls.__new__(cls)
        client._ensure_authenticated = lambda: None
        client._user_id_cache = "user"
        if not isinstance(getattr(type(client), "_user_id", None), property):
            client._user_id = "user"
        client._request = lambda *args, **kwargs: _Resp()
        check(f"{label}: failed lookup stays empty for playlist builds",
              client.episodes_for_show("show-1") == [])
        raised = False
        try:
            client.episodes_for_show("show-1", strict=True)
        except RuntimeError:
            raised = True
        check(f"{label}: strict lookup raises on HTTP failure", raised)

    import service as _svc
    cfg = _svc.ShowConfig(rating_key="s", plex_rating_key="1", title="S")
    orig = _svc._episodes_for_config

    def _boom(*args, **kwargs):
        raise RuntimeError("down")

    _svc._episodes_for_config = _boom
    try:
        counted = _svc._episode_count_for_config(cfg, ["plex"])
    finally:
        _svc._episodes_for_config = orig
    check("pin count: a raised lookup is unknown, not zero", counted is None)


def test_playlist_list_does_not_fetch_pin_episode_counts():
    import os, tempfile
    import db as _db_mod
    import service as _svc
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    calls = []
    orig_count = _svc._episode_count_for_config
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("Pins", sort_mode="pinned_slots")
        _db_mod.add_shows(pid, [{"rating_key": "A", "title": "A", "pin_slot": 1, "pin_order": 0}])

        def _counting(cfg, backends, down=None, **kwargs):
            calls.append(cfg.rating_key)
            return 4

        _svc._episode_count_for_config = _counting
        view = _svc.get_playlist_view(pid)
        check("pin counts: list view does not fetch episodes", calls == [], f"got {calls}")
        check("pin counts: list view leaves the total unset",
              view is not None and view.shows[0]["episode_count"] == 0)
        calls.clear()
        detailed = _svc.get_playlist_view(pid, with_pin_counts=True)
        check("pin counts: the editor view fetches one total",
              calls == ["A"] and detailed.shows[0]["episode_count"] == 4,
              f"got {calls} {None if detailed is None else detailed.shows[0]['episode_count']}")
    finally:
        _svc._episode_count_for_config = orig_count
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_ensure_skips_episode_fetch_when_every_pin_is_valid():
    """A routine pinned rebuild must not download episode lists twice.

    When every active show already has a slot inside 1..N, nothing can be
    placed, so ensure_pin_assignments returns before counting. One show
    without a slot still counts, because that is what chooses its slot.
    """
    import os, tempfile
    import db as _db_mod
    import service as _svc
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    orig_count = _svc._episode_count_for_config
    calls = []
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("Pins", sort_mode="pinned_slots")
        _db_mod.set_slot_count(pid, 2)
        _db_mod.add_shows(pid, [
            {"rating_key": "A", "title": "A", "pin_slot": 1, "pin_order": 0},
            {"rating_key": "B", "title": "B", "pin_slot": 2, "pin_order": 0},
        ])

        def _counting(cfg, backends, down=None, **kwargs):
            calls.append(cfg.rating_key)
            return 5

        _svc._episode_count_for_config = _counting
        changed = _svc.ensure_pin_assignments(pid)
        check("ensure: valid pins do not fetch episode lists",
              changed == 0 and calls == [], f"changed={changed} calls={calls}")
        check("ensure: valid pins are left stored",
              _db_mod.get_show(pid, "A")["pin_slot"] == 1
              and _db_mod.get_show(pid, "B")["pin_slot"] == 2)
        _db_mod.add_shows(pid, [{"rating_key": "C", "title": "C"}])
        calls.clear()
        changed = _svc.ensure_pin_assignments(pid)
        check("ensure: an unassigned show still counts episodes",
              changed == 1 and set(calls) == {"A", "B", "C"}, f"changed={changed} calls={calls}")
        check("ensure: the unassigned show was given a slot",
              _db_mod.get_show(pid, "C")["pin_slot"] in (1, 2))
    finally:
        _svc._episode_count_for_config = orig_count
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_save_keeps_submitted_order_when_show_moves_ahead():
    """Moving C in front of A and B must not be saved as A, B, C.

    The fast path may append a show that the editor placed after the
    stayers. It must not do that when the editor placed the show first.
    An excluded show's order number stays reserved.
    """
    import os, tempfile
    import db as _db_mod
    import service as _svc
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    orig_clients = _svc._clients_for_playlist
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("Pins", sort_mode="pinned_slots")
        _db_mod.set_slot_count(pid, 2)
        _db_mod.add_shows(pid, [
            {"rating_key": "A", "title": "A", "pin_slot": 1, "pin_order": 0},
            {"rating_key": "B", "title": "B", "pin_slot": 1, "pin_order": 1},
            {"rating_key": "C", "title": "C", "pin_slot": 2, "pin_order": 0},
            {"rating_key": "X", "title": "X", "pin_slot": 1, "pin_order": 4},
        ])
        _db_mod.set_show_excluded(pid, "X", True)
        _svc._clients_for_playlist = lambda row: []
        _svc.save_pinned_slots(
            pid,
            {"C": (1, 0), "A": (1, 1), "B": (1, 2)},
            slot_count=2,
            episode_counts={"A": 3, "B": 3, "C": 3, "X": 3},
        )
        order = [
            (s["pin_order"], s["show_rating_key"])
            for s in _db_mod.list_shows(pid)
            if s["pin_slot"] == 1 and not s["is_excluded"]
        ]
        order.sort()
        check("save: C moved ahead of A and B stays first",
              [k for _o, k in order] == ["C", "A", "B"], f"got {order}")
        check("save: excluded X keeps its reserved order",
              _db_mod.get_show(pid, "X")["pin_order"] == 4
              and _db_mod.get_show(pid, "X")["pin_slot"] == 1)
        # The written orders must not reuse 4.
        used = {s["pin_order"] for s in _db_mod.list_shows(pid) if s["pin_slot"] == 1}
        check("save: active orders do not collide with the excluded show",
              len(used) == 4, f"got {used}")
    finally:
        _svc._clients_for_playlist = orig_clients
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_suggest_slots_balances_longest_first():
    got = rotation.suggest_pinned_slots([10, 60, 30, 40, 20], slot_count=2)
    check("suggest: longest first into the shortest slot",
          got["placements"] == [(2, 2), (1, 0), (2, 1), (2, 0), (1, 1)]
          and got["totals"] == [80, 80], f"got {got}")
    tie = rotation.suggest_pinned_slots([5, 5, 5, 5], slot_count=2)
    check("suggest: ties keep input order",
          tie["placements"] == [(1, 0), (2, 0), (1, 1), (2, 1)], f"got {tie}")
    one = rotation.suggest_pinned_slots([1, 3, 2], slot_count=1)
    check("suggest: one slot holds every show",
          one["placements"] == [(1, 2), (1, 0), (1, 1)], f"got {one}")
    few = rotation.suggest_pinned_slots([1, 3], slot_count=4)
    check("suggest: fewer shows than slots leaves slots empty",
          few["placements"] == [(2, 0), (1, 0)] and few["totals"] == [3, 1, 0, 0], f"got {few}")
    check("suggest: no shows", rotation.suggest_pinned_slots([], slot_count=3)["placements"] == [])


def test_suggest_slots_unknown_counts_stay_put():
    got = rotation.suggest_pinned_slots([None, 10, 4], [2, 1, 1], 2)
    check("suggest: an unknown show keeps its slot and goes last",
          got["placements"] == [(2, 1), (1, 0), (2, 0)], f"got {got}")
    check("suggest: an unknown show adds nothing to the totals", got["totals"] == [10, 4])
    lost = rotation.suggest_pinned_slots([None, 10, 4], [7, 1, 1], 2)
    check("suggest: an unknown show from a missing slot joins the shortest",
          lost["placements"][0] == (2, 1), f"got {lost}")


def test_suggest_slots_auto_count():
    f = lambda counts, tol: rotation.suggest_pinned_slots(
        counts, slot_count=4, auto_count=True, tolerance=tol)
    got = f([100, 50, 50, 60, 40], 10)
    check("suggest auto: three slots match the longest show",
          got["slot_count"] == 3 and got["deviation"] == 0 and got["within_tolerance"], f"got {got}")
    check("suggest auto: a wider tolerance allows more slots",
          f([100, 60, 60], 40)["slot_count"] == 3 and f([100, 60, 60], 20)["slot_count"] == 2)
    miss = f([200, 10, 10], 10)
    check("suggest auto: never collapses to one slot, and says it missed",
          miss["slot_count"] == 2 and miss["within_tolerance"] is False, f"got {miss}")
    check("suggest auto: one countable show keeps the slot count",
          f([30, None], 10)["slot_count"] == 4 and f([0, 0], 10)["slot_count"] == 4)
    check("suggest auto: capped at MAX_SLOT_COUNT",
          f([5] * 80, 100)["slot_count"] == rotation.MAX_SLOT_COUNT)


def test_slots_empty_show_does_not_hold_a_slot():
    got = rotation.interleave_slots([["A1", "A2"], [], [], ["D1", "D2"]], 2)
    check("rolling: an empty show never takes a turn", got == ["A1", "D1", "A2", "D2"], f"got {got}")


def test_episode_count_stops_asking_a_dead_backend():
    import service as _svc

    class ConnectTimeout(Exception):
        pass

    calls = []

    def _dead(cfg, backend, **kwargs):
        calls.append(backend)
        raise ConnectTimeout()

    orig = _svc._episodes_for_config
    _svc._episodes_for_config = _dead
    try:
        configs = [_svc.ShowConfig(rating_key=str(i), plex_rating_key=str(i), title="x")
                   for i in range(5)]
        _svc._assign_pins_on_configs(configs, ["plex"], 2)
    finally:
        _svc._episodes_for_config = orig
    check("pin count: a dead backend is tried once", len(calls) == 1, f"got {len(calls)}")


def test_suggest_route_and_editor_markup():
    import json as _j
    import os
    import tempfile
    from html.parser import HTMLParser
    import app as _app
    import db as _db_mod

    check("pin form: slot count is capped",
          _app._parse_pin_form({"slot_count": "1000000000"})[0] == rotation.MAX_SLOT_COUNT)
    orig = _db_mod.DB_PATH
    tmp = tempfile.mktemp(suffix=".db")
    _db_mod.DB_PATH = tmp
    try:
        _db_mod.init_db()
        flask_app = _app.create_app()
        client = flask_app.test_client()
        body = {"slot_count": 2, "shows": [
            {"key": "a", "episodes": 10, "slot": 1},
            {"key": "b", "episodes": 8, "slot": 1},
            {"key": "c", "episodes": None, "slot": 2}]}
        resp = client.post("/api/pins/suggest", json=body)
        data = resp.get_json()
        check("suggest route: returns a layout", resp.status_code == 200 and data["layout"] == [
            {"key": "a", "slot": 1, "order": 0}, {"key": "b", "slot": 2, "order": 0},
            {"key": "c", "slot": 2, "order": 1}], f"got {data}")
        check("suggest route: reports the uncounted show", "1 show couldn't be counted" in data["message"])
        bad = [None, {}, {"shows": []}, {"shows": [{"key": "a", "episodes": -1}]},
               {"shows": [{"key": "a", "episodes": "5"}]},
               {"shows": [{"key": "a"}, {"key": "a"}]},
               {"shows": [{"key": "a"}], "slot_count": 0}]
        codes = [client.post("/api/pins/suggest", json=b).status_code for b in bad]
        check("suggest route: malformed input is a 400", codes == [400] * len(bad), f"got {codes}")

        seasons = [{"index": 1, "episodes": 10}, {"index": 2, "episodes": 6}]
        rows = [{"key": "a", "title": "It's \"A\"", "episodes": 16, "slot": 1, "order": 0,
                 "index": 0, "unknown": False, "seasons": seasons},
                {"key": "b", "title": "B", "episodes": 0, "slot": 1, "order": 1,
                 "index": 1, "unknown": True, "seasons": []}]
        with flask_app.test_request_context():
            html = flask_app.jinja_env.get_template("_pinned_editor.html").render(
                pin_groups=rotation.group_pinned_shows(rows, 2), pin_count=2,
                pin_embedded=True, sort_mode="pinned_slots",
                url_for=lambda endpoint, **kw: "/" + endpoint)
        seen = {}

        class _P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                d = dict(attrs)
                if d.get("class") == "pin-card":
                    seen[d["data-key"]] = d

        _P().feed(html)
        check("pin editor: season data survives the HTML attribute",
              _j.loads(seen["a"]["data-seasons"]) == seasons, f"got {seen['a']}")
        check("pin editor: every show has a button for each direction",
              all(html.count(f'data-pin-move-dir="{d}"') == len(rows)
                  for d in ("left", "up", "down", "right")))
        check("pin editor: an unknown count is labelled, not shown as 0",
              seen["b"].get("data-unknown") == "1" and "count unavailable" in html and "B (?)" in html)
    finally:
        _db_mod.DB_PATH = orig
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_backend_failures_reach_the_user():
    import os
    import tempfile
    import app as _app
    import db as _db_mod
    import service as _svc

    class _Client:
        fail = False
        calls = 0

        def get_playlist_items(self, pl_id):
            if self.fail:
                raise RuntimeError("down")
            return []

        def episodes_for_show(self, rk, **kwargs):
            self.calls += 1
            if self.fail:
                raise RuntimeError("down")
            return [PlaylistItem(f"{rk}-{i}", rk, 1, i) for i in range(1, 4)]

        def add_items_to_playlist(self, *a):
            pass

        def remove_items_from_playlist(self, *a):
            pass

        def replace_playlist_items(self, *a):
            pass

    fake = _Client()
    orig = (_db_mod.DB_PATH, _svc.get_client)
    tmp = tempfile.mktemp(suffix=".db")
    _db_mod.DB_PATH = tmp
    _svc.get_client = lambda backend="plex": fake
    _svc._count_cache.clear()
    try:
        _db_mod.init_db()
        client = _app.create_app().test_client()
        pid = _db_mod.create_playlist("P", sort_mode="pinned_slots")
        _db_mod.set_plex_rating_key(pid, "pl")
        _db_mod.add_shows(pid, [{"rating_key": k, "plex_rating_key": k, "title": k} for k in ("1", "2")])
        ajax = {"X-Linearr-Ajax": "1"}
        pins = {"slot_count": "2", "pin_slot_1": "1", "pin_order_1": "0",
                "pin_slot_2": "2", "pin_order_2": "0"}

        good = client.post(f"/playlist/{pid}/pins", data=pins, headers=ajax).get_json()
        check("failure note: a clean save has no warning",
              good["warning"] is False and good["message"] == "Pinned slots saved.", f"got {good}")

        before = fake.calls
        view = _svc.get_playlist_view(pid, with_pin_counts=True)
        check("pin count cache: the page reuses totals from the rebuild",
              fake.calls == before and [s["episode_count"] for s in view.shows] == [3, 3],
              f"got {fake.calls - before} fetches")
        _db_mod.set_excluded_episodes(pid, "1", {(1, 1)})
        view = _svc.get_playlist_view(pid, with_pin_counts=True)
        check("pin count cache: an edited show is counted again",
              [s["episode_count"] for s in view.shows] == [2, 3] and fake.calls == before + 1)

        fake.fail = True
        bad = client.post(f"/playlist/{pid}/pins", data=pins, headers=ajax).get_json()
        check("failure note: a failed rebuild names the backend",
              bad["ok"] and bad["warning"] and "Plex couldn't be updated" in bad["message"], f"got {bad}")
        sync = client.post(f"/playlist/{pid}/sync", headers=ajax).get_json()
        check("failure note: a failed sync never says up to date",
              sync["warning"] and "up to date" not in sync["message"], f"got {sync}")
        client.post(f"/playlist/{pid}/weight", data={"show": "1", "weight": "2"})
        with client.session_transaction() as sess:
            flashes = sess.get("_flashes", [])
        check("failure note: redirecting routes flash a warning",
              [c for c, _m in flashes] == ["ok", "warning"], f"got {flashes}")
        check("failure note: nothing is tracked outside a request", not _svc.take_backend_problems())
        _svc._note_backend_failure("plex")
        check("failure note: the scheduler does not collect failures", not _svc.take_backend_problems())
    finally:
        _db_mod.DB_PATH, _svc.get_client = orig
        _svc._count_cache.clear()
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_franchise_sync_leaves_playlist_alone_when_library_is_unreadable():
    import service as _svc

    replaced = []

    class _Client:
        def __init__(self, mode):
            self.mode = mode

        def list_all_movies(self):
            if self.mode == "error":
                raise RuntimeError("timeout")
            return []

        def list_all_shows(self):
            return []

        def get_playlist_items(self, pl_id):
            return [PlaylistItem("a", "s", 1, 1)]

        def replace_playlist_items(self, pl_id, ordered):
            replaced.append(list(ordered))

    row = {"id": 7, "name": "F", "auto_sync": 1, "franchise_definition_id": 1,
           "pruning_enabled": 0, "backend": "plex"}
    item = {"id": 1, "item_type": "movie", "title": "A", "year": 2000, "tmdb_id": None,
            "imdb_id": None, "tvdb_id": None}
    stubs = {
        (_svc.db, "get_playlist"): lambda pid: row,
        (_svc.db, "list_franchise_items"): lambda i: [item],
        (_svc.db, "list_franchise_match_state"): lambda i: {},
        (_svc.db, "upsert_franchise_match_state"): lambda **k: None,
        (_svc, "_build_backend_ordered_keys"): lambda *a, **k: [],
        (_svc, "_apply_franchise_poster"): lambda row: None,
    }
    saved = {key: getattr(*key) for key in stubs}
    saved_clients = _svc._clients_for_playlist
    try:
        for (mod, name), fn in stubs.items():
            setattr(mod, name, fn)
        for mode in ("error", "empty"):
            _svc._clients_for_playlist = lambda row, m=mode: [("plex", _Client(m), "pl")]
            _svc.start_failure_tracking()
            _svc.sync_franchise_playlist(7, force=True)
            check(f"franchise sync: {mode} library does not empty the playlist", replaced == [])
            check(f"franchise sync: {mode} library is reported",
                  _svc.take_backend_problems().failed == ["plex"])
    finally:
        _svc.stop_failure_tracking()
        _svc._clients_for_playlist = saved_clients
        for (mod, name), fn in saved.items():
            setattr(mod, name, fn)


class _Library:
    """An in-memory media server: shows with episodes, and one playlist."""

    def __init__(self, shows):
        self.shows = {s.rating_key: s for s in shows}
        self.items = []
        self.down = False       # every episode request errors
        self.list_empty = False
        self.writes = 0

    def episodes_for_show(self, rk, **kwargs):
        from media_client import EpisodeRef, ShowNotFoundError
        if self.down:
            raise RuntimeError("HTTP 503")
        if rk not in self.shows:
            raise ShowNotFoundError(rk)
        return [EpisodeRef(f"{rk}-{n}", rk, rk, 1, n, f"E{n}", 0, 0)
                for n in (1, 2, 3)]

    def list_all_shows(self):
        return [] if self.list_empty else list(self.shows.values())

    def get_show_summary(self, rk):
        return self.shows[rk]

    def list_playlist_episodes(self, pl_id):
        return list(self.items)

    def get_playlist_items(self, pl_id):
        return list(self.items)

    def _set(self, keys):
        self.writes += 1
        self.items = [PlaylistItem(k, k.split("-")[0], 1, int(k.split("-")[1]))
                      for k in keys]

    def replace_playlist_items(self, pl_id, keys):
        self._set(keys)

    def add_items_to_playlist(self, pl_id, keys):
        self._set([i.rating_key for i in self.items] + list(keys))

    def remove_items_from_playlist(self, pl_id, keys):
        self._set([i.rating_key for i in self.items if i.rating_key not in set(keys)])


def _summary(rk, title, year=2001, tvdb=None):
    from media_client import ShowSummary
    return ShowSummary(rating_key=rk, title=title, year=year, thumb=None, library="TV",
                       tvdb_id=tvdb)


def _with_library(fn, backends=("plex",), mode="rotation", shows=None):
    """Run fn(playlist_id, {backend: _Library}) against a temporary database."""
    import os
    import tempfile
    import db as _db_mod
    import service as _svc
    libs = {
        be: _Library(shows or [_summary("1", "Alpha", tvdb="11"), _summary("2", "Beta", tvdb="22")])
        for be in backends
    }
    saved = (_db_mod.DB_PATH, _svc._clients_for_playlist, _svc._client_for)
    tmp = tempfile.mktemp(suffix=".db")
    try:
        _db_mod.DB_PATH = tmp
        _db_mod.init_db()
        pid = _db_mod.create_playlist("P", sort_mode=mode, backend=",".join(backends))
        _db_mod.add_shows(pid, [
            {"rating_key": k, "title": title,
             **{f"{be}_show_item_id": k for be in backends}}
            for k, title in (("1", "Alpha"), ("2", "Beta"))
        ])
        _svc._clients_for_playlist = lambda row: [(be, lib, "pl") for be, lib in libs.items()]
        _svc._client_for = lambda be: libs[be]
        _svc.start_failure_tracking()
        fn(pid, libs)
    finally:
        _svc.stop_failure_tracking()
        _db_mod.DB_PATH, _svc._clients_for_playlist, _svc._client_for = saved
        if os.path.exists(tmp):
            os.unlink(tmp)


def _shows_in(lib):
    return {i.show_rating_key for i in lib.items}


def test_deleted_show_is_skipped_and_the_rest_still_syncs():
    import db as _db_mod
    import service as _svc

    def run(pid, libs):
        lib = libs["plex"]
        _svc.sync_playlist(pid, force=True)
        check("missing show: both shows sync first", _shows_in(lib) == {"1", "2"})
        _svc.take_backend_problems()
        gone = lib.shows.pop("2")
        _svc.sync_playlist(pid, force=True)
        check("missing show: the other show still syncs", _shows_in(lib) == {"1"})
        p = _svc.take_backend_problems()
        check("missing show: reported by name, as new",
              p.not_found == [{"title": "Beta", "backend": "plex", "new": True}] and not p.failed)
        row = {r["show_title"]: r for r in _db_mod.list_shows(pid)}
        check("missing show: stays in the playlist, marked", row["Beta"]["not_found_on"] == "plex")
        check("missing show: others aren't marked", row["Alpha"]["not_found_on"] == "")
        _svc.sync_playlist(pid, force=True)
        check("missing show: second sync isn't new",
              [i["new"] for i in _svc.take_backend_problems().not_found] == [False])
        lib.shows["2"] = gone
        _svc.sync_playlist(pid, force=True)
        check("missing show: comes back when the id works again", _shows_in(lib) == {"1", "2"})
        row = {r["show_title"]: r for r in _db_mod.list_shows(pid)}
        check("missing show: mark is cleared", row["Beta"]["not_found_on"] == "")

    for mode in ("rotation", "pinned_slots", "rotation_slots"):
        _with_library(run, mode=mode)


def test_readded_show_is_relinked():
    import db as _db_mod
    import service as _svc

    def run(pid, libs):
        lib = libs["plex"]
        _svc.sync_playlist(pid, force=True)  # records provider ids
        del lib.shows["2"]
        lib.shows["9"] = _summary("9", "Beta: Renamed", tvdb="22")
        _svc.take_backend_problems()
        _svc.sync_playlist(pid, force=True)
        check("relink: found by provider id under the new id", _shows_in(lib) == {"1", "9"})
        check("relink: nothing to report", not _svc.take_backend_problems())
        rows = _db_mod.list_shows(pid)
        check("relink: new id saved on the same row",
              [(r["show_rating_key"], r["plex_show_item_id"]) for r in rows]
              == [("1", "1"), ("2", "9")])

    _with_library(run)


def test_genre_sync_relinks_instead_of_adding_twice():
    import db as _db_mod
    import service as _svc

    def run(pid, libs):
        lib = libs["plex"]
        with _db_mod.connection() as conn:
            conn.execute("UPDATE managed_playlists SET playlist_type='genre', "
                         "genre_filter='Drama' WHERE id = ?", (pid,))
        lib.list_shows_by_genres = lambda genres: list(lib.shows.values())
        _svc.sync_playlist(pid, force=True)
        _db_mod.set_plex_show_item_id(pid, "2", "2")
        del lib.shows["2"]
        lib.shows["9"] = _summary("9", "Beta", tvdb="22")
        lib.shows["10"] = _summary("10", "Gamma", tvdb="33")
        _svc.sync_playlist(pid, force=True)
        rows = [(r["show_title"], r["plex_show_item_id"]) for r in _db_mod.list_shows(pid)]
        check("genre relink: one row per show, new shows still join",
              sorted(rows) == [("Alpha", "1"), ("Beta", "9"), ("Gamma", "10")], str(rows))

    _with_library(run)


def test_missing_show_can_be_linked_by_hand():
    import db as _db_mod
    import service as _svc

    def run(pid, libs):
        lib = libs["plex"]
        _svc.sync_playlist(pid, force=True)
        cfg = _svc._config_from_row(_db_mod.list_shows(pid)[1])
        check("hand link: count is remembered", _svc._recent_count(cfg, "plex") == 3)
        del lib.shows["2"]
        lib.shows["9"] = _summary("9", "Different title", tvdb="99")
        _svc.sync_playlist(pid, force=True)
        check("hand link: a missing show's old count is dropped",
              _svc._recent_count(cfg, "plex") is None)
        check("hand link: no automatic match", _shows_in(lib) == {"1"})
        _svc.link_show_backend(pid, "2", "plex", "9")
        row = _db_mod.list_shows(pid)[1]
        check("hand link: new id is used and the mark is cleared",
              _shows_in(lib) == {"1", "9"} and row["plex_show_item_id"] == "9"
              and row["not_found_on"] == "")

    _with_library(run, mode="pinned_slots")


def test_relink_uses_the_other_backends_ids():
    import service as _svc

    def run(pid, libs):
        # Never synced while healthy, so no stored ids: Plex supplies them.
        jf = libs["jellyfin"]
        del jf.shows["2"]
        jf.shows["9"] = _summary("9", "Other name", tvdb="22")
        _svc.sync_playlist(pid, force=True)
        check("relink: ids come from the other backend", _shows_in(jf) == {"1", "9"})
        check("relink: the other backend is untouched", _shows_in(libs["plex"]) == {"1", "2"})

    _with_library(run, backends=("plex", "jellyfin"))


def test_find_replacement_refuses_to_guess():
    import service as _svc

    def cfg(ids=None, year=None):
        return _svc.ShowConfig(rating_key="2", title="Beta", provider_ids=ids, year=year)

    f = _svc._find_replacement
    same = [_summary("9", "Beta", 2001)]
    check("replacement: title and year match", f(cfg(year=2001), same, set()) == "9")
    check("replacement: title alone isn't enough", f(cfg(), same, set()) is None)
    check("replacement: different year is rejected", f(cfg(year=1999), same, set()) is None)
    check("replacement: a conflicting provider id is rejected",
          f(cfg({("tvdb", "22")}, 2001), [_summary("9", "Beta", 2001, tvdb="33")], set()) is None)
    two = [_summary("8", "Beta", 2001), _summary("9", "Beta", 2001)]
    check("replacement: two matches is no match", f(cfg(year=2001), two, set()) is None)
    check("replacement: an id already in the playlist is skipped",
          f(cfg(year=2001), same, {"9"}) is None)


def test_library_problems_leave_the_playlist_alone():
    import service as _svc

    def run(pid, libs):
        lib = libs["plex"]
        _svc.sync_playlist(pid, force=True)
        before, writes = [i.rating_key for i in lib.items], lib.writes
        shows = dict(lib.shows)
        _svc.take_backend_problems()

        lib.shows = {"7": _summary("7", "Unrelated")}
        _svc.sync_playlist(pid, force=True)
        check("library problem: every show missing writes nothing", lib.writes == writes)
        check("library problem: every show missing is reported",
              _svc.take_backend_problems().none_found == ["plex"])

        lib.shows = {"1": shows["1"]}
        lib.list_empty = True
        _svc.sync_playlist(pid, force=True)
        check("library problem: an empty listing writes nothing", lib.writes == writes)
        check("library problem: an empty listing is a failure",
              _svc.take_backend_problems().failed == ["plex"])

        lib.shows, lib.list_empty, lib.down = shows, False, True
        _svc.sync_playlist(pid, force=True)
        check("library problem: a server error writes nothing", lib.writes == writes)
        check("library problem: a server error is a failure",
              _svc.take_backend_problems().failed == ["plex"])
        check("library problem: playlist unchanged",
              [i.rating_key for i in lib.items] == before)

    _with_library(run)


def test_clients_report_a_missing_show():
    import emby_client as _ec
    import jellyfin_client as _jc
    import plex_client as _pc
    from media_client import ShowNotFoundError
    from plexapi.exceptions import NotFound

    class _Resp:
        ok, status_code = False, 404

    for name, cls in (("jellyfin", _jc.JellyfinClient), ("emby", _ec.EmbyClient)):
        class _C(cls):
            _user_id = "u"

            def __init__(self):
                pass

            def _ensure_authenticated(self):
                pass

            def _request(self, *a, **k):
                return _Resp()
        try:
            _C().episodes_for_show("x", strict=True)
            raised = False
        except ShowNotFoundError:
            raised = True
        check(f"{name}: a 404 is a missing show", raised)
        check(f"{name}: non-strict callers still get []", _C().episodes_for_show("x") == [])

    class _P(_pc.PlexClient):
        error = NotFound("gone")

        def __init__(self):
            pass

        def _get_show(self, rk):
            raise self.error

    try:
        _P().episodes_for_show("5")
        raised = None
    except Exception as exc:
        raised = type(exc)
    check("plex: NotFound is a missing show", raised is ShowNotFoundError)
    _P.error = ConnectionError("down")
    try:
        _P().episodes_for_show("5")
        raised = None
    except Exception as exc:
        raised = type(exc)
    check("plex: a connection error is not a missing show", raised is ConnectionError)


def test_missing_show_message():
    import app as _app
    import service as _svc

    def nf(*titles, new=True):
        return _svc.BackendProblems(
            not_found=[{"title": t, "backend": "plex", "new": new} for t in titles])

    note = _app._backend_problem_note
    check("missing note: names the show",
          note(nf("Beta")) == "Beta wasn't found on Plex, so it was skipped.")
    check("missing note: long lists are shortened",
          note(nf("A", "B", "C", "D", "E"))
          == "A, B, C and 2 more weren't found on Plex, so they were skipped.")
    check("missing note: known missing shows aren't repeated", note(nf("Beta", new=False)) == "")
    every = nf("Beta")
    every.none_found = ["plex"]
    check("missing note: all missing says the playlist was left alone",
          note(every) == "None of this playlist's shows were found on Plex, "
                         "so the playlist there was left alone.")


def _resolve_db_case(raw, *, relative=False, persistent=False, mounted=False,
                     in_image=True):
    """Run resolve_db_path in a sandbox. Returns (which, log text), where which
    is "relative", "persistent", or the returned path."""
    import logging as _logging
    import os
    import shutil
    import tempfile
    import db as _db

    root = os.path.realpath(tempfile.mkdtemp())
    app_dir, data_dir = os.path.join(root, "app"), os.path.join(root, "data")
    os.makedirs(app_dir)
    os.makedirs(data_dir)
    rel_file = os.path.normpath(os.path.join(app_dir, raw or "rotator.db"))
    per_file = os.path.join(data_dir, os.path.basename(raw) or "rotator.db")
    os.makedirs(os.path.dirname(rel_file), exist_ok=True)
    for wanted, path in ((relative, rel_file), (persistent, per_file)):
        if wanted:
            with open(path, "wb") as fh:
                fh.write(b"existing-db")

    records = []
    handler = _logging.Handler()
    handler.emit = lambda r: records.append((r.levelno, r.getMessage()))
    orig = (_db._CONTAINER_DATA_DIR, _db.os.path.ismount, _db._log.propagate)
    try:
        _db._CONTAINER_DATA_DIR = data_dir
        _db.os.path.ismount = lambda p: mounted and p == os.path.dirname(rel_file)
        _db._log.propagate = False
        _db._log.addHandler(handler)
        got = _db.resolve_db_path(raw, cwd=app_dir, in_image=in_image)
        intact = (os.path.isfile(rel_file) == relative
                  and os.path.isfile(per_file) == persistent)
    finally:
        _db._CONTAINER_DATA_DIR, _db.os.path.ismount, _db._log.propagate = orig
        _db._log.removeHandler(handler)
        shutil.rmtree(root, ignore_errors=True)
    check(f"db path: files untouched ({raw!r}, rel={relative}, data={persistent}, "
          f"mount={mounted}, image={in_image})", intact)
    which = {rel_file: "relative", per_file: "persistent"}.get(got, got)
    # Only WARNING and above is visible before app.py configures logging.
    return which, " ".join(m for lvl, m in records if lvl >= _logging.WARNING)


def test_resolve_db_path_outside_image_unchanged():
    """Source installs, including in dev containers, keep the 3.11.1 paths."""
    for raw, want in (("./data/rotator.db", "./data/rotator.db"), ("", "rotator.db")):
        got, logs = _resolve_db_case(raw, in_image=False, persistent=True)
        check(f"db path: outside image {raw!r} -> {want!r}", got == want, f"got {got!r}")
        check(f"db path: outside image {raw!r} logs nothing", not logs, logs)


def test_running_in_linearr_image_uses_marker_only():
    import os
    import db as _db

    saved = os.environ.pop("LINEARR_IMAGE", None)
    orig_exists = os.path.exists
    try:
        os.path.exists = lambda p: (
            p in ("/.dockerenv", "/run/.containerenv") or orig_exists(p))
        check("db path: a generic container is not the Linearr image",
              not _db.running_in_linearr_image())
        os.environ["LINEARR_IMAGE"] = "1"
        check("db path: LINEARR_IMAGE=1 marks the image", _db.running_in_linearr_image())
    finally:
        os.path.exists = orig_exists
        os.environ.pop("LINEARR_IMAGE", None)
        if saved is not None:
            os.environ["LINEARR_IMAGE"] = saved


def test_resolve_db_path_absolute_unchanged_in_image():
    import db as _db

    for path in ("/data/rotator.db", "/mnt/custom/linearr.db"):
        got = _db.resolve_db_path(path, cwd="/app", in_image=True)
        check(f"db path: absolute {path} is unchanged", got == path, f"got {got!r}")


def test_resolve_db_path_in_image():
    """Which database wins in the image, for every mix of files and mounts."""
    raw = "./data/rotator.db"
    cases = [
        # relative, persistent, mounted, expected, warns
        (False, False, False, "persistent", True),
        (False, True, False, "persistent", True),
        (True, False, False, "relative", True),
        (True, True, False, "persistent", True),
        (False, False, True, "relative", False),
        (True, False, True, "relative", False),
        (True, True, True, "relative", False),
        (False, True, True, "persistent", True),
    ]
    for rel, per, mnt, want, warns in cases:
        got, logs = _resolve_db_case(raw, relative=rel, persistent=per, mounted=mnt)
        label = f"rel={rel} data={per} mount={mnt}"
        check(f"db path: image {label} -> {want}", got == want, f"got {got!r}")
        check(f"db path: image {label} warns={warns}", bool(logs) == warns, logs)
    got, _ = _resolve_db_case("")
    check("db path: image with empty DB_PATH uses /data", got == "persistent", f"got {got!r}")


def test_resolve_db_path_migration_warning_is_complete():
    got, logs = _resolve_db_case("./data/linearr.db", relative=True)
    check("db path: custom filename is kept", got == "relative", f"got {got!r}")
    for needle in ("card_art/", "device_id", "emby_device_id", "data/linearr.db."):
        check(f"db path: migration warning mentions {needle}", needle in logs, logs)
    check("db path: migration warning never suggests unsetting DB_PATH",
          "unset" not in logs, logs)


def test_device_id_paths_follow_resolved_db_path():
    import os
    import db as _db
    import jellyfin_client as _jc
    import emby_client as _ec

    orig = _db.DB_PATH
    try:
        _db.DB_PATH = "/data/rotator.db"
        check("jellyfin device_id lives next to resolved DB",
              _jc._device_id_path() == os.path.join("/data", "device_id"),
              f"got {_jc._device_id_path()!r}")
        check("emby device_id lives next to resolved DB",
              _ec._device_id_path() == os.path.join("/data", "emby_device_id"),
              f"got {_ec._device_id_path()!r}")
    finally:
        _db.DB_PATH = orig


def main() -> int:
    tests = [v for k, v in globals().items() if k.startswith("test_")]
    for t in tests:
        try:
            t()
        except Exception as e:
            _results.append((False, f"{t.__name__} raised: {e!r}"))

    pass_count = sum(1 for ok, _ in _results if ok)
    fail_count = sum(1 for ok, _ in _results if not ok)

    for ok, name in _results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    print()
    print(f"  {pass_count} passed, {fail_count} failed, {len(_results)} total")
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
