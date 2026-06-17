"""Сервис оркестрации создания и обновления отчётов Grafana → Confluence."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from configuration.app_config import AppConfig
from services.confluence_service import ConfluenceService, ReportSection
from services.grafana_service import Dashboard, GrafanaService, Panel


@dataclass(frozen=True)
class ComparativeReportEntry:
    """Параметры одной секции сравнительного отчёта."""

    dashboard: str
    from_time: str
    to_time: str


class ReportService:
    """Координирует скачивание панелей Grafana и публикацию отчёта в Confluence."""

    def __init__(self, config: AppConfig) -> None:
        """
        Инициализирует сервисы Grafana и Confluence, загружает дашборды.

        Args:
            config: Полная конфигурация приложения.
        """
        self._log = logging.getLogger(__name__)
        self._config = config
        self._confluence_service = ConfluenceService(self._config.confluence)
        self._grafana_service = GrafanaService(
            self._config.grafana,
            parallel=self._config.grafana.async_enabled,
            max_workers=self._parse_max_workers(
                self._config.grafana.max_workers,
                section="grafana",
            ),
        )
        self._dashboards = self._grafana_service.load_dashboards()

    def _parse_max_workers(self, value: str, *, section: str) -> int:
        """Возвращает максимальное число потоков из строкового значения конфигурации."""
        try:
            return max(1, int(value))
        except ValueError:
            self._log.warning(
                "Некорректное значение max_workers в [%s]: %s. Используется 4.",
                section,
                value,
            )
            return 4

    def _get_dashboard(self, dashboard_name: str) -> Dashboard:
        """
        Возвращает дашборд по имени или выбрасывает исключение.

        Args:
            dashboard_name: Ключ дашборда из JSON-конфигурации.

        Raises:
            EOFError: Если дашборд с указанным именем не найден.
        """
        dashboard = self._dashboards.get(dashboard_name)

        if dashboard is None:
            self._log.info("Дашборд не был найден: %s", dashboard_name)
            raise EOFError(f"Дашборд не найден: {dashboard_name}")

        return dashboard

    def _panel_file_path(self, panel: Panel, *, file_prefix: str = "") -> Path:
        """Возвращает путь к PNG-файлу панели во временной директории Grafana."""
        filename = GrafanaService.panel_filename(panel, file_prefix=file_prefix)
        return Path(self._config.grafana.tmp_dir) / filename

    def _upload_single_panel(self, panel: Panel, page_id: str, *, file_prefix: str = "") -> None:
        """Загружает PNG-файл одной панели как вложение на страницу Confluence."""
        self._confluence_service.upload_attachment(
            panel=panel,
            page_id=page_id,
            file_path=self._panel_file_path(panel, file_prefix=file_prefix),
            file_prefix=file_prefix,
        )

    def _upload_panels(self, panels, page_id: str, *, file_prefix: str = "") -> None:
        """Загружает все PNG-файлы панелей как вложения на страницу Confluence."""
        if not self._config.confluence.async_enabled or len(panels) <= 1:
            for panel in panels:
                self._upload_single_panel(panel, page_id, file_prefix=file_prefix)
            return

        max_workers = self._parse_max_workers(
            self._config.confluence.max_workers,
            section="confluence",
        )
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(
                    self._upload_single_panel,
                    panel,
                    page_id,
                    file_prefix=file_prefix,
                )
                for panel in panels
            ]

            for future in as_completed(futures):
                future.result()

    def create_report(
        self,
        from_time: str,
        to_time: str,
        dashboard: str,
        parent_id: str,
        title: str,
    ) -> None:
        """
        Создаёт новый отчёт: скачивает панели и публикует страницу в Confluence.

        Args:
            from_time: Начало временного диапазона графиков.
            to_time: Конец временного диапазона графиков.
            dashboard: Имя дашборда из конфигурации.
            parent_id: Идентификатор родительской страницы в Confluence.
            title: Заголовок создаваемой страницы.
        """
        dashboard_obj = self._get_dashboard(dashboard)

        self._grafana_service.download_grafana_panel(
            dashboard=dashboard_obj,
            from_time=from_time,
            to_time=to_time,
        )

        html_doc = self._confluence_service.build_html_page(dashboard_obj.panels)
        new_page = self._confluence_service.create_page_with_body(
            html=html_doc,
            title=title,
            parent_id=parent_id,
        )

        new_page_id = new_page.get("id")
        self._upload_panels(dashboard_obj.panels, new_page_id)

    def update_report(
        self,
        from_time: str,
        to_time: str,
        dashboard: str,
        page_id: str,
        title: str,
    ) -> None:
        """
        Обновляет существующий отчёт: перескачивает панели и обновляет страницу.

        Args:
            from_time: Начало временного диапазона графиков.
            to_time: Конец временного диапазона графиков.
            dashboard: Имя дашборда из конфигурации.
            page_id: Идентификатор существующей страницы в Confluence.
            title: Новый заголовок страницы.
        """
        dashboard_obj = self._get_dashboard(dashboard)

        self._grafana_service.download_grafana_panel(
            dashboard=dashboard_obj,
            from_time=from_time,
            to_time=to_time,
        )

        html_doc = self._confluence_service.build_html_page(dashboard_obj.panels)
        self._upload_panels(dashboard_obj.panels, page_id)

        self._confluence_service.update_page(
            page_id=page_id,
            title=title,
            html=html_doc,
        )

    def _build_comparative_sections(
        self,
        entries: list[ComparativeReportEntry],
    ) -> list[ReportSection]:
        """Скачивает панели и формирует секции сравнительного отчёта."""
        sections: list[ReportSection] = []

        for index, entry in enumerate(entries, start=1):
            dashboard_obj = self._get_dashboard(entry.dashboard)
            file_prefix = f"section_{index}_"

            self._grafana_service.download_grafana_panel(
                dashboard=dashboard_obj,
                from_time=entry.from_time,
                to_time=entry.to_time,
                file_prefix=file_prefix,
            )

            section_title = (
                f"{entry.dashboard} ({entry.from_time} — {entry.to_time})"
            )
            sections.append(
                ReportSection(
                    title=section_title,
                    panels=dashboard_obj.panels,
                    file_prefix=file_prefix,
                )
            )

        return sections

    def create_comparative_report(
        self,
        entries: list[ComparativeReportEntry],
        parent_id: str,
        title: str,
    ) -> None:
        """
        Создаёт сравнительный отчёт: несколько секций графиков на одной странице.

        Args:
            entries: Список параметров секций (дашборд и период).
            parent_id: Идентификатор родительской страницы в Confluence.
            title: Заголовок создаваемой страницы.
        """
        sections = self._build_comparative_sections(entries)
        html_doc = self._confluence_service.build_comparative_html_page(sections)
        new_page = self._confluence_service.create_page_with_body(
            html=html_doc,
            title=title,
            parent_id=parent_id,
        )

        new_page_id = new_page.get("id")
        for section in sections:
            self._upload_panels(
                section.panels,
                new_page_id,
                file_prefix=section.file_prefix,
            )

    def update_comparative_report(
        self,
        entries: list[ComparativeReportEntry],
        page_id: str,
        title: str,
    ) -> None:
        """
        Обновляет сравнительный отчёт на существующей странице Confluence.

        Args:
            entries: Список параметров секций (дашборд и период).
            page_id: Идентификатор существующей страницы в Confluence.
            title: Новый заголовок страницы.
        """
        sections = self._build_comparative_sections(entries)
        html_doc = self._confluence_service.build_comparative_html_page(sections)

        for section in sections:
            self._upload_panels(
                section.panels,
                page_id,
                file_prefix=section.file_prefix,
            )

        self._confluence_service.update_page(
            page_id=page_id,
            title=title,
            html=html_doc,
        )

    def reload_dashboards(self) -> None:
        """Перезагружает список дашбордов из JSON-файла конфигурации."""
        self._dashboards = self._grafana_service.load_dashboards()

    def get_dashboards(self) -> dict[str, Dashboard]:
        """
        Возвращает текущий кэш загруженных дашбордов.

        Returns:
            Словарь {имя_дашборда: Dashboard}.
        """
        return self._dashboards
