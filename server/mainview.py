import sys
import os
import ast
import http.client
from urllib.parse import urlencode
from json import loads
from circuitView import CircuitViewerDialog
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QStackedWidget,
    QMessageBox, QListWidget, QFileDialog, QGroupBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QFrame
)
from PyQt5.QtCore import Qt


STYLESHEET = """
QMainWindow {
    background-color: #f4f6f9;
}
QFrame#Card {
    background-color: #ffffff;
    border: 1px solid #dcdde1;
    border-radius: 10px;
}
QLabel#Title {
    font-size: 20px;
    font-weight: bold;
    color: #2f3640;
}
QLabel#Subtitle {
    font-size: 13px;
    color: #718093;
}
QLineEdit, QComboBox {
    padding: 8px 10px;
    border: 1px solid #ced6e0;
    border-radius: 6px;
    font-size: 14px;
    background-color: #ffffff;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #0984e3;
}
QPushButton {
    padding: 9px 16px;
    border-radius: 6px;
    font-size: 14px;
    font-weight: bold;
    background-color: #0984e3;
    color: white;
    border: none;
}
QPushButton:hover {
    background-color: #0773c5;
}
QPushButton#SecondaryBtn {
    background-color: #dfe6e9;
    color: #2d3436;
}
QPushButton#SecondaryBtn:hover {
    background-color: #b2bec3;
}
QPushButton#DangerBtn {
    background-color: #d63031;
    color: white;
}
QPushButton#DangerBtn:hover {
    background-color: #b71c1c;
}
QGroupBox {
    font-weight: bold;
    font-size: 14px;
    border: 1px solid #dcdde1;
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 12px;
    background-color: #ffffff;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: #2f3640;
}
"""


class VirtualLabClient:
    """Cliente HTTP que implementa el protocolo exacto de virtuallab_server.py."""

    def __init__(self, host="127.0.0.1", port=80):
        self.host = host
        self.port = int(port)

    def set_server(self, host, port):
        self.host = host.strip()
        self.port = int(port)

    def _request(self, method, path, params=None, headers=None, raw_body=None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=10)
        req_headers = headers.copy() if headers else {}
        body = None

        if raw_body is not None:
            body = raw_body
            req_headers["Content-Length"] = str(len(body))
        elif params is not None:
            body = urlencode(params).encode("utf-8")
            req_headers["Content-Type"] = "application/x-www-form-urlencoded"
            req_headers["Content-Length"] = str(len(body))

        try:
            conn.request(method, path, body=body, headers=req_headers)
            response = conn.getresponse()
            status = response.status
            data = response.read()
            return status, data
        finally:
            conn.close()

    def register(self, name, user_id, role, password):
        _, data = self._request("POST", "/register", params={
            "name": name,
            "id": user_id,
            "role": role,
            "password": password
        })
        return data.decode("utf-8", errors="replace")

    def login(self, user_id, password):
        _, data = self._request("POST", "/login", params={
            "id": user_id,
            "password": password
        })
        return data.decode("utf-8", errors="replace")

    def logout(self, user_id):
        _, data = self._request("POST", "/logout", params={
            "id": user_id
        })
        return data.decode("utf-8", errors="replace")

    def upload_lab(self, user_id, file_name, file_data):
        _, data = self._request(
            "POST",
            "/upload_lab",
            headers={
                "X-File-Name": file_name,
                "X-Client-ID": user_id,
                "Content-Type": "application/octet-stream"
            },
            raw_body=file_data
        )
        return data.decode("utf-8", errors="replace")

    def assign_lab(self, user_id, lab_name, student_id):
        _, data = self._request("POST", "/assign_lab", params={
            "id": user_id,
            "lab_name": lab_name,
            "student_id": student_id
        })
        return data.decode("utf-8", errors="replace")

    def download_lab(self, user_id, file_name):
        status, data = self._request(
            "GET",
            "/download_lab",
            headers={
                "X-Client-ID": user_id,
                "X-File-Name": file_name
            }
        )
        if status == 200:
            return data
        return data.decode("utf-8", errors="replace")

    def list_student_labs(self, user_id):
        _, data = self._request("GET", "/list_student_labs", params={"id": user_id})
        text = data.decode("utf-8", errors="replace")
        if text.startswith("[") and text.endswith("]"):
            return ast.literal_eval(text)
        return text

    def list_professors_labs(self, user_id):
        _, data = self._request("GET", "/list_professors_labs", params={"id": user_id})
        text = data.decode("utf-8", errors="replace")
        if text.startswith("[") and text.endswith("]"):
            return ast.literal_eval(text)
        return text

    def list_students(self, user_id):
        _, data = self._request("GET", "/list_students", params={"id": user_id})
        text = data.decode("utf-8", errors="replace")
        if text == "error":
            return "error"
        return loads(text)


class LoginView(QWidget):
    def __init__(self, client, switch_to_register, on_login_success):
        super().__init__()
        self.client = client
        self.switch_to_register = switch_to_register
        self.on_login_success = on_login_success
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setAlignment(Qt.AlignCenter)

        card = QFrame()
        card.setObjectName("Card")
        card.setFixedWidth(400)
        layout = QVBoxLayout(card)
        layout.setSpacing(10)
        layout.setContentsMargins(28, 28, 28, 28)

        title = QLabel("VirtualLab - Iniciar Sesión")
        title.setObjectName("Title")
        title.setAlignment(Qt.AlignCenter)

        subtitle = QLabel("Conéctate al servidor de prácticas")
        subtitle.setObjectName("Subtitle")
        subtitle.setAlignment(Qt.AlignCenter)

        # Configuración de conexión al servidor HTTP
        server_layout = QHBoxLayout()
        self.host_input = QLineEdit("127.0.0.1")
        self.host_input.setPlaceholderText("IP Servidor")
        self.port_input = QLineEdit("8000")
        self.port_input.setPlaceholderText("Puerto")
        self.port_input.setFixedWidth(80)
        server_layout.addWidget(QLabel("Servidor:"))
        server_layout.addWidget(self.host_input)
        server_layout.addWidget(self.port_input)

        self.id_input = QLineEdit()
        self.id_input.setPlaceholderText("ID de usuario")

        self.pass_input = QLineEdit()
        self.pass_input.setPlaceholderText("Contraseña")
        self.pass_input.setEchoMode(QLineEdit.Password)
        self.pass_input.returnPressed.connect(self.handle_login)

        login_btn = QPushButton("Iniciar Sesión")
        login_btn.clicked.connect(self.handle_login)

        register_btn = QPushButton("¿No tienes cuenta? Regístrate")
        register_btn.setObjectName("SecondaryBtn")
        register_btn.clicked.connect(self.go_register)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)
        layout.addLayout(server_layout)
        layout.addWidget(QLabel("ID:"))
        layout.addWidget(self.id_input)
        layout.addWidget(QLabel("Contraseña:"))
        layout.addWidget(self.pass_input)
        layout.addSpacing(8)
        layout.addWidget(login_btn)
        layout.addWidget(register_btn)

        main_layout.addWidget(card)

    def _update_server_config(self):
        host = self.host_input.text().strip() or "127.0.0.1"
        port_text = self.port_input.text().strip() or "80"
        if not port_text.isdigit():
            raise ValueError("El puerto debe ser un número entero.")
        self.client.set_server(host, int(port_text))

    def go_register(self):
        try:
            self._update_server_config()
            self.switch_to_register()
        except ValueError as e:
            QMessageBox.warning(self, "Puerto inválido", str(e))

    def handle_login(self):
        user_id = self.id_input.text().strip()
        password = self.pass_input.text().strip()

        if not user_id or not password:
            QMessageBox.warning(self, "Campos vacíos", "Por favor ingresa tu ID y contraseña.")
            return

        try:
            self._update_server_config()
            response = self.client.login(user_id, password)
        except ValueError as e:
            QMessageBox.warning(self, "Puerto inválido", str(e))
            return
        except Exception as e:
            QMessageBox.critical(self, "Error de conexión", f"No se pudo conectar al servidor:\n{e}")
            return

        if response == "Session was succesfully opened":
            # Determinar el rol consultando los endpoints autorizados del servidor
            try:
                prof_check = self.client.list_professors_labs(user_id)
                if prof_check != "error":
                    role = "professor"
                else:
                    stud_check = self.client.list_student_labs(user_id)
                    if stud_check != "error":
                        role = "student"
                    else:
                        QMessageBox.critical(self, "Error", "No se pudo verificar el rol del usuario.")
                        return

                self.id_input.clear()
                self.pass_input.clear()
                self.on_login_success({"id": user_id, "role": role})
            except Exception as e:
                QMessageBox.critical(self, "Error de red", f"Error verificando rol:\n{e}")
        else:
            QMessageBox.critical(self, "Acceso denegado", "ID o contraseña incorrectos.")


class RegisterView(QWidget):
    def __init__(self, client, switch_to_login):
        super().__init__()
        self.client = client
        self.switch_to_login = switch_to_login
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setAlignment(Qt.AlignCenter)

        card = QFrame()
        card.setObjectName("Card")
        card.setFixedWidth(400)
        layout = QVBoxLayout(card)
        layout.setSpacing(10)
        layout.setContentsMargins(28, 28, 28, 28)

        title = QLabel("Crear Cuenta")
        title.setObjectName("Title")
        title.setAlignment(Qt.AlignCenter)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Nombre completo")

        self.id_input = QLineEdit()
        self.id_input.setPlaceholderText("Identificador único (ID)")

        self.role_combo = QComboBox()
        self.role_combo.addItem("Estudiante (student)", "student")
        self.role_combo.addItem("Profesor (professor)", "professor")

        self.pass_input = QLineEdit()
        self.pass_input.setPlaceholderText("Contraseña")
        self.pass_input.setEchoMode(QLineEdit.Password)

        register_btn = QPushButton("Registrar Usuario")
        register_btn.clicked.connect(self.handle_register)

        back_btn = QPushButton("Volver al Login")
        back_btn.setObjectName("SecondaryBtn")
        back_btn.clicked.connect(self.switch_to_login)

        layout.addWidget(title)
        layout.addSpacing(6)
        layout.addWidget(QLabel("Nombre:"))
        layout.addWidget(self.name_input)
        layout.addWidget(QLabel("ID:"))
        layout.addWidget(self.id_input)
        layout.addWidget(QLabel("Rol:"))
        layout.addWidget(self.role_combo)
        layout.addWidget(QLabel("Contraseña:"))
        layout.addWidget(self.pass_input)
        layout.addSpacing(8)
        layout.addWidget(register_btn)
        layout.addWidget(back_btn)

        main_layout.addWidget(card)

    def handle_register(self):
        name = self.name_input.text().strip()
        user_id = self.id_input.text().strip()
        role = self.role_combo.currentData()
        password = self.pass_input.text().strip()

        if not all([name, user_id, role, password]):
            QMessageBox.warning(self, "Campos incompletos", "Todos los campos son obligatorios.")
            return

        try:
            response = self.client.register(name, user_id, role, password)
        except Exception as e:
            QMessageBox.critical(self, "Error de conexión", f"No se pudo conectar al servidor:\n{e}")
            return

        if response == "User already registered":
            QMessageBox.warning(self, "Usuario existente", f"El ID '{user_id}' ya se encuentra registrado.")
        else:
            QMessageBox.information(self, "Registro exitoso", response)
            self.name_input.clear()
            self.id_input.clear()
            self.pass_input.clear()
            self.switch_to_login()


class ProfessorDashboard(QWidget):
    def __init__(self, client, on_logout):
        super().__init__()
        self.client = client
        self.on_logout = on_logout
        self.user = None
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        header = QHBoxLayout()
        self.welcome_label = QLabel("Panel de Profesor")
        self.welcome_label.setObjectName("Title")

        refresh_btn = QPushButton("Actualizar Datos")
        refresh_btn.setObjectName("SecondaryBtn")
        refresh_btn.clicked.connect(self.load_data)

        logout_btn = QPushButton("Cerrar Sesión")
        logout_btn.setObjectName("DangerBtn")
        logout_btn.clicked.connect(self.handle_logout)

        header.addWidget(self.welcome_label)
        header.addStretch()
        header.addWidget(refresh_btn)
        header.addWidget(logout_btn)
        layout.addLayout(header)

        # Subir práctica (.zip)
        upload_group = QGroupBox("Subir Nueva Práctica de Laboratorio (.zip)")
        upload_layout = QHBoxLayout(upload_group)

        self.selected_file_label = QLabel("Ningún archivo seleccionado")
        self.selected_file_path = None

        browse_btn = QPushButton("Seleccionar .zip")
        browse_btn.setObjectName("SecondaryBtn")
        browse_btn.clicked.connect(self.browse_zip)

        upload_btn = QPushButton("Subir Práctica")
        upload_btn.clicked.connect(self.handle_upload)

        upload_layout.addWidget(self.selected_file_label, 1)
        upload_layout.addWidget(browse_btn)
        upload_layout.addWidget(upload_btn)
        layout.addWidget(upload_group)

        # Listas de prácticas y estudiantes
        lists_layout = QHBoxLayout()

        labs_group = QGroupBox("Prácticas Cargadas")
        labs_vbox = QVBoxLayout(labs_group)
        self.labs_list = QListWidget()
        labs_vbox.addWidget(self.labs_list)

        students_group = QGroupBox("Estudiantes Registrados")
        students_vbox = QVBoxLayout(students_group)
        self.students_table = QTableWidget(0, 2)
        self.students_table.setHorizontalHeaderLabels(["ID", "Nombre"])
        self.students_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.students_table.setEditTriggers(QTableWidget.NoEditTriggers)
        students_vbox.addWidget(self.students_table)

        lists_layout.addWidget(labs_group)
        lists_layout.addWidget(students_group)
        layout.addLayout(lists_layout)

        # Asignar práctica a estudiante
        assign_group = QGroupBox("Asignar Práctica a Estudiante")
        assign_layout = QHBoxLayout(assign_group)

        self.assign_lab_combo = QComboBox()
        self.assign_student_combo = QComboBox()

        assign_btn = QPushButton("Asignar Práctica")
        assign_btn.clicked.connect(self.handle_assign)

        assign_layout.addWidget(QLabel("Práctica:"))
        assign_layout.addWidget(self.assign_lab_combo, 1)
        assign_layout.addWidget(QLabel("Estudiante:"))
        assign_layout.addWidget(self.assign_student_combo, 1)
        assign_layout.addWidget(assign_btn)
        layout.addWidget(assign_group)

    def set_user(self, user_info):
        self.user = user_info
        self.welcome_label.setText(f"Panel de Profesor (ID: {user_info['id']})")
        self.load_data()

    def load_data(self):
        if not self.user:
            return
        prof_id = self.user["id"]

        try:
            # Cargar prácticas
            self.labs_list.clear()
            self.assign_lab_combo.clear()
            labs_res = self.client.list_professors_labs(prof_id)
            if isinstance(labs_res, list):
                for lab in labs_res:
                    self.labs_list.addItem(lab)
                    self.assign_lab_combo.addItem(lab)
            elif isinstance(labs_res, str) and labs_res != "error":
                self.labs_list.addItem(labs_res)

            # Cargar estudiantes
            self.students_table.setRowCount(0)
            self.assign_student_combo.clear()
            students_res = self.client.list_students(prof_id)
            if isinstance(students_res, list):
                for row_idx, st in enumerate(students_res):
                    self.students_table.insertRow(row_idx)
                    self.students_table.setItem(row_idx, 0, QTableWidgetItem(st["id"]))
                    self.students_table.setItem(row_idx, 1, QTableWidgetItem(st["name"]))
                    self.assign_student_combo.addItem(f"{st['name']} ({st['id']})", st["id"])
        except Exception as e:
            QMessageBox.critical(self, "Error de red", f"No se pudieron cargar los datos:\n{e}")

    def browse_zip(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar práctica de laboratorio", "", "Archivos ZIP (*.zip)"
        )
        if file_path:
            self.selected_file_path = file_path
            self.selected_file_label.setText(os.path.basename(file_path))

    def handle_upload(self):
        if not self.selected_file_path:
            QMessageBox.warning(self, "Sin archivo", "Selecciona un archivo .zip primero.")
            return

        file_name = os.path.basename(self.selected_file_path)
        try:
            with open(self.selected_file_path, "rb") as f:
                file_data = f.read()
            res = self.client.upload_lab(self.user["id"], file_name, file_data)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Error al subir archivo:\n{e}")
            return

        if res == "File was succesfully received":
            QMessageBox.information(self, "Éxito", "Práctica subida correctamente al servidor.")
            self.selected_file_path = None
            self.selected_file_label.setText("Ningún archivo seleccionado")
            self.load_data()
        else:
            QMessageBox.critical(self, "Error", "El servidor rechazó la subida del archivo.")

    def handle_assign(self):
        lab_file = self.assign_lab_combo.currentText()
        student_id = self.assign_student_combo.currentData()

        if not lab_file or not student_id:
            QMessageBox.warning(self, "Datos faltantes", "Debe haber al menos una práctica y un estudiante.")
            return

        lab_name_no_ext = lab_file[:-4] if lab_file.lower().endswith(".zip") else lab_file
        try:
            res = self.client.assign_lab(self.user["id"], lab_name_no_ext, student_id)
        except Exception as e:
            QMessageBox.critical(self, "Error de red", f"No se pudo asignar la práctica:\n{e}")
            return

        if res.startswith("Lab "):
            QMessageBox.information(self, "Asignación exitosa", res)
        elif res.startswith("Student "):
            QMessageBox.warning(self, "Ya asignada", res)
        else:
            QMessageBox.critical(self, "Error", f"No se pudo asignar la práctica ({res}).")

    def handle_logout(self):
        if self.user:
            try:
                self.client.logout(self.user["id"])
            except Exception:
                pass
            self.user = None
        self.on_logout()


class StudentDashboard(QWidget):
    def __init__(self, client, on_logout):
        super().__init__()
        self.client = client
        self.on_logout = on_logout
        self.user = None
        self.has_labs = False
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        header = QHBoxLayout()
        self.welcome_label = QLabel("Panel de Estudiante")
        self.welcome_label.setObjectName("Title")

        refresh_btn = QPushButton("Actualizar Lista")
        refresh_btn.setObjectName("SecondaryBtn")
        refresh_btn.clicked.connect(self.load_labs)

        logout_btn = QPushButton("Cerrar Sesión")
        logout_btn.setObjectName("DangerBtn")
        logout_btn.clicked.connect(self.handle_logout)

        header.addWidget(self.welcome_label)
        header.addStretch()
        header.addWidget(refresh_btn)
        header.addWidget(logout_btn)
        layout.addLayout(header)

        labs_group = QGroupBox("Mis Prácticas de Laboratorio Asignadas")
        group_layout = QVBoxLayout(labs_group)

        self.labs_list = QListWidget()
        group_layout.addWidget(self.labs_list)

        buttons_layout = QHBoxLayout()

        view_btn = QPushButton("Ver Esquema y Simular (PySpice)")
        view_btn.clicked.connect(self.handle_view_circuit)

        download_btn = QPushButton("Descargar Práctica (.zip)")
        download_btn.setObjectName("SecondaryBtn")
        download_btn.clicked.connect(self.handle_download)

        buttons_layout.addWidget(view_btn)
        buttons_layout.addWidget(download_btn)
        group_layout.addLayout(buttons_layout)

        layout.addWidget(labs_group)

    def set_user(self, user_info):
        self.user = user_info
        self.welcome_label.setText(f"Panel de Estudiante (ID: {user_info['id']})")
        self.load_labs()

    def load_labs(self):
        if not self.user:
            return
        self.labs_list.clear()
        self.has_labs = False

        try:
            res = self.client.list_student_labs(self.user["id"])
            if isinstance(res, list):
                self.has_labs = True
                for lab in res:
                    self.labs_list.addItem(lab)
            elif isinstance(res, str) and res != "error":
                self.labs_list.addItem(res)
        except Exception as e:
            QMessageBox.critical(self, "Error de red", f"No se pudieron obtener las prácticas:\n{e}")

    def handle_view_circuit(self):
        if not self.has_labs:
            QMessageBox.information(self, "Sin prácticas", "No tienes prácticas asignadas.")
            return

        current_item = self.labs_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "Selección requerida", "Selecciona una práctica de la lista.")
            return

        file_name = current_item.text()
        try:
            data = self.client.download_lab(self.user["id"], file_name)
        except Exception as e:
            QMessageBox.critical(self, "Error de red", f"Error al obtener la práctica:\n{e}")
            return

        if isinstance(data, bytes):
            dialog = CircuitViewerDialog(file_name, data, parent=self)
            dialog.exec_()
        else:
            QMessageBox.critical(self, "Error", "No se pudo obtener el archivo desde el servidor.")

    def handle_download(self):
        if not self.has_labs:
            QMessageBox.information(self, "Sin prácticas", "No tienes prácticas asignadas para descargar.")
            return

        current_item = self.labs_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "Selección requerida", "Selecciona una práctica de la lista.")
            return

        file_name = current_item.text()
        try:
            data = self.client.download_lab(self.user["id"], file_name)
        except Exception as e:
            QMessageBox.critical(self, "Error de red", f"Error durante la descarga:\n{e}")
            return

        if isinstance(data, bytes):
            save_path, _ = QFileDialog.getSaveFileName(
                self, "Guardar práctica", file_name, "Archivos ZIP (*.zip)"
            )
            if save_path:
                try:
                    with open(save_path, "wb") as f:
                        f.write(data)
                    QMessageBox.information(self, "Descarga completa", f"Archivo guardado en:\n{save_path}")
                except Exception as e:
                    QMessageBox.critical(self, "Error al guardar", str(e))
        else:
            QMessageBox.critical(self, "Error", "No se pudo descargar el archivo desde el servidor.")

    def handle_logout(self):
        if self.user:
            try:
                self.client.logout(self.user["id"])
            except Exception:
                pass
            self.user = None
        self.on_logout()

class VirtualLabApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VirtualLab - Cliente HTTP")
        self.resize(780, 540)
        self.current_user = None
        self.client = VirtualLabClient(host="127.0.0.1", port=8000)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.login_view = LoginView(
            client=self.client,
            switch_to_register=lambda: self.stack.setCurrentWidget(self.register_view),
            on_login_success=self.handle_login_success
        )
        self.register_view = RegisterView(
            client=self.client,
            switch_to_login=lambda: self.stack.setCurrentWidget(self.login_view)
        )
        self.professor_view = ProfessorDashboard(client=self.client, on_logout=self.handle_logout)
        self.student_view = StudentDashboard(client=self.client, on_logout=self.handle_logout)

        self.stack.addWidget(self.login_view)
        self.stack.addWidget(self.register_view)
        self.stack.addWidget(self.professor_view)
        self.stack.addWidget(self.student_view)

    def handle_login_success(self, user_info):
        self.current_user = user_info
        if user_info.get("role") == "professor":
            self.professor_view.set_user(user_info)
            self.stack.setCurrentWidget(self.professor_view)
        else:
            self.student_view.set_user(user_info)
            self.stack.setCurrentWidget(self.student_view)

    def handle_logout(self):
        self.current_user = None
        self.stack.setCurrentWidget(self.login_view)

    def closeEvent(self, event):
        if self.current_user:
            try:
                self.client.logout(self.current_user["id"])
            except Exception:
                pass
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = VirtualLabApp()
    window.show()
    sys.exit(app.exec_())