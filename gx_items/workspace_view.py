from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QLabel, QLineEdit
from PySide6.QtWidgets import QMessageBox, QPushButton

from .appmessage import appmessage
from .gx_connection import probe, server_data_folder


class WorkspaceDialog(QDialog):
    def __init__(self, studio, focus="client"):
        super().__init__(studio)
        self.studio = studio
        self.setWindowTitle(appmessage("workspace_settings_2"))
        self.resize(675, 205)
        layout = QGridLayout(self)
        layout.setColumnStretch(1, 1)
        self.fields = {}
        for row, (key, label, path, automatic) in enumerate((
            ("client", "Client Data", studio.client_data, False),
            ("server", "Server Data", studio.server_folder, True),
            ("sqlite", "SQLite", studio.manual_database, True),
        )):
            field = QLineEdit(str(path) if path else "")
            field.setPlaceholderText(appmessage("automatic") if automatic else appmessage("no_folder_selected"))
            self.fields[key] = field
            heading = QLabel(label)
            heading.setBuddy(field)
            browse = QPushButton(appmessage("browse"))
            browse.setAutoDefault(False)
            browse.clicked.connect(lambda _, key=key: self.browse(key))
            clear = QPushButton(appmessage("automatic") if automatic else appmessage("clear"))
            clear.setAutoDefault(False)
            clear.clicked.connect(field.clear)
            layout.addWidget(heading, row, 0)
            layout.addWidget(field, row, 1)
            layout.addWidget(browse, row, 2)
            layout.addWidget(clear, row, 3)
        note = QLabel(appmessage("server_data_contains_gx_world_files_such_as_game"))
        note.setWordWrap(True)
        layout.addWidget(note, 3, 1, 1, 3)
        backups = QLabel(str(studio.backup_folder()))
        backups.setTextFormat(Qt.TextFormat.PlainText)
        backups.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(QLabel(appmessage("backups")), 4, 0)
        layout.addWidget(backups, 4, 1, 1, 3)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons, 5, 0, 1, 4)
        self.fields[focus].setFocus()

    def browse(self, key):
        field = self.fields[key]
        initial = field.text().strip() or str(self.studio.studio_dir)
        if key == "sqlite":
            path, _ = QFileDialog.getOpenFileName(
                self, appmessage("select_gx_sqlite"), initial, "SQLite (*.sqlite *.sqlite3 *.db);;All Files (*)",
            )
        else:
            title = appmessage("select_client_data_folder") if key == "client" else appmessage("workspace_view_select_gx_server_or_server_data_folder")
            path = QFileDialog.getExistingDirectory(self, title, initial)
        if path:
            field.setText(path)

    def accept(self):
        studio = self.studio
        paths = {key: studio.studio_dir / Path(value).expanduser() if (value := field.text().strip()) else None
                 for key, field in self.fields.items()}
        try:
            client, server, database = (paths[key] for key in ("client", "server", "sqlite"))
            if client is not None and client != studio.client_data:
                client = studio.resolve_client_data(client)
            if server is not None and server != studio.server_folder:
                server = server.resolve(strict=True)
                if server_data_folder(server) is None:
                    raise ValueError(appmessage("select_a_gx_server_install_folder_or_its_data"))
            if database is not None and database != studio.manual_database:
                status = probe(database, appmessage("workspace_view_selected_manually"))
                if not status.connected:
                    raise ValueError(appmessage("could_not_open_gx_sqlite_0_1", f'{database}', f'{status.detail}'))
                database = status.path
        except (OSError, RuntimeError, ValueError) as error:
            QMessageBox.warning(self, appmessage("workspace_settings_2"), str(error))
            return
        if studio.apply_workspace(client, server, database):
            super().accept()
