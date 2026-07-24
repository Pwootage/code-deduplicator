import json

from code_deduplicator.manifest import Manifest, content_hash


def test_content_hash_stable_and_sensitive_to_content():
    a = content_hash("foo();\n")
    b = content_hash("foo();\n")
    c = content_hash("bar();\n")
    assert a == b
    assert a != c


def test_content_hash_is_not_pythons_builtin_hash():
    # sha256 hex digests are 64 hex chars; builtin hash() gives a small int.
    h = content_hash("x")
    assert isinstance(h, str)
    assert len(h) == 64
    assert all(c in "0123456789abcdef" for c in h)


def test_register_and_lookup_by_hash_and_filename():
    m = Manifest()
    h = content_hash("snippet text\n")
    m.register(h, "incl/some_name.incl")
    assert m.filename_for(h) == "incl/some_name.incl"
    assert m.hash_for_filename("incl/some_name.incl") == h
    assert m.filename_for("unknown") is None
    assert m.hash_for_filename("unknown.incl") is None


def test_filenames_returns_all_registered_filenames():
    m = Manifest()
    m.register(content_hash("a"), "incl/a.incl")
    m.register(content_hash("b"), "incl/b.incl")
    assert m.filenames() == {"incl/a.incl", "incl/b.incl"}


def test_is_current_true_when_content_matches():
    m = Manifest()
    text = "int a = 1;\nint b = 2;\n"
    m.register(content_hash(text), "incl/foo.incl")
    assert m.is_current("incl/foo.incl", text) is True


def test_is_current_false_when_hand_edited():
    m = Manifest()
    text = "int a = 1;\n"
    m.register(content_hash(text), "incl/foo.incl")
    assert m.is_current("incl/foo.incl", "int a = 999; // edited\n") is False


def test_is_current_false_for_unknown_filename():
    m = Manifest()
    assert m.is_current("incl/never_registered.incl", "anything") is False


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / ".dedup-manifest.json"
    m = Manifest()
    m.register(content_hash("a"), "incl/a.incl")
    m.register(content_hash("b"), "incl/b.incl")
    m.save(path)

    loaded = Manifest.load(path)
    assert loaded.entries == m.entries


def test_load_missing_file_returns_empty_manifest(tmp_path):
    m = Manifest.load(tmp_path / "does-not-exist.json")
    assert m.entries == {}


def test_save_creates_parent_directories(tmp_path):
    path = tmp_path / "nested" / "dir" / "manifest.json"
    m = Manifest()
    m.register(content_hash("a"), "incl/a.incl")
    m.save(path)
    assert path.exists()


def test_saved_manifest_is_sorted_and_git_diff_friendly(tmp_path):
    path = tmp_path / "manifest.json"
    m = Manifest()
    m.register(content_hash("z"), "incl/z.incl")
    m.register(content_hash("a"), "incl/a.incl")
    m.save(path)
    raw = path.read_text()
    # sort_keys=True in json.dump should put hash keys in sorted order
    assert list(json.loads(raw).keys()) == sorted(json.loads(raw).keys())
