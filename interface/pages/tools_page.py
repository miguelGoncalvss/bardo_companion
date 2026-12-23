"""Interactive Tools, Permissions, Allowlists, and Audit Log console for Bardo v0.3."""

from __future__ import annotations

import json
import shutil

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.orchestrator import BardoOrchestrator
from core.permissions import PermissionLevel, ToolAuditEntry
from interface.components.icons import icon_size, make_icon, set_label_icon
from interface.components.layout import PageHeader, card, divider, scroll_page, section_title
from interface.plugin_examples import example_plugin_path
from interface.styles.theme import PALETTE, px, set_tone

_PERM_TONE: dict[PermissionLevel, str] = {
    PermissionLevel.SAFE_READ: "success",
    PermissionLevel.FS_READ: "info",
    PermissionLevel.SENSITIVE_ACTION: "warning",
    PermissionLevel.NETWORK: "danger",
    PermissionLevel.PROJECT_WRITE: "warning",
}

_AUDIT_TONE: dict[str, str] = {
    "success": "success",
    "denied": "warning",
    "error": "danger",
}


# What each tool is for, in the order people look for them (plugins come last).
_TOOL_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "system",
        (
            "get_system_info",
            "list_processes",
            "analyze_storage",
            "capture_screen",
            "read_clipboard",
            "read_screen_text",
            "clipboard_history",
        ),
    ),
    (
        "files",
        (
            "search_knowledge",
            "list_knowledge_documents",
            "read_file",
            "search_files",
            "save_note",
            "clean_image_metadata",
            "plan_folder_organization",
            "organize_folder",
            "undo_folder_organization",
        ),
    ),
    ("workshop", ("print_quote", "print_jobs", "print_job_add", "print_job_move")),
    (
        "routine",
        (
            "notebook_add",
            "notebook_list",
            "notebook_done",
            "set_reminder",
            "list_reminders",
            "cancel_reminder",
            "search_conversations",
        ),
    ),
    ("apps_web", ("open_application", "web_search", "read_web_page")),
    (
        "project",
        (
            "list_project_files",
            "read_project_file",
            "search_project",
            "write_project_file",
            "edit_project_file",
            "create_project_folder",
            "run_project_tests",
        ),
    ),
)


def tool_group(tool_name: str, is_plugin: bool) -> str:
    if is_plugin:
        return "plugins"
    return next((group for group, names in _TOOL_GROUPS if tool_name in names), "other")


class ToolsPage(QWidget):
    """What Bardo may do on this computer: tools by purpose, folders, apps and history."""

    def __init__(self, orchestrator: BardoOrchestrator, parent: QWidget | None = None, embedded: bool = False) -> None:
        """``embedded``: the Permissões panel of Ajustes."""
        super().__init__(parent)
        self._orchestrator = orchestrator
        self._i18n = orchestrator.i18n

        layout = scroll_page(self, max_width=px(780) if embedded else 1040, top=12 if embedded else 32)

        # Header
        self._header = PageHeader(self)
        self._title = self._header.title
        self._subtitle = self._header.subtitle
        self._header.setVisible(not embedded)
        layout.addWidget(self._header)

        # Security policy & master toggle banner
        sec_card, sec_layout = card(self)
        sec_layout.setSpacing(12)

        sec_head = QHBoxLayout()
        sec_head.setSpacing(8)
        shield_icon = QLabel(sec_card)
        set_label_icon(shield_icon, "shield", "success_text", 18)
        sec_head.addWidget(shield_icon)
        self._sec_title = QLabel(sec_card)
        self._sec_title.setObjectName("SecurityTitle")
        sec_head.addWidget(self._sec_title, stretch=1)
        sec_layout.addLayout(sec_head)

        self._sec_body = QLabel(sec_card)
        self._sec_body.setObjectName("MutedText")
        self._sec_body.setWordWrap(True)
        sec_layout.addWidget(self._sec_body)

        sec_layout.addWidget(divider(sec_card))

        self._master_toggle = QCheckBox(sec_card)
        self._master_toggle.setObjectName("Switch")
        self._master_toggle.setChecked(self._orchestrator.permissions.tools_enabled)
        self._master_toggle.toggled.connect(self._on_master_toggled)
        sec_layout.addWidget(self._master_toggle)
        layout.addWidget(sec_card)

        # Registered tools section
        self._sec_registered = section_title(self, layout)
        self._tool_controls: list[tuple[str, QLabel, QLabel, QCheckBox, PermissionLevel]] = []
        self._tools_host = QWidget(self)
        self._tools_layout = QVBoxLayout(self._tools_host)
        self._tools_layout.setContentsMargins(0, 0, 0, 0)
        self._tools_layout.setSpacing(12)
        layout.addWidget(self._tools_host)
        self._build_tool_cards()

        # Plugins section
        self._sec_plugins = section_title(self, layout)
        plugins_card, plugins_layout = card(self)
        self._plugins_warning = QLabel(plugins_card)
        self._plugins_warning.setObjectName("Feedback")
        self._plugins_warning.setWordWrap(True)
        set_tone(self._plugins_warning, "warning")
        plugins_layout.addWidget(self._plugins_warning)
        self._plugins_list = QVBoxLayout()
        self._plugins_list.setSpacing(0)
        plugins_layout.addLayout(self._plugins_list)
        plugin_buttons = QHBoxLayout()
        self._open_plugins_btn = QPushButton(plugins_card)
        self._open_plugins_btn.setObjectName("SecondaryButton")
        self._open_plugins_btn.clicked.connect(self._open_plugins_folder)
        self._example_plugin_btn = QPushButton(plugins_card)
        self._example_plugin_btn.setObjectName("GhostButton")
        self._example_plugin_btn.clicked.connect(self._install_example_plugin)
        for button in (self._open_plugins_btn, self._example_plugin_btn):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            plugin_buttons.addWidget(button)
        plugin_buttons.addStretch(1)
        plugins_layout.addLayout(plugin_buttons)
        self._plugin_feedback = QLabel(plugins_card)
        self._plugin_feedback.setObjectName("Feedback")
        self._plugin_feedback.setWordWrap(True)
        self._plugin_feedback.setVisible(False)
        plugins_layout.addWidget(self._plugin_feedback)
        layout.addWidget(plugins_card)

        # Authorized directories section
        self._sec_dirs = section_title(self, layout)
        dirs_card, dirs_outer = card(self)
        dirs_outer.setSpacing(12)

        dirs_btn_row = QHBoxLayout()
        self._add_dir_btn = QPushButton(dirs_card)
        self._add_dir_btn.setObjectName("SecondaryButton")
        self._add_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_dir_btn.setIcon(make_icon("plus", PALETTE["text_primary"], 16))
        self._add_dir_btn.setIconSize(icon_size(16))
        self._add_dir_btn.clicked.connect(self._on_add_directory)
        dirs_btn_row.addWidget(self._add_dir_btn)
        dirs_btn_row.addStretch(1)
        dirs_outer.addLayout(dirs_btn_row)

        self._dirs_list_layout = QVBoxLayout()
        self._dirs_list_layout.setSpacing(8)
        dirs_outer.addLayout(self._dirs_list_layout)
        layout.addWidget(dirs_card)

        # Allowed applications section
        self._sec_apps = section_title(self, layout)
        apps_card, apps_outer = card(self)
        apps_outer.setSpacing(12)

        add_app_row = QHBoxLayout()
        add_app_row.setSpacing(8)
        self._app_alias_input = QLineEdit(apps_card)
        self._app_exec_input = QLineEdit(apps_card)
        self._add_app_btn = QPushButton(apps_card)
        self._add_app_btn.setObjectName("SecondaryButton")
        self._add_app_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_app_btn.setIcon(make_icon("plus", PALETTE["text_primary"], 16))
        self._add_app_btn.setIconSize(icon_size(16))
        self._add_app_btn.clicked.connect(self._on_add_app)
        add_app_row.addWidget(self._app_alias_input, stretch=1)
        add_app_row.addWidget(self._app_exec_input, stretch=2)
        add_app_row.addWidget(self._add_app_btn)
        apps_outer.addLayout(add_app_row)

        self._app_feedback = QLabel("", apps_card)
        self._app_feedback.setObjectName("Feedback")
        set_tone(self._app_feedback, "danger")
        self._app_feedback.setVisible(False)
        apps_outer.addWidget(self._app_feedback)

        self._apps_list_layout = QVBoxLayout()
        self._apps_list_layout.setSpacing(8)
        apps_outer.addLayout(self._apps_list_layout)
        layout.addWidget(apps_card)

        # Audit log section
        audit_row = QHBoxLayout()
        self._sec_audit = QLabel(self)
        self._sec_audit.setObjectName("SectionTitle")
        layout.addSpacing(16)
        audit_row.addWidget(self._sec_audit)
        audit_row.addStretch(1)

        self._refresh_audit_btn = QPushButton(self)
        self._refresh_audit_btn.setObjectName("SecondaryButton")
        self._refresh_audit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_audit_btn.setIcon(make_icon("refresh", PALETTE["text_primary"], 15))
        self._refresh_audit_btn.setIconSize(icon_size(15))
        self._refresh_audit_btn.clicked.connect(self.refresh_view)
        audit_row.addWidget(self._refresh_audit_btn)
        layout.addLayout(audit_row)

        audit_card, self._audit_layout = card(self)
        self._audit_layout.setSpacing(8)
        layout.addWidget(audit_card)

        layout.addStretch(1)
        self.retranslate()
        self.refresh_view()

    def _on_master_toggled(self, checked: bool) -> None:
        self._orchestrator.permissions.set_tools_enabled(checked)
        self._orchestrator.persist_permissions()

    def _on_tool_toggled(self, tool_name: str, checked: bool) -> None:
        self._orchestrator.permissions.set_tool_enabled(tool_name, checked)
        self._orchestrator.persist_permissions()

    def _on_add_directory(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            self._i18n.t("tools.select_directory_title"),
        )
        if not selected:
            return
        try:
            self._orchestrator.permissions.add_authorized_directory(selected)
            self._orchestrator.persist_permissions()
            self.refresh_view()
        except ValueError:
            pass

    def _on_remove_directory(self, directory: str) -> None:
        self._orchestrator.permissions.remove_authorized_directory(directory)
        self._orchestrator.persist_permissions()
        self.refresh_view()

    def _on_add_app(self) -> None:
        alias = self._app_alias_input.text().strip()
        executable = self._app_exec_input.text().strip()
        if not alias or not executable:
            return
        try:
            self._orchestrator.permissions.add_allowed_application(alias, executable)
            self._orchestrator.persist_permissions()
            self._app_alias_input.clear()
            self._app_exec_input.clear()
            self._app_feedback.setVisible(False)
            self.refresh_view()
        except ValueError as exc:
            self._app_feedback.setText(str(exc))
            self._app_feedback.setVisible(True)

    def _on_remove_app(self, alias: str) -> None:
        self._orchestrator.permissions.remove_allowed_application(alias)
        self._orchestrator.persist_permissions()
        self.refresh_view()

    @staticmethod
    def _clear_layout(target_layout: QVBoxLayout) -> None:
        while target_layout.count():
            child = target_layout.takeAt(0)
            widget = child.widget() if child is not None else None
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _build_tool_cards(self) -> None:
        """(Re)create the tool rows, one card per group (plugins add and remove tools live)."""
        self._clear_layout(self._tools_layout)
        self._tool_controls = []
        self._tool_names: list[QLabel] = []
        self._group_labels: list[tuple[QLabel, str]] = []
        plugins = self._orchestrator.plugins
        order = [group for group, _ in _TOOL_GROUPS] + ["plugins", "other"]
        by_group: dict[str, list] = {group: [] for group in order}
        for tool in self._orchestrator.tool_registry.list_tools():
            by_group[tool_group(tool.name, bool(plugins.is_plugin_tool(tool.name)))].append(tool)
        for group in order:
            tools = by_group[group]
            if not tools:
                continue
            group_label = QLabel(self._tools_host)
            group_label.setObjectName("GroupLabel")
            self._tools_layout.addWidget(group_label)
            self._group_labels.append((group_label, group))
            group_card, group_rows = card(self._tools_host)
            group_rows.setContentsMargins(16, 4, 16, 4)
            group_rows.setSpacing(0)
            self._tools_layout.addWidget(group_card)
            for index, tool in enumerate(tools):
                if index:
                    group_rows.addWidget(divider(group_card))
                group_rows.addWidget(self._tool_row(group_card, tool, plugins))
        self._translate_tool_cards()

    def _tool_row(self, t_card: QWidget, tool, plugins) -> QWidget:
        row_host = QWidget(t_card)
        t_vbox = QVBoxLayout(row_host)
        t_vbox.setContentsMargins(0, 12, 0, 12)
        row_layout = QHBoxLayout()
        row_layout.setSpacing(12)
        info_box = QVBoxLayout()
        info_box.setSpacing(4)
        name_lbl = QLabel(tool.name, t_card)
        name_lbl.setObjectName("ToolTitle")
        name_lbl.setToolTip(tool.name)  # the technical name, for the curious
        name_lbl.setProperty("toolName", tool.name)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(name_lbl)
        plugin_name = plugins.is_plugin_tool(tool.name)
        if plugin_name:
            tag = QLabel(self._i18n.t("tools.plugin_tag", name=plugin_name), t_card)
            tag.setObjectName("Badge")
            set_tone(tag, "info")
            name_row.addWidget(tag)
        name_row.addStretch(1)
        desc_lbl = QLabel(t_card)
        desc_lbl.setObjectName("MutedText")
        desc_lbl.setWordWrap(True)
        desc_lbl.setProperty("fallback", tool.description)
        info_box.addLayout(name_row)
        info_box.addWidget(desc_lbl)
        row_layout.addLayout(info_box, stretch=1)
        perm_lbl = QLabel(t_card)
        perm_lbl.setObjectName("Badge")
        set_tone(perm_lbl, _PERM_TONE[tool.permission_level])
        row_layout.addWidget(perm_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)
        enabled_chk = QCheckBox(t_card)
        enabled_chk.setObjectName("Switch")
        enabled_chk.setChecked(tool.name not in self._orchestrator.permissions.disabled_tools)
        enabled_chk.toggled.connect(lambda checked, tname=tool.name: self._on_tool_toggled(tname, checked))
        row_layout.addWidget(enabled_chk, alignment=Qt.AlignmentFlag.AlignVCenter)
        t_vbox.addLayout(row_layout)
        self._tool_controls.append((tool.name, desc_lbl, perm_lbl, enabled_chk, tool.permission_level))
        self._tool_names.append(name_lbl)
        return row_host

    def _translate_tool_cards(self) -> None:
        t = self._i18n.t
        for label, group in getattr(self, "_group_labels", []):
            label.setText(t(f"tools.group.{group}"))
        for name_lbl in getattr(self, "_tool_names", []):
            name = name_lbl.property("toolName")
            key = f"tools.item.{name}.name"
            human = t(key)
            name_lbl.setText(human if human != key else str(name).replace("_", " ").capitalize())
        for tool_name, desc_lbl, perm_lbl, chk, level in self._tool_controls:
            key = f"tools.item.{tool_name}.desc"
            text = t(key)
            desc_lbl.setText(desc_lbl.property("fallback") if text == key else text)  # plugins: own text
            perm_lbl.setText(t(f"tools.perm.{level.value}"))
            chk.setText("")
            chk.setAccessibleName(t("tools.enabled"))
            chk.setToolTip(t("tools.enabled"))

    # ----- plugins --------------------------------------------------------------------

    def _refresh_plugins(self) -> None:
        self._clear_layout(self._plugins_list)
        t = self._i18n.t
        plugins = self._orchestrator.plugins.discover()
        if not plugins:
            empty = QLabel(t("tools.plugins_empty"))
            empty.setObjectName("MutedText")
            empty.setContentsMargins(0, 8, 0, 8)
            self._plugins_list.addWidget(empty)
        for index, plugin in enumerate(plugins):
            if index:
                self._plugins_list.addWidget(divider())
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 8, 0, 8)
            texts = QVBoxLayout()
            texts.setSpacing(4)
            title = QLabel(f"{plugin.name}.py")
            title.setObjectName("ToolName")
            texts.addWidget(title)
            if plugin.error:
                detail = QLabel(t("tools.plugin_error", error=plugin.error[:160]))
                detail.setObjectName("Feedback")
                set_tone(detail, "danger")
            else:
                tools = ", ".join(plugin.tools) if plugin.tools else t("tools.plugin_off")
                detail = QLabel(tools)
                detail.setObjectName("MutedText")
            detail.setWordWrap(True)
            texts.addWidget(detail)
            row_layout.addLayout(texts, stretch=1)
            toggle = QCheckBox()
            toggle.setObjectName("Switch")
            toggle.setAccessibleName(t("tools.enabled"))
            toggle.setChecked(plugin.enabled)
            toggle.toggled.connect(lambda checked, name=plugin.name: self._on_plugin_toggled(name, checked))
            row_layout.addWidget(toggle)
            self._plugins_list.addWidget(row)

    def _on_plugin_toggled(self, name: str, enabled: bool) -> None:
        t = self._i18n.t
        if enabled:
            reply = QMessageBox.question(
                self,
                t("tools.plugin_confirm_title"),
                t("tools.plugin_confirm_body", name=name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self._refresh_plugins()
                return
        try:
            self._orchestrator.set_plugin_enabled(name, enabled)
            self._plugin_message(t("tools.plugin_on" if enabled else "tools.plugin_off_done", name=name), "success")
        except Exception as exc:
            self._plugin_message(t("tools.plugin_error", error=str(exc)[:160]), "danger")
        self._build_tool_cards()
        self._refresh_plugins()

    def _plugin_message(self, text: str, tone: str) -> None:
        self._plugin_feedback.setText(text)
        set_tone(self._plugin_feedback, tone)
        self._plugin_feedback.setVisible(True)

    def _open_plugins_folder(self) -> None:
        folder = self._orchestrator.plugins.plugins_dir
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _install_example_plugin(self) -> None:
        source = example_plugin_path()
        folder = self._orchestrator.plugins.plugins_dir
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / source.name
        if not target.exists():
            shutil.copy2(source, target)
        self._plugin_message(self._i18n.t("tools.plugin_example_installed", name=target.name), "info")
        self._refresh_plugins()

    def refresh_view(self) -> None:
        """Refresh toggle states, directories, allowlist, and SQLite audit log."""
        self._master_toggle.blockSignals(True)
        self._master_toggle.setChecked(self._orchestrator.permissions.tools_enabled)
        self._master_toggle.blockSignals(False)

        disabled = self._orchestrator.permissions.disabled_tools
        for tool_name, _desc, _perm, chk, _level in self._tool_controls:
            chk.blockSignals(True)
            chk.setChecked(tool_name not in disabled)
            chk.blockSignals(False)

        # Authorized directories
        self._clear_layout(self._dirs_list_layout)
        remove_txt = self._i18n.t("tools.remove")
        for directory in self._orchestrator.permissions.authorized_directories:
            dir_str = str(directory)
            row = QWidget()
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(4, 4, 4, 4)
            lbl = QLabel(dir_str, row)
            lbl.setObjectName("PathText")
            r_layout.addWidget(lbl, stretch=1)
            btn = QPushButton(remove_txt, row)
            btn.setObjectName("GhostButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, d=dir_str: self._on_remove_directory(d))
            r_layout.addWidget(btn)
            self._dirs_list_layout.addWidget(row)

        # Allowed applications
        self._clear_layout(self._apps_list_layout)
        for alias, exe in sorted(self._orchestrator.permissions.allowed_applications.items()):
            row = QWidget()
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(4, 4, 4, 4)
            alias_lbl = QLabel(alias, row)
            alias_lbl.setObjectName("AliasText")
            exe_lbl = QLabel(f"→  {exe}", row)
            exe_lbl.setObjectName("PathTextMuted")
            r_layout.addWidget(alias_lbl)
            r_layout.addWidget(exe_lbl, stretch=1)
            btn = QPushButton(remove_txt, row)
            btn.setObjectName("GhostButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, a=alias: self._on_remove_app(a))
            r_layout.addWidget(btn)
            self._apps_list_layout.addWidget(row)

        # Audit log
        self._clear_layout(self._audit_layout)
        entries: list[ToolAuditEntry] = self._orchestrator.permissions.list_audit_logs(limit=25)
        if not entries:
            empty = QLabel(self._i18n.t("tools.audit.empty"))
            empty.setObjectName("MutedText")
            self._audit_layout.addWidget(empty)
            return

        for entry in entries:
            item_w = QFrame()
            item_w.setObjectName("AuditItem")
            i_layout = QVBoxLayout(item_w)
            i_layout.setContentsMargins(12, 8, 12, 8)
            i_layout.setSpacing(4)

            top = QHBoxLayout()
            tname = QLabel(entry.tool_name, item_w)
            tname.setObjectName("AuditTool")
            top.addWidget(tname)

            args_str = json.dumps(entry.arguments, ensure_ascii=False)
            args_lbl = QLabel(args_str[:90] + ("..." if len(args_str) > 90 else ""), item_w)
            args_lbl.setObjectName("AuditArgs")
            top.addWidget(args_lbl, stretch=1)

            status_badge = QLabel(self._i18n.t(f"tools.audit.status.{entry.status}"), item_w)
            status_badge.setObjectName("Badge")
            set_tone(status_badge, _AUDIT_TONE.get(entry.status, "info"))
            top.addWidget(status_badge)
            i_layout.addLayout(top)

            summary_lbl = QLabel(entry.summary, item_w)
            summary_lbl.setWordWrap(True)
            summary_lbl.setObjectName("AuditSummary")
            i_layout.addWidget(summary_lbl)

            local_dt = entry.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
            meta_lbl = QLabel(
                self._i18n.t(
                    "tools.audit.meta",
                    date=local_dt,
                    decision=entry.decision,
                    ms=entry.duration_ms,
                ),
                item_w,
            )
            meta_lbl.setObjectName("MutedText")
            i_layout.addWidget(meta_lbl)

            self._audit_layout.addWidget(item_w)

    def retranslate(self) -> None:
        self._title.setText(self._i18n.t("tools.title"))
        self._subtitle.setText(self._i18n.t("tools.subtitle"))
        self._sec_title.setText(self._i18n.t("tools.security_title"))
        self._sec_body.setText(self._i18n.t("tools.security_body"))
        self._master_toggle.setText(self._i18n.t("tools.master_toggle"))

        self._sec_registered.setText(self._i18n.t("tools.section.registered"))
        self._sec_dirs.setText(self._i18n.t("tools.section.directories"))
        self._sec_apps.setText(self._i18n.t("tools.section.apps"))
        self._sec_audit.setText(self._i18n.t("tools.section.audit"))

        self._translate_tool_cards()
        self._sec_plugins.setText(self._i18n.t("tools.section.plugins"))
        self._plugins_warning.setText(self._i18n.t("tools.plugins_warning"))
        self._open_plugins_btn.setText(self._i18n.t("tools.plugins_open"))
        self._example_plugin_btn.setText(self._i18n.t("tools.plugins_example"))
        self._refresh_plugins()

        self._add_dir_btn.setText(f" {self._i18n.t('tools.add_directory')}")
        self._app_alias_input.setPlaceholderText(self._i18n.t("tools.app_alias_placeholder"))
        self._app_exec_input.setPlaceholderText(self._i18n.t("tools.app_exec_placeholder"))
        self._add_app_btn.setText(f" {self._i18n.t('tools.add_app')}")
        self._refresh_audit_btn.setText(f" {self._i18n.t('tools.audit.refresh')}")
        self.refresh_view()
