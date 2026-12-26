import io
from pathlib import Path

import pytest
import sys
import termcolor
import tldr
import types
from unittest import mock

# gem is a basic test of page rendering
# jq is a more complicated test for token parsing
page_names = ("gem", "jq")


@pytest.mark.parametrize("page_name", page_names)
def test_whole_page(page_name, monkeypatch):
    monkeypatch.setenv("FORCE_COLOR", "1")
    with open(f"tests/data/{page_name}.md", "rb") as f_original:
        with open(f"tests/data/{page_name}_rendered", "rb") as f_rendered:
            old_stdout = sys.stdout
            sys.stdout = io.StringIO()
            sys.stdout.buffer = types.SimpleNamespace()
            sys.stdout.buffer.write = lambda x: sys.stdout.write(x.decode("utf-8"))
            tldr.output(f_original, "both")

            sys.stdout.seek(0)
            tldr_output = sys.stdout.read().encode("utf-8")
            sys.stdout = old_stdout

            correct_output = f_rendered.read()
            assert tldr_output == correct_output


@pytest.fixture(autouse=True)
def reset_color_detection():
    # termcolor 3.x caches its color detection; don't leak it between tests
    # Older termcolor versions have neither can_colorize nor its cache
    can_colorize = getattr(termcolor, "can_colorize", None)
    clear = getattr(can_colorize, "cache_clear", lambda: None)
    clear()
    yield
    clear()


def render_piped(page_name, monkeypatch):
    """Render a page to a block-buffered text layer on a bytes sink, like a pipe."""
    stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="")
    with monkeypatch.context() as m:
        m.setattr(sys, "stdout", stream)
        # Text printed before the page (e.g. a warning) must stay in front of it
        print("before")
        with open(f"tests/data/{page_name}.md", "rb") as f:
            tldr.output(f, "both")
        stream.flush()
    return stream.buffer.getvalue()


@pytest.mark.parametrize("page_name", page_names)
def test_piped_output_in_order(page_name, monkeypatch):
    monkeypatch.setenv("FORCE_COLOR", "1")
    with open(f"tests/data/{page_name}_rendered", "rb") as f:
        expected = f.read()
    assert render_piped(page_name, monkeypatch) == b"before\n" + expected


@pytest.mark.parametrize("page_name", page_names)
def test_no_escapes_without_colors(page_name, monkeypatch):
    for var in ("FORCE_COLOR", "NO_COLOR", "ANSI_COLORS_DISABLED"):
        monkeypatch.delenv(var, raising=False)
    out = render_piped(page_name, monkeypatch)
    assert out.startswith(b"before\n") and len(out) > 100
    assert b"\x1b" not in out


@pytest.mark.parametrize("page_name", page_names)
def test_markdown_mode(page_name):
    with open(f"tests/data/{page_name}.md", "rb") as f_original:
        d_original = f_original.read()
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        sys.stdout.buffer = types.SimpleNamespace()
        sys.stdout.buffer.write = lambda x: sys.stdout.write(x.decode("utf-8"))
        tldr.output(d_original.splitlines(), "both", plain=True)

        sys.stdout.seek(0)
        tldr_output = sys.stdout.read().encode("utf-8")
        sys.stdout = old_stdout

        # tldr adds a trailing newline
        assert tldr_output == d_original + b"\n"


@pytest.mark.parametrize(
    "display_option_length, expected",
    [
        ("short", "pw-loopback -m '[FL FR]' -i 'media.class=Audio/Sink'"),
        (
            "long",
            "pw-loopback --channel-map '[FL FR]' --capture-props 'media.class=Audio/Sink'",
        ),
        (
            "both",
            "pw-loopback [-m|--channel-map] '[FL FR]' [-i|--capture-props] 'media.class=Audio/Sink'",
        ),
    ],
)
def test_output_options_with_bracketed_parameter(
    display_option_length, expected, capsys, monkeypatch
):
    # Regression for #345: option matching must not consume another placeholder.
    monkeypatch.setattr(tldr, "colored", lambda text, *args: text)
    command = "pw-loopback {{[-m|--channel-map]}} '{{[FL FR]}}' {{[-i|--capture-props]}} '{{media.class=Audio/Sink}}'"

    tldr.output([f"`{command}`".encode("utf-8")], display_option_length)

    assert capsys.readouterr().out == f"\n    {expected}\n\n"


@pytest.mark.parametrize(
    "display_option_length, expected",
    [
        ("short", "example {{[-f|--flag]}} -i path/to/file"),
        ("long", "example {{[-f|--flag]}} --input path/to/file"),
        ("both", "example {{[-f|--flag]}} [-i|--input] path/to/file"),
    ],
)
def test_output_options_with_escaped_placeholder(
    display_option_length, expected, capsys, monkeypatch
):
    monkeypatch.setattr(tldr, "colored", lambda text, *args: text)
    command = r"example \{\{[-f|--flag]\}\} {{[-i|--input]}} {{path/to/file}}"

    tldr.output([f"`{command}`".encode("utf-8")], display_option_length)

    assert capsys.readouterr().out == f"\n    {expected}\n\n"


def test_render_missing_file_fails(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with mock.patch("sys.argv", ["tldr", "--render", "does-not-exist.md"]):
        with pytest.raises(SystemExit) as pytest_wrapped_e:
            tldr.main()
        assert pytest_wrapped_e.type == SystemExit
        assert pytest_wrapped_e.value.code != 0
        assert "does-not-exist.md" in str(pytest_wrapped_e.value)


def test_render_existing_file_succeeds(capsys):
    with mock.patch("sys.argv", ["tldr", "--render", "tests/data/gem.md"]):
        assert tldr.main() is None


def test_error_message():
    with mock.patch("sys.argv", ["tldr", "73eb6f19cd6f"]):
        with pytest.raises(SystemExit) as pytest_wrapped_e:
            tldr.main()
        correct_output = "`73eb6f19cd6f` documentation is not available.\nIf you want to contribute it, feel free to send a pull request to: https://github.com/tldr-pages/tldr"  # noqa
        print("Test {}".format(pytest_wrapped_e))
        assert pytest_wrapped_e.type == SystemExit
        assert str(pytest_wrapped_e.value) == correct_output


@pytest.mark.parametrize(
    "language,expected",
    [
        ("en_US.UTF-8", "en"),
        ("en_US", "en"),
        ("en", "en"),
        ("pt_BR", "pt_BR"),
        ("pt_PT", "pt_PT"),
        ("zh_TW", "zh_TW"),
        ("pt", "pt_PT"),
    ],
)
def test_get_language_code(language, expected):
    assert tldr.get_language_code(language) == expected


@pytest.mark.parametrize(
    "language,expected", [("en_US.UTF-8", "en"), ("POSIX", None), ("C", None)]
)
def test_get_default_language(language, expected, monkeypatch):
    monkeypatch.setenv("LANG", language)
    assert tldr.get_default_language() == expected


def test_get_default_language_unset(monkeypatch):
    monkeypatch.delenv("LANG", raising=False)
    assert tldr.get_default_language() is None


@pytest.mark.parametrize(
    "tldr_language, language, lang, expected",
    [
        ("en", None, "fr_FR", ["en", "fr"]),
        ("de", "ja_JA:cz_CZ", "cz_CZ", ["de", "ja", "cz", "en"]),
        ("it", None, "C", ["it", "en"]),
    ],
)
def test_tldr_language(tldr_language, language, lang, expected, monkeypatch):
    for name, var in [
        ("TLDR_LANGUAGE", tldr_language),
        ("LANGUAGE", language),
        ("LANG", lang),
    ]:
        # Unset environment variable if their value is given as None
        if var is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, var)
    assert tldr.get_language_list() == expected


@pytest.mark.parametrize(
    "platform, expected",
    [
        ("linux2", "linux"),
        ("win32", "windows"),
        ("darwin", "osx"),
        ("sunos", "sunos"),
        ("freebsd", "freebsd"),
        ("openbsd", "openbsd"),
        ("netbsd", "netbsd"),
        ("aix", "linux"),
    ],
)
def test_get_platform(platform, expected):
    with mock.patch("sys.platform", platform):
        assert tldr.get_platform() == expected


def test_get_cache_dir_xdg(monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", "/tmp/cache")
    assert tldr.get_cache_dir() == Path("/tmp/cache/tldr")


def test_get_cache_dir_home(monkeypatch):
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("HOME", "/tmp/home")
    assert tldr.get_cache_dir() == Path("/tmp/home/.cache/tldr")


def test_get_cache_dir_default(monkeypatch):
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: Path("/tmp/expanduser"))
    assert tldr.get_cache_dir() == Path("/tmp/expanduser/.cache/tldr")


def test_get_commands_includes_system_pages(monkeypatch, tmp_path):
    user = tmp_path / "user"
    system = tmp_path / "system"
    monkeypatch.setattr(tldr, "get_cache_dir", lambda: user)
    monkeypatch.setattr(tldr, "get_system_cache_dir", lambda: system)
    pages = system / "pages" / "linux"
    pages.mkdir(parents=True)
    (pages / "lsblk.md").touch()

    assert tldr.get_commands(["linux"], ["en"]) == ["lsblk"]

    local = user / "pages" / "linux"
    local.mkdir(parents=True)
    (local / "lsblk.md").touch()
    assert tldr.get_commands(["linux"], ["en"]) == ["lsblk"]


@pytest.mark.parametrize("operation", ["is_dir", "iterdir"])
def test_get_commands_skips_unreadable_cache(monkeypatch, tmp_path, operation):
    user = tmp_path / "user"
    system = tmp_path / "system"
    monkeypatch.setattr(tldr, "get_cache_dir", lambda: user)
    monkeypatch.setattr(tldr, "get_system_cache_dir", lambda: system)
    local = user / "pages" / "linux"
    blocked = system / "pages" / "linux"
    common = system / "pages" / "common"
    for directory in (local, blocked, common):
        directory.mkdir(parents=True)
    (local / "lsblk.md").touch()
    (blocked / "hidden.md").touch()
    (common / "git.md").touch()

    original = getattr(Path, operation)

    def deny_access(path):
        if path == blocked:
            raise PermissionError("Unreadable system cache")
        return original(path)

    monkeypatch.setattr(Path, operation, deny_access)
    assert tldr.get_commands(["linux", "common"], ["en"]) == ["lsblk", "git"]


def test_get_commands(monkeypatch, tmp_path):
    monkeypatch.setattr(tldr, "get_system_cache_dir", lambda: tmp_path / "system")
    cache_default = tmp_path / ".cache" / "tldr" / "pages" / "linux"
    Path.mkdir(cache_default, parents=True)
    Path.touch(cache_default / "lspci.md")

    monkeypatch.setenv("HOME", str(tmp_path))

    result = tldr.get_commands(platforms=["linux"])

    assert isinstance(result, list)
    assert "lspci" in result

    cache_zh = tmp_path / ".cache" / "tldr" / "pages.zh" / "linux"
    Path.mkdir(cache_zh, parents=True)
    Path.touch(cache_zh / "lspci.md")

    result = tldr.get_commands(platforms=["linux"], language=["zh_CN"])

    assert "lspci" in result


def test_get_commands_deduplicates_translations_and_platforms(monkeypatch, tmp_path):
    monkeypatch.setattr(tldr, "get_system_cache_dir", lambda: tmp_path / "system")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(tldr, "get_language_list", lambda: ["zh", "en"])
    for directory, platform, names in [
        ("pages.zh", "common", ["git"]),
        ("pages", "common", ["git", "gitea"]),
        ("pages", "linux", ["git", "systemctl"]),
    ]:
        cache = tmp_path / "tldr" / directory / platform
        cache.mkdir(parents=True, exist_ok=True)
        for name in names:
            (cache / f"{name}.md").touch()

    assert tldr.get_commands(platforms=["common", "linux"]) == [
        "git",
        "gitea",
        "systemctl",
    ]


def test_update_page_for_platform_uses_correct_url(monkeypatch):
    requested_urls = []

    class FakeResponse:
        def read(self):
            return b"# git\n"

    def fake_urlopen(request, context=None):
        requested_urls.append(request.full_url)
        return FakeResponse()

    monkeypatch.setattr(tldr, "urlopen", fake_urlopen)
    monkeypatch.setattr(tldr, "store_page_to_cache", lambda *args: None)

    tldr.update_page_for_platform(
        command="git",
        platform="linux",
        remote="https://example.com/pages",
        language="en",
    )

    assert requested_urls == ["https://example.com/pages/linux/git.md"]
