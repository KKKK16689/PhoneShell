from app.ui.chassis import build_geometry, load_skin


def test_skin_is_portrait_with_expected_aspect() -> None:
    skin = load_skin()
    geo = build_geometry(skin, 0.36, rotation=0)
    assert geo.screen.width() < geo.screen.height()
    assert abs(geo.screen.width() / geo.screen.height() - 9 / 19.8) < 0.01
    assert geo.outer.contains(geo.screen)


def test_rotation_swaps_screen() -> None:
    skin = load_skin()
    portrait = build_geometry(skin, 0.36, rotation=0)
    landscape = build_geometry(skin, 0.36, rotation=1)
    assert landscape.screen.width() == portrait.screen.height()
    assert landscape.screen.height() == portrait.screen.width()


def test_landscape_punch_is_on_side() -> None:
    skin = load_skin()
    geo = build_geometry(skin, 0.36, rotation=1)
    assert abs(geo.punch_center.y() - geo.screen.center().y()) <= 1
    assert geo.punch_center.x() < geo.screen.center().x()
    assert geo.screen.contains(geo.punch_center)


def test_punch_is_centered_and_near_top() -> None:
    skin = load_skin()
    geo = build_geometry(skin, 0.36, rotation=0)
    assert geo.punch_center.x() == geo.screen.center().x()
    assert geo.screen.top() < geo.punch_center.y() < geo.screen.center().y()
    assert geo.punch_radius > 0


def test_hardware_side_and_nav_buttons_never_overlap_screen() -> None:
    skin = load_skin()
    for rot in (0, 1, 2, 3):
        geo = build_geometry(skin, 0.36, rotation=rot)
        assert set(geo.side_buttons.keys()) == {"volume_up", "volume_down", "power"}
        assert set(geo.nav_buttons.keys()) == {"back", "home", "recents"}
        for rect in geo.side_buttons.values():
            assert not rect.intersects(geo.screen.toRectF())
        for rect in geo.nav_buttons.values():
            assert not rect.intersects(geo.screen.toRectF())
