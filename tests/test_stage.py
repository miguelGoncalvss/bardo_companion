"""Bardo's stage: scenes play in order, hold until the answer, and clean up after."""

from __future__ import annotations

from interface.components.stage import (
    BY_SHELF_X,
    HOME_X,
    LUTE_REST_X,
    Performer,
    scene,
    scene_for_request,
    scene_for_tool,
)


def _run(p: Performer, ms: int) -> list[str]:
    seen: list[str] = []
    for _ in range(ms // 50):
        p.tick(50)
        if not seen or seen[-1] != p.animation:
            seen.append(p.animation)
    return seen


def test_code_scene_tosses_the_lute_types_and_tidies_up() -> None:
    p = Performer()
    p.play(scene("code"))
    assert not p.lute and "lute" in p.props
    _run(p, 1500)
    assert p.animation == "typing" and p.holding
    assert round(p.props["lute"].x, 6) == LUTE_REST_X and "laptop" in p.props
    _run(p, 3000)
    assert p.animation == "typing"  # keeps typing until the answer is done
    p.release()
    seen = _run(p, 6000)
    assert "walk_no_lute" in seen and "reach" in seen and "walk" in seen and "bow" in seen
    assert p.idle and p.lute and p.props == {} and p.x == HOME_X and p.facing == 1


def test_library_scene_walks_to_the_shelf_reads_and_brings_the_book() -> None:
    p = Performer()
    p.play(scene("library"))
    seen = _run(p, 2500)
    assert "walk_no_lute" in seen and "reach" in seen
    assert p.animation == "reading" and p.x == BY_SHELF_X
    p.release()
    seen = _run(p, 4000)
    assert "carry" in seen and "present" in seen
    assert p.idle and p.lute and p.x == HOME_X and "lute" not in p.props


def test_switching_scenes_puts_the_old_props_away_first() -> None:
    p = Performer()
    p.play(scene("code"))
    _run(p, 1500)
    p.play(scene("library"))  # the model searched the documents mid-way
    _run(p, 8000)
    assert p.animation == "reading" and "laptop" not in p.props
    p.release()
    _run(p, 6000)
    assert p.idle and p.props == {} and p.lute


def test_reduced_motion_skips_walking_and_flying() -> None:
    p = Performer(reduce_motion=True)
    p.play(scene("library"))
    p.tick(50)
    _run(p, 600)
    assert p.animation == "reading" and p.x == BY_SHELF_X


def test_prop_scenes_and_cues() -> None:
    assert scene_for_request("me ajuda com essa função em Python?") == "code"
    assert scene_for_request("```\nprint(1)\n```") == "code"
    assert scene_for_request("qual a capital da França?") is None
    assert scene_for_tool("search_knowledge") == "library"
    assert scene_for_tool("web_search") == "telescope"
    assert scene_for_tool("run_project_tests") == "tests"
    assert scene_for_tool("something_new") is None
    p = Performer()
    p.play(scene("telescope"))
    assert "telescope" in p.props and p.holding
    p.release()
    _run(p, 500)
    assert p.idle and p.props == {}


def test_an_answer_before_he_starts_reading_still_brings_him_back() -> None:
    p = Performer()
    p.play(scene("library"))
    p.tick(50)  # still walking to the shelf
    p.release()
    _run(p, 6000)
    assert p.idle and p.lute and p.x == HOME_X and p.props == {}


def test_he_lets_go_of_the_lute_as_he_throws_it() -> None:
    p = Performer()
    p.play(scene("code"))
    p.tick(50)
    assert p.animation == "idle_no_lute" and p.props["lute"].y_lift > 0


def test_every_tool_and_every_step_has_something_to_show() -> None:
    from core.tool_selection import GROUPS
    from interface.components.bard_pose import ANIMATIONS
    from interface.components.particles import SHAPES
    from interface.components.stage import TOOL_SCENES, Anim, Hold, Put
    from interface.components.stage_props import ART

    tools = set().union(*GROUPS.values())
    assert tools <= set(TOOL_SCENES), tools - set(TOOL_SCENES)
    for name in {
        *TOOL_SCENES.values(),
        "code",
        "memory",
        "polish",
        "bow",
        "error",
        "jump",
        "dizzy",
        "celebrate",
        "worried",
    }:
        for step in (*scene(name).enter, *scene(name).exit):
            if isinstance(step, Anim | Hold):
                assert step.name in ANIMATIONS, step
            if isinstance(step, Put):
                assert step.sprite in ART or step.sprite in SHAPES or step.sprite == "lute", step


def test_scenes_with_busy_hands_give_the_lute_back() -> None:
    for name in ("quill", "forge", "tests", "inspect", "tidy", "celebrate", "worried"):
        p = Performer()
        p.play(scene(name))
        _run(p, 1000)
        assert not p.lute, name
        p.release()
        _run(p, 6000)
        assert p.idle and p.lute and p.props == {} and p.x == HOME_X, name


def test_he_speeds_up_and_slows_down_when_walking() -> None:
    p = Performer()
    p.x = 40.0
    p.play(scene("library"))
    paces = []
    while p.animation == "walk_no_lute":
        before = p.x
        p.tick(16)
        paces.append(abs(p.x - before))
    fastest = max(paces)
    assert paces[0] < fastest / 2 and paces[-2] < fastest / 2
    assert p.x == BY_SHELF_X


def test_lute_reactions_differ_by_mode() -> None:
    from core.states import BardoState
    from interface.components.lute import mode_for, pose_at

    modes = ["idle", "thinking", "playing", "success", "error", "listening", "memory", "sleeping"]
    assert len({pose_at(mode, 0.3) for mode in modes}) == len(modes)  # each one moves its own way
    assert pose_at("error", 1.0).snapped and pose_at("playing", 0.0).vibration > 1
    assert mode_for(BardoState.EXECUTING) == "playing" and mode_for("coding") == "playing"


def test_without_a_margin_he_stands_on_the_message_box(tmp_path) -> None:
    window, page, pump = _chat(tmp_path, width=1000)
    bar = page._scroll_area.verticalScrollBar()
    stage, last = page.stage, page._message_widgets[-1]

    def clear_of_text() -> bool:  # blank space was kept for him: no text underneath
        bottom = last.mapTo(page._scroll_area, last.rect().bottomLeft()).y()
        return stage.isVisible() and stage.compact and bottom <= stage.geometry().top()

    pump(until=lambda: bar.maximum() > 0 and page._messages_layout.contentsMargins().bottom() > 8)
    bar.setValue(bar.maximum())
    pump(until=clear_of_text)
    assert clear_of_text()
    bar.setValue(0)  # reading further up: he gets out of the way
    pump(until=lambda: not stage.isVisible())
    assert not stage.isVisible()
    window.close()


def _chat(tmp_path, width: int):
    """A real window on the chat page with six messages: (window, page, pump)."""
    import time

    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "st.db")
    window = MainWindow(orch)
    window.resize(width, 860)
    window.show()
    window._switch_page(window.PAGE_CHAT)
    page = window._chat_page
    for i in range(6):
        page._insert_bubble(page._make_bubble("user" if i % 2 == 0 else "assistant", "texto " * 60))

    def pump(until=None) -> None:
        """Let the window work for 0.4 s, or (up to 10 s, on a busy computer) until something is true."""
        end = time.time() + (10 if until else 0.4)
        while time.time() < end and not (until and until()):
            app.processEvents()
            time.sleep(0.01)

    pump()
    return window, page, pump


def test_stage_moves_up_when_a_tool_notice_appears(tmp_path) -> None:
    # Room for the stage even at 150% text (the UI scale is global).
    window, page, pump = _chat(tmp_path, width=2600)
    assert page.stage.isVisible(), (
        f"window={window.width()} gutter={page._messages_container.x()} "
        f"messages={len(page._message_widgets)} page_visible={page.isVisible()} window_visible={window.isVisible()} "
        f"area_visible={page._scroll_area.isVisible()} hidden_flag={page.stage.isHidden()} "
        f"geo={page.stage.geometry()} current={window._stack.currentIndex()}"
    )
    page.tools.on_tool_started("web_search", {})  # "Usando: Busca na web…" shows under the messages
    pump()
    viewport = page._scroll_area.viewport().geometry()
    assert page.stage.geometry().bottom() <= viewport.bottom()  # whole, never under the notice
    window.close()
