"""Local shortcuts (find bar, back, forward, reload, new tab, undo), English
and Spanish: one key chord each, matched without a model, and still decided
by the safety gate like any line a model writes. No TCP, model or real input."""

import asyncio

import pytest

from brain_host import as_brain_host
from test_instant import NoNetwork, ack, client, send, until

from freefall import instant
from freefall.commands import parse_line
from freefall.safety.gate import SafetyGate, Verdict

MAC = {
    "find": ("cmd", "f"),
    "back": ("cmd", "["),
    "forward": ("cmd", "]"),
    "reload": ("cmd", "r"),
    "new_tab": ("cmd", "t"),
    "undo": ("cmd", "z"),
    "close_tab": ("cmd", "w"),
    "select_all": ("cmd", "a"),
    "copy": ("cmd", "c"),
    "minimize": ("cmd", "m"),
    "scroll_top": ("cmd", "up"),
    "scroll_bottom": ("cmd", "down"),
    "redo": ("cmd", "shift", "z"),
    "find_next": ("cmd", "g"),
    "find_previous": ("cmd", "shift", "g"),
    "zoom_reset": ("cmd", "0"),
}
OTHER = {
    "find": ("control", "f"),
    "back": ("alt", "left"),
    "forward": ("alt", "right"),
    "reload": ("control", "r"),
    "new_tab": ("control", "t"),
    "undo": ("control", "z"),
    "close_tab": ("control", "w"),
    "select_all": ("control", "a"),
    "copy": ("control", "c"),
    "minimize": ("control", "m"),
    "scroll_top": ("control", "home"),
    "scroll_bottom": ("control", "end"),
    "redo": ("control", "shift", "z"),
    "find_next": ("control", "g"),
    "find_previous": ("control", "shift", "g"),
    "zoom_reset": ("control", "0"),
}

PHRASES = [
    ("Open the find bar.", "find"),
    ("find", "find"),
    ("Find on this page", "find"),
    ("search this page", "find"),
    ("show find", "find"),
    ("Abre la barra de búsqueda", "find"),
    ("abre la barra de busqueda", "find"),  # no accent
    ("buscar en esta página", "find"),
    ("Go back", "back"),
    ("back", "back"),
    ("Atrás", "back"),
    ("atras", "back"),
    ("volver atrás", "back"),
    ("go forward", "forward"),
    ("adelante", "forward"),
    ("Reload the page", "reload"),
    ("refresh", "reload"),
    ("Recarga la página", "reload"),
    ("actualizar", "reload"),
    ("New tab", "new_tab"),
    ("open a new tab", "new_tab"),
    ("Nueva pestaña", "new_tab"),
    ("abre una nueva pestana", "new_tab"),
    ("undo", "undo"),
    ("Undo that, please", "undo"),
    ("Deshacer", "undo"),
    ("¡Deshaz eso!", None),  # imperative "deshaz" is not in the list: the model decides
    ("Close the tab", "close_tab"),
    ("close this tab", "close_tab"),
    ("close-tab", "close_tab"),
    ("Cierra la pestaña", "close_tab"),
    ("cerrar la pestaña", "close_tab"),
    ("select all", "select_all"),
    ("Select Everything.", "select_all"),
    ("mark all", "select_all"),
    ("selecciona todo", "select_all"),
    ("copy", "copy"),
    ("Copy that", "copy"),
    ("copiar", "copy"),
    ("minimize", "minimize"),
    ("Minimise the window", "minimize"),
    ("minimiza la ventana", "minimize"),
    ("scroll to top", "scroll_top"),
    ("back to the top", "scroll_top"),
    ("top of page", "scroll_top"),
    ("al principio", "scroll_top"),
    ("scroll to the bottom", "scroll_bottom"),
    ("go to end", "scroll_bottom"),
    ("bottom of the page", "scroll_bottom"),
    ("al final", "scroll_bottom"),
    ("redo", "redo"),
    ("Redo that", "redo"),
    ("rehaz eso", None),  # imperative "rehaz", like "deshaz": the model decides
    ("find next", "find_next"),
    ("next match", "find_next"),
    ("buscar el siguiente", "find_next"),
    ("find previous", "find_previous"),
    ("find prev", "find_previous"),
    ("zoom reset", "zoom_reset"),
    ("actual size", "zoom_reset"),
    ("100%", "zoom_reset"),
    ("tama\xf1o real", "zoom_reset"),
]


TABS = [
    ("tab 2", "2"),
    ("go to tab 3", "3"),
    ("switch to the tab 4", "4"),
    ("jump to tab five", "5"),
    ("select tab 9", "9"),
    ("last tab", "9"),
    ("the final tab", "9"),
    ("tap 3", "3"),  # dictation hears "tab 3" as "tap three"
    ("pestaña 2", "2"),
    ("ve a la pestaña 4", "4"),
    ("cámbiate a la pestaña 7", "7"),
    ("última pestaña", "9"),
]


@pytest.mark.parametrize("text, n", TABS)
def test_numbered_tabs_map_to_one_chord_per_platform(text, n):
    # "tab nine" is the same chord; the digit is never typed anywhere.
    mac = instant.match(text, platform="macos", app="Firefox")
    win = instant.match(text, platform="windows", app="chrome.exe")
    assert mac is not None and mac.kind == "press" and mac.keys == ("cmd", n), text
    assert win is not None and win.kind == "press" and win.keys == ("control", n), text


@pytest.mark.parametrize(
    "text",
    [
        "copy the file to Anna",  # a task, and "to" makes it one
        "select all the rows and delete them",
        "scroll to top and click save",
        "minimize all windows",
        "close tab and open gmail",
        "go to the bottom of the form and submit",
        'tab 2 then close it',
        '"copy"',  # quoted: words to act on, never a shortcut
        "tab",  # a key to press, said as "press tab"
        "tab ten",  # no cmd+10 chord exists
        "tab 12",
    ],
)
def test_new_phrases_that_are_not_one_chord_stay_with_the_model(text):
    assert instant.match(text, platform="macos", app="Safari") is None


@pytest.mark.parametrize("text, name", PHRASES)
def test_shortcut_phrases_map_to_one_chord_per_platform(text, name):
    # In a browser (all but undo match only there: test_instant_browser_only).
    mac = instant.match(text, platform="macos", app="Safari")
    win = instant.match(text, platform="windows", app="chrome.exe")
    if name is None:
        assert mac is None and win is None
        return
    assert mac is not None and mac.kind == "press" and mac.keys == MAC[name], text
    assert win is not None and win.kind == "press" and win.keys == OTHER[name], text
    assert instant.match(text, platform="linux", app="Firefox").keys == OTHER[name]


@pytest.mark.parametrize(
    "text",
    [
        "find Jev on this page",  # text to search for: the model types it into a field it checked
        "find the cheapest flight to Lisbon",
        "go back to the inbox",
        "go back and close it",
        "undo the last three edits",
        "forward",  # could mean forwarding an email
        "forward this to Anna",
        "reload the app",
        "new tab with gmail",
        '"undo"',  # quoted: words to act on, never a shortcut
        "search 'this page'",
        "“go back”",
        "¿Puedes volver atrás?",
        "busca Jev en esta página",
    ],
)
def test_ambiguous_quoted_or_longer_requests_go_to_the_model(text):
    assert instant.match(text, platform="macos", app="Safari") is None


@pytest.mark.parametrize("platform", ["macos", "windows"])
def test_every_shortcut_line_gets_the_gate_verdict_a_model_line_gets(monkeypatch, platform):
    """One `press` line each, decided by the same gate as the same line from
    a model (the gate's own key policy, unchanged here), never denied."""
    as_brain_host(monkeypatch, platform)
    gate = SafetyGate(platform=platform)
    for text in ("find", "go back", "go forward", "reload", "new tab", "undo"):
        line = instant.plan(instant.match(text, platform=platform, app="Google Chrome"), 640, 400)
        assert len(line) == 1 and line[0].startswith("press ")
        cmd = parse_line(line[0], width=640, height=400)
        assert asyncio.run(gate.check(cmd)).action == "allow", line


def test_spoken_find_runs_with_no_model_and_through_the_gate(monkeypatch):
    """The done check: "Open the find bar" posts `press cmd+f` after the
    gate's decision, with no model built and no network."""
    as_brain_host(monkeypatch, "macos")
    net = NoNetwork(monkeypatch)

    async def run():
        async with client("background") as (ws, s):
            await send(ws, "client.state", held=[], frontmost_app="Safari")
            await send(ws, "input.text.append", text="Open the find bar.")
            started = await until(ws, "computer.safety.started")
            finished = await until(ws, "computer.safety.finished", cmd_id=started["cmd_id"])
            assert finished["outcome"] == "allow"
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["line"] == "press cmd+f" and c["mode"] == "background"
            await ack(ws, c)
            assert (await until(ws, "task.updated", state="done"))["title"] == "Open the find bar."
            await asyncio.wait_for(s.job, 1)

    asyncio.run(run())
    assert net.calls == []


def test_a_denied_shortcut_posts_nothing(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    NoNetwork(monkeypatch)

    async def deny(self, cmd, frame=None, context="", under="", targets=(), held=(), app=None):
        return Verdict("deny", "test: denied", 1.0)

    monkeypatch.setattr(SafetyGate, "assess", deny)

    async def run():
        async with client("background") as (ws, s):
            await send(ws, "input.text.append", text="undo")
            assert (await until(ws, "computer.safety.finished"))["outcome"] == "block"
            err = await until(ws, "error", code="instant")
            assert "did not run" in err["message"]
            await asyncio.wait_for(s.job, 1)
            assert not s.acted

    asyncio.run(run())


@pytest.mark.parametrize(
    "text, name",
    [
        ("Atrás", "back"),
        ("Nueva pestaña", "new_tab"),
        ("buscar en esta página", "find"),
        ("Recarga la página", "reload"),
    ],
)
def test_decomposed_accent_forms_match_too(text, name):
    """Dictation and some keyboards emit NFD (a + combining accent); the
    NFC-only phrase regexes must still match it (public #1170, Jackzigen)."""
    import unicodedata

    decomposed = unicodedata.normalize("NFD", text)
    assert decomposed != text
    mac = instant.match(decomposed, platform="macos", app="Safari")
    assert mac is not None and mac.kind == "press" and mac.keys == MAC[name], text


@pytest.mark.parametrize("body", ["Ω", "R = 4.7 kΩ", "atrás"])
def test_typed_text_is_not_normalised(body):
    """Only the copy matched against the shortcut phrases is normalised: the
    text that gets typed stays as sent. NFC turns the Ohm sign (U+2126) into
    Greek capital omega (U+03A9) and composes "a" + U+0301; neither may change."""
    import unicodedata

    assert unicodedata.normalize("NFC", body) != body
    for text in (f"type {body}", f'type "{body}"'):
        got = instant.match(text, platform="macos", app="Safari")
        assert got is not None and got.kind == "type", text
        assert got.text == body, (text, got.text)
