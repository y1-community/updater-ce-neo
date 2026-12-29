"""The power-off card lays its rows out, it does not stack them on top."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

import src.ui.flash_page as flash_page
from src.ui.flash_page import FlashPage


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _settle(app, times=8):
    for _ in range(times):
        app.processEvents()


def _rect(page, widget):
    return QRect(widget.mapTo(page, widget.rect().topLeft()), widget.size())


def test_the_card_is_at_least_as_tall_as_its_rows_need(qapp, monkeypatch):
    """The inline How? tip grows the card; the card follows its new rows."""
    monkeypatch.setattr(flash_page, "_hint_seen", lambda key: False)
    monkeypatch.setattr(flash_page, "_hint_dismissed", lambda key: False)
    monkeypatch.setattr(flash_page, "_set_hint_seen", lambda key: None)

    page = FlashPage()
    try:
        page.resize(1400, 780)
        page.show()
        _settle(qapp)
        page.set_model("Y2")
        page.show_power_off_prompt(show_pin_tip=True)
        _settle(qapp)

        card = page._wait_card
        host = page._paperclip_hint_host
        # First-ever install opens the advice immediately; the heading stays
        # above it and there is no Back button to replace the expansion.
        assert host.isVisible(), "first install shows the tip already expanded"
        assert not page._wait_how_btn.isVisible()
        assert page._keep_data_cb.isHidden(), "the checkbox is replaced by Yes/No"
        assert page._wait_question_label.isVisible()
        assert "Power off and disconnect" in page._wait_question_label.text()
        assert card.height() >= card.minimumSizeHint().height(), (
            f"card {card.height()}px is shorter than its {card.minimumSizeHint().height()}px minimum"
        )

        # The tip sits above the answer pills, not on them.
        answers = page._wait_answers_row
        assert answers.isVisible()
        overlap = _rect(page, host).intersected(_rect(page, answers))
        assert overlap.height() <= 2, f"tip overlaps the answers by {overlap.height()}px"
    finally:
        page.deleteLater()
        qapp.processEvents()
