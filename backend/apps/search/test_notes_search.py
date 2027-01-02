from .notes_search import NoteRecord, search_notes


def test_matches_title_and_body_with_stemming_and_highlights():
    notes = [
        NoteRecord("n1", "u1", "Indexing Notes", "Postgres supports fast searches."),
        NoteRecord("n2", "u1", "Cooking", "Making pasta tonight."),
    ]
    results = search_notes(notes, user_id="u1", query="search")
    assert len(results) == 1
    assert results[0]["note_id"] == "n1"
    assert "<mark>searches</mark>" in results[0]["body_snippet"]


def test_ranks_title_matches_above_body_only_matches():
    notes = [
        NoteRecord("body-only", "u1", "General", "Learning django migrations."),
        NoteRecord(
            "title-match", "u1", "Django Guide", "Django indexes and django views."
        ),
    ]
    results = search_notes(notes, user_id="u1", query="django")
    assert [r["note_id"] for r in results] == ["title-match", "body-only"]
    assert results[0]["rank"] > results[1]["rank"]


def test_scopes_results_per_user_and_excludes_soft_deleted():
    notes = [
        NoteRecord("mine", "u1", "Python Tips", "Use pytest fixtures."),
        NoteRecord(
            "deleted", "u1", "Python Old", "Deleted pytest note.", is_deleted=True
        ),
        NoteRecord("other-user", "u2", "Python Secret", "Private pytest note."),
    ]
    results = search_notes(notes, user_id="u1", query="pytest")
    assert [r["note_id"] for r in results] == ["mine"]
