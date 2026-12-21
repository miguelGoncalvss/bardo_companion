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
    assert p.props["lute"].x == LUTE_REST_X and "laptop" in p.props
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
    assert scene_for_tool("get_system_info") is None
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


def test_lute_reactions_differ_by_mode() -> None:
    from core.states import BardoState
    from interface.components.lute import CANVAS_H, CANVAS_W, frame, mode_for

    modes = ["idle", "thinking", "playing", "success", "error", "listening", "memory", "sleeping"]
    frames = {mode: frame(mode, 3) for mode in modes}
    for rows in frames.values():
        assert len(rows) == CANVAS_H and all(len(row) == CANVAS_W for row in rows)
    assert len({"".join(rows) for rows in frames.values()}) == len(modes)  # each one looks different
    assert "x" in "".join(frames["error"])  # the snapped string
    assert mode_for(BardoState.EXECUTING) == "playing" and mode_for("coding") == "playing"


def test_stage_moves_up_when_a_tool_notice_appears(tmp_path) -> None:
    import time

    from config.settings import SettingsStore
    from core.orchestrator import BardoOrchestrator
    from interface.main_window import MainWindow
    from tests.test_ui_smoke import _get_qapp

    app = _get_qapp()
    orch = BardoOrchestrator(settings_store=SettingsStore(path=tmp_path / "s.json"), db_path=tmp_path / "st.db")
    window = MainWindow(orch)
    window.resize(2600, 860)  # room for the stage even at 150% text (UI scale is global)
    window.show()
    window._switch_page(window.PAGE_CHAT)
    page = window._chat_page
    for i in range(6):
        page._insert_bubble(page._make_bubble("user" if i % 2 == 0 else "assistant", "texto " * 60))

    def pump() -> None:
        end = time.time() + 0.4
        while time.time() < end:
            app.processEvents()
            time.sleep(0.01)

    pump()
    assert page.stage.isVisible(), (
        f"window={window.width()} gutter={page._messages_container.x()} "
        f"messages={len(page._message_widgets)} setting={orch.settings.mascot_stage} "
        f"page_visible={page.isVisible()} window_visible={window.isVisible()} "
        f"area_visible={page._scroll_area.isVisible()} hidden_flag={page.stage.isHidden()} "
        f"geo={page.stage.geometry()} current={window._stack.currentIndex()}"
    )
    page._on_tool_started("web_search", {})  # "Usando: Busca na web…" shows under the messages
    pump()
    viewport = page._scroll_area.viewport().geometry()
    assert page.stage.geometry().bottom() <= viewport.bottom()  # whole, never under the notice
    window.close()
