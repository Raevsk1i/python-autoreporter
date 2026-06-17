"""Окно формирования сравнительного отчёта."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from configuration.app_info import CREDIT_SHORT
from services.report_service import ComparativeReportEntry, ReportService
from ui.widgets import (
    make_button_row,
    make_credit_label,
    make_form_label,
    make_hint_label,
    make_scrollable,
    make_section_card,
    make_section_title,
)

TIME_FORMAT = "yyyy-MM-dd HH:mm:ss"


@dataclass(frozen=True)
class MainReportParams:
    """Параметры публикации, передаваемые из главного окна."""

    action: str
    title: str
    target_id: str


class ComparativeEntryWidget(QWidget):
    """Одна строка параметров сравнительного отчёта."""

    remove_requested = Signal(QWidget)

    def __init__(self, dashboards: list[str], parent=None) -> None:
        super().__init__(parent)

        layout = QFormLayout(self)
        layout.setSpacing(10)
        layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self._dashboard_combo = QComboBox()
        self._dashboard_combo.setPlaceholderText("Выберите дашборд")
        self._dashboard_combo.addItems(dashboards)
        layout.addRow(make_form_label("Дашборд"), self._dashboard_combo)

        self._from_datetime = QDateTimeEdit()
        self._from_datetime.setDisplayFormat(TIME_FORMAT)
        self._from_datetime.setCalendarPopup(True)
        self._from_datetime.setDateTime(QDateTime.currentDateTime().addDays(-1))
        layout.addRow(make_form_label("Начало периода"), self._from_datetime)

        self._to_datetime = QDateTimeEdit()
        self._to_datetime.setDisplayFormat(TIME_FORMAT)
        self._to_datetime.setCalendarPopup(True)
        self._to_datetime.setDateTime(QDateTime.currentDateTime())
        layout.addRow(make_form_label("Конец периода"), self._to_datetime)

        remove_button = QPushButton("Удалить")
        remove_button.clicked.connect(lambda: self.remove_requested.emit(self))
        layout.addRow("", remove_button)

    def to_entry(self) -> ComparativeReportEntry | None:
        dashboard = self._dashboard_combo.currentText().strip()
        if not dashboard:
            return None

        from_time = self._from_datetime.dateTime().toString(TIME_FORMAT)
        to_time = self._to_datetime.dateTime().toString(TIME_FORMAT)

        if self._from_datetime.dateTime() > self._to_datetime.dateTime():
            return None

        return ComparativeReportEntry(
            dashboard=dashboard,
            from_time=from_time,
            to_time=to_time,
        )

    def validation_error(self) -> str | None:
        dashboard = self._dashboard_combo.currentText().strip()
        if not dashboard:
            return "Выберите дашборд для каждой секции."

        if self._from_datetime.dateTime() > self._to_datetime.dateTime():
            return "Начало периода должно быть раньше конца."

        return None


class ComparativeReportWindow(QDialog):
    """Окно со списком графиков для сравнительного отчёта."""

    report_requested = Signal(list, MainReportParams)

    def __init__(
        self,
        report_service: ReportService,
        dashboards: list[str],
        get_main_params: Callable[[], MainReportParams | None],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._report_service = report_service
        self._dashboards = dashboards
        self._get_main_params = get_main_params
        self._entry_widgets: list[ComparativeEntryWidget] = []

        self.setWindowTitle("Сравнительный отчёт")
        self.setMinimumSize(640, 480)
        self.resize(720, 560)

        self._build_ui()
        self._add_entry()

    def update_dashboards(self, dashboards: list[str]) -> None:
        self._dashboards = dashboards
        for widget in self._entry_widgets:
            current = widget._dashboard_combo.currentText()
            widget._dashboard_combo.clear()
            widget._dashboard_combo.addItems(dashboards)
            if current in dashboards:
                widget._dashboard_combo.setCurrentText(current)

    def update_create_button_text(self, create_mode: bool) -> None:
        if create_mode:
            self._create_button.setText("Создать сравнительный отчёт")
        else:
            self._create_button.setText("Обновить сравнительный отчёт")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.addWidget(make_section_title("Сравнительный отчёт"))
        root.addWidget(
            make_hint_label(
                "Добавьте секции с дашбордом и периодом. "
                "Заголовок страницы и Parent ID или Page ID берутся из главного окна."
            )
        )

        scroll_content = QWidget()
        scroll_content.setObjectName("scrollContent")
        self._entries_layout = QVBoxLayout(scroll_content)
        self._entries_layout.setSpacing(12)
        self._entries_layout.addStretch()

        root.addWidget(make_scrollable(scroll_content), stretch=1)

        add_button = QPushButton("+ Добавить секцию")
        add_button.clicked.connect(self._add_entry)
        root.addWidget(add_button)

        actions_card, actions_layout = make_section_card("Действия")

        self._create_button = QPushButton("Создать сравнительный отчёт")
        self._create_button.setObjectName("primaryButton")
        self._create_button.clicked.connect(self._create_report)

        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.close)

        actions_layout.addLayout(make_button_row(close_button, self._create_button))
        root.addWidget(actions_card)
        root.addWidget(make_credit_label(CREDIT_SHORT))

    def _add_entry(self) -> None:
        entry_widget = ComparativeEntryWidget(self._dashboards, self)
        entry_widget.remove_requested.connect(self._remove_entry)
        insert_index = max(0, self._entries_layout.count() - 1)
        self._entries_layout.insertWidget(insert_index, entry_widget)
        self._entry_widgets.append(entry_widget)

    def _remove_entry(self, widget: QWidget) -> None:
        if widget not in self._entry_widgets:
            return

        if len(self._entry_widgets) <= 1:
            QMessageBox.warning(self, "Проверка", "Должна остаться хотя бы одна секция.")
            return

        self._entry_widgets.remove(widget)
        self._entries_layout.removeWidget(widget)
        widget.deleteLater()

    def _create_report(self) -> None:
        main_params = self._get_main_params()
        if main_params is None:
            return

        if not self._entry_widgets:
            QMessageBox.warning(self, "Проверка", "Добавьте хотя бы одну секцию.")
            return

        for entry_widget in self._entry_widgets:
            error = entry_widget.validation_error()
            if error is not None:
                QMessageBox.warning(self, "Проверка", error)
                return

        entries = [widget.to_entry() for widget in self._entry_widgets]
        if any(entry is None for entry in entries):
            QMessageBox.warning(self, "Проверка", "Заполните все секции корректно.")
            return

        self.report_requested.emit(entries, main_params)
        self.accept()
