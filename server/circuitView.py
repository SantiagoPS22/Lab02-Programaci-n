import io
import os
import re
import tempfile
import zipfile
from collections import deque, defaultdict

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGraphicsView, QGraphicsScene, QGraphicsPathItem, QGraphicsTextItem,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox, QFrame, QPlainTextEdit
)
from PyQt5.QtGui import QPainter, QPen, QBrush, QColor, QPainterPath, QFont, QPainterPathStroker
from PyQt5.QtCore import Qt, QPointF, QRectF

from PySpice.Spice.Parser import SpiceParser

NODE_PALETTE = [
    "#e84118", "#0097e6", "#44bd32", "#8c7ae6", "#e1b12c",
    "#00a8a8", "#e056fd", "#f0932b", "#273c75", "#c23616",
]
GND_COLOR = "#636e72"


# ---------------------------------------------------------------------------
# 1. EXTRACCIÓN Y SIMULACIÓN CON PYSPICE
# ---------------------------------------------------------------------------

def extract_cir_from_zip(zip_bytes):
    """Extrae el primer archivo .cir encontrado dentro del .zip en memoria."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        cir_files = [f for f in zf.namelist() if f.lower().endswith(".cir") and not f.startswith("__MACOSX")]
        if not cir_files:
            raise FileNotFoundError("El archivo .zip no contiene ningún archivo .cir.")
        cir_name = cir_files[0]
        cir_content = zf.read(cir_name).decode("utf-8", errors="replace")
        return cir_name, cir_content


def sanitize_cir_for_parser(cir_text):
    """Filtra comandos interactivos que suelen bloquear a SpiceParser."""
    ignored_prefixes = (".op", ".tran", ".ac", ".dc", ".print", ".plot", ".control", ".endc", ".end")
    clean_lines = []
    for idx, line in enumerate(cir_text.splitlines()):
        stripped = line.strip()
        if idx == 0 and not stripped.startswith("*"):
            clean_lines.append(f"* {stripped}")
            continue
        if stripped.lower().startswith(ignored_prefixes):
            continue
        clean_lines.append(line)
    return "\n".join(clean_lines) + "\n.end\n"


def simulate_cir_with_pyspice(cir_text):
    """Ejecuta simulación DC Operating Point usando PySpice y retorna {nodo_lower: voltaje}."""
    sanitized = sanitize_cir_for_parser(cir_text)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".cir", delete=False, encoding="utf-8") as tmp:
            tmp.write(sanitized)
            tmp_path = tmp.name

        parser = SpiceParser(path=tmp_path)
        circuit = parser.build_circuit()
        simulator = circuit.simulator(temperature=25, nominal_temperature=25)
        analysis = simulator.operating_point()

        voltages = {"0": 0.0, "gnd": 0.0}
        for node_name, waveform in analysis.nodes.items():
            voltages[str(node_name).lower()] = float(waveform[0])
        return voltages
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


def parse_netlist_components(cir_text):
    """Extrae los componentes y nodos del netlist .cir para dibujar el esquemático."""
    components = []
    for idx, raw_line in enumerate(cir_text.splitlines()):
        line = raw_line.strip()
        if idx == 0 or not line or line.startswith(("*", ".", ";", "+")):
            continue
        line = re.split(r"[;$]", line)[0].strip()
        tokens = line.split()
        if len(tokens) < 3:
            continue

        name = tokens[0]
        comp_type = name[0].upper()

        if comp_type in ("R", "C", "L", "V", "I", "D") and len(tokens) >= 3:
            n1, n2 = tokens[1], tokens[2]
            value = " ".join(tokens[3:]) if len(tokens) > 3 else ""
            components.append({
                "name": name,
                "type": comp_type,
                "nodes": [n1, n2],
                "value": value
            })
        elif comp_type in ("Q", "M", "J") and len(tokens) >= 4:
            n1, n2, n3 = tokens[1], tokens[2], tokens[3]
            value = tokens[4] if len(tokens) > 4 else ""
            components.append({
                "name": name,
                "type": comp_type,
                "nodes": [n1, n2, n3],
                "value": value
            })
    return components


# ---------------------------------------------------------------------------
# 2. ELEMENTOS GRÁFICOS INTERACTIVOS EN PYQT5 (NODOS CON SPAN FLOTANTE)
# ---------------------------------------------------------------------------

class FloatingNodeSpan(QFrame):
    """Etiqueta flotante estilo 'span' que sigue al cursor al señalar un nodo."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setStyleSheet("""
            QFrame {
                background-color: #1e272e;
                border: 2px solid #00cec9;
                border-radius: 8px;
                padding: 4px 8px;
            }
            QLabel {
                color: #ffffff;
                font-size: 13px;
                font-weight: bold;
                border: none;
                background: transparent;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        self.label = QLabel("")
        layout.addWidget(self.label)
        self.hide()

    def show_info(self, node_name, voltage, pos):
        v_text = f"{voltage:.4f} V" if voltage is not None else "N/D"
        self.label.setText(f"Nodo: {node_name}   |   Voltaje: {v_text}")
        self.adjustSize()
        self.move(pos.x() + 14, pos.y() + 14)
        self.show()
        self.raise_()


class InteractiveNodeItem(QGraphicsPathItem):
    """Representa todos los cables y puntos de unión de un mismo nodo eléctrico."""
    def __init__(self, node_name, voltage, color, on_hover_enter, on_hover_move, on_hover_leave):
        super().__init__()
        self.node_name = node_name
        self.voltage = voltage
        self.base_color = QColor(color)
        self.on_hover_enter = on_hover_enter
        self.on_hover_move = on_hover_move
        self.on_hover_leave = on_hover_leave
        self.is_selected = False

        self.normal_pen = QPen(self.base_color, 3.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        self.hover_pen = QPen(self.base_color.lighter(130), 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        self.selected_pen = QPen(self.base_color.darker(115), 8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

        self.setPen(self.normal_pen)
        self.setBrush(QBrush(self.base_color))   # rellena los puntos de unión
        self.setAcceptHoverEvents(True)
        self.setZValue(5)                        # por encima de los símbolos

    def set_highlighted(self, highlighted):
        self.is_selected = highlighted
        self.setPen(self.selected_pen if highlighted else self.normal_pen)

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(14.0)
        return stroker.createStroke(self.path())

    def hoverEnterEvent(self, event):
        self.setPen(self.hover_pen)
        self.on_hover_enter(self.node_name, self.voltage, event.scenePos())
        super().hoverEnterEvent(event)

    def hoverMoveEvent(self, event):
        self.on_hover_move(self.node_name, self.voltage, event.scenePos())
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event):
        self.setPen(self.selected_pen if self.is_selected else self.normal_pen)
        self.on_hover_leave()
        super().hoverLeaveEvent(event)


class SchematicView(QGraphicsView):
    """Lienzo interactivo con zoom y pan para visualizar el circuito."""
    def __init__(self, scene):
        super().__init__(scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setMouseTracking(True)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor("#f5f6fa")))
        self.span = FloatingNodeSpan(self.viewport())

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)

    def show_node_span(self, node_name, voltage, scene_pos):
        view_pos = self.mapFromScene(scene_pos)
        self.span.show_info(node_name, voltage, view_pos)

    def hide_node_span(self):
        self.span.hide()


# ---------------------------------------------------------------------------
# 3. RENDERIZADO DE SÍMBOLOS ELÉCTRICOS Y AUTO-LAYOUT
# ---------------------------------------------------------------------------

def is_ground(node):
    return node.lower() in ("0", "gnd")


def draw_component_symbol(scene, comp, p1, p2):
    """Dibuja el símbolo eléctrico entre p1 y p2 (horizontal o vertical)."""
    pen = QPen(QColor("#636e72"), 2.0)
    dx = p2.x() - p1.x()
    dy = p2.y() - p1.y()
    horizontal = abs(dx) >= abs(dy)
    cx = (p1.x() + p2.x()) / 2
    cy = (p1.y() + p2.y()) / 2
    ctype = comp["type"]

    path = QPainterPath()

    if horizontal:
        x_start, x_end = min(p1.x(), p2.x()), max(p1.x(), p2.x())
        body_half = 26
        path.moveTo(x_start, cy)
        path.lineTo(cx - body_half, cy)
        path.moveTo(cx + body_half, cy)
        path.lineTo(x_end, cy)

        if ctype == "R":
            step = (body_half * 2) / 6
            x = cx - body_half
            path.moveTo(x, cy)
            for i in range(6):
                offset = -10 if i % 2 == 0 else 10
                path.lineTo(x + step * (i + 0.5), cy + offset)
            path.lineTo(cx + body_half, cy)
        elif ctype == "C":
            path.moveTo(cx - 5, cy - 16)
            path.lineTo(cx - 5, cy + 16)
            path.moveTo(cx + 5, cy - 16)
            path.lineTo(cx + 5, cy + 16)
        elif ctype == "L":
            for i in range(4):
                arc_rect = QRectF(cx - 24 + i * 12, cy - 8, 12, 16)
                path.arcMoveTo(arc_rect, 180)
                path.arcTo(arc_rect, 180, -180)
        elif ctype in ("V", "I"):
            path.addEllipse(QPointF(cx, cy), 20, 20)
        else:
            path.addRect(QRectF(cx - body_half, cy - 12, body_half * 2, 24))

        label_pos = QPointF(cx - 28, cy - 34)
    else:
        y_start, y_end = min(p1.y(), p2.y()), max(p1.y(), p2.y())
        body_half = 26
        path.moveTo(cx, y_start)
        path.lineTo(cx, cy - body_half)
        path.moveTo(cx, cy + body_half)
        path.lineTo(cx, y_end)

        if ctype == "R":
            step = (body_half * 2) / 6
            y = cy - body_half
            path.moveTo(cx, y)
            for i in range(6):
                offset = -10 if i % 2 == 0 else 10
                path.lineTo(cx + offset, y + step * (i + 0.5))
            path.lineTo(cx, cy + body_half)
        elif ctype == "C":
            path.moveTo(cx - 16, cy - 5)
            path.lineTo(cx + 16, cy - 5)
            path.moveTo(cx - 16, cy + 5)
            path.lineTo(cx + 16, cy + 5)
        elif ctype == "L":
            for i in range(4):
                arc_rect = QRectF(cx - 8, cy - 24 + i * 12, 16, 12)
                path.arcMoveTo(arc_rect, 90)
                path.arcTo(arc_rect, 90, -180)
        elif ctype in ("V", "I"):
            path.addEllipse(QPointF(cx, cy), 20, 20)
            if ctype == "V":
                plus = QGraphicsTextItem("+")
                plus.setDefaultTextColor(QColor("#d63031"))
                plus.setPos(cx - 7, cy - 22)
                plus.setZValue(4)
                scene.addItem(plus)
                minus = QGraphicsTextItem("−")
                minus.setDefaultTextColor(QColor("#0984e3"))
                minus.setPos(cx - 7, cy - 2)
                minus.setZValue(4)
                scene.addItem(minus)
        else:
            path.addRect(QRectF(cx - 12, cy - body_half, 24, body_half * 2))

        label_pos = QPointF(cx + 22, cy - 18)

    item = scene.addPath(path, pen)
    item.setZValue(1)

    text = QGraphicsTextItem(f"{comp['name']}\n{comp['value']}".strip())
    text.setFont(QFont("Segoe UI", 9, QFont.Bold))
    text.setDefaultTextColor(QColor("#2d3436"))
    text.setPos(label_pos)
    text.setZValue(4)
    scene.addItem(text)


def draw_ground_symbol(scene, x, y):
    """Dibuja el símbolo estándar de tierra (GND)."""
    pen = QPen(QColor("#2d3436"), 2.2)
    path = QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x, y + 12)
    path.moveTo(x - 16, y + 12)
    path.lineTo(x + 16, y + 12)
    path.moveTo(x - 10, y + 18)
    path.lineTo(x + 10, y + 18)
    path.moveTo(x - 4, y + 24)
    path.lineTo(x + 4, y + 24)
    item = scene.addPath(path, pen)
    item.setZValue(1)


def build_schematic_scene(components, voltages, view_ref):
    """Construye el esquemático completo y retorna (scene, node_items_dict)."""
    scene = QGraphicsScene()
    node_items = {}

    adj = defaultdict(list)
    all_nodes = []
    sources = []
    for c in components:
        n1, n2 = c["nodes"][0], c["nodes"][1]
        for n in (n1, n2):
            if not is_ground(n) and n not in all_nodes:
                all_nodes.append(n)
        if not is_ground(n1) and not is_ground(n2):
            adj[n1].append(n2)
            adj[n2].append(n1)
        if c["type"] in ("V", "I"):
            sources.append(c)

        ordered_nodes = []
    visited = set()

    def bfs_from(seeds):
        queue = deque()
        for n in seeds:
            if n not in visited:
                visited.add(n)
                queue.append(n)
        while queue:
            curr = queue.popleft()
            ordered_nodes.append(curr)
            for nxt in adj[curr]:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)

    # 1) Entrada del circuito: solo fuentes de VOLTAJE (V), no de corriente
    v_seeds = [
        n for s in sources if s["type"] == "V"
        for n in s["nodes"][:2] if not is_ground(n)
    ]
    bfs_from(v_seeds)

    # 2) Cualquier nodo no alcanzado (fuentes I aisladas, subcircuitos desconectados)
    for n in all_nodes:
        bfs_from([n])

    col_spacing = 260
    bus_y = 220
    gnd_y = 390
    node_x = {n: 120 + idx * col_spacing for idx, n in enumerate(ordered_nodes)}
    node_bus_span = {n: [node_x[n] - 25, node_x[n] + 25] for n in ordered_nodes}

    node_paths = defaultdict(QPainterPath)
    node_dots = defaultdict(list)

    def add_wire(node_name, p_a, p_b):
        key = node_name.lower()
        node_paths[key].moveTo(p_a)
        node_paths[key].lineTo(p_b)

    def add_dot(node_name, pt):
        key = node_name.lower()
        node_dots[key].append(pt)

    grounded_count = defaultdict(int)
    floating_count = defaultdict(int)

    for comp in components:
        n1, n2 = comp["nodes"][0], comp["nodes"][1]

        if is_ground(n1) or is_ground(n2):
            active_node = n2 if is_ground(n1) else n1
            gnd_node = n1 if is_ground(n1) else n2
            if is_ground(active_node):
                continue  # componente con ambos terminales a tierra
            idx = grounded_count[active_node]
            grounded_count[active_node] += 1

            x = node_x[active_node] + idx * 75
            node_bus_span[active_node][1] = max(node_bus_span[active_node][1], x + 20)

            p_top = QPointF(x, bus_y)
            p_bot = QPointF(x, gnd_y)
            draw_component_symbol(scene, comp, p_top, p_bot)
            draw_ground_symbol(scene, x, gnd_y)

            add_dot(active_node, p_top)
            add_dot(gnd_node, p_bot)
        else:
            pair_key = tuple(sorted([n1, n2]))
            track = floating_count[pair_key]
            floating_count[pair_key] += 1

            y_track = bus_y - track * 70
            x1, x2 = node_x[n1], node_x[n2]

            p1 = QPointF(x1, y_track)
            p2 = QPointF(x2, y_track)
            draw_component_symbol(scene, comp, p1, p2)

            if y_track != bus_y:
                add_wire(n1, QPointF(x1, bus_y), p1)
                add_wire(n2, QPointF(x2, bus_y), p2)
            add_dot(n1, p1)
            add_dot(n2, p2)

    canonical_names = {n.lower(): n for n in ordered_nodes}
    canonical_names["0"] = "0 (GND)"
    canonical_names["gnd"] = "GND"

    color_map = {n.lower(): NODE_PALETTE[i % len(NODE_PALETTE)] for i, n in enumerate(ordered_nodes)}
    color_map["0"] = GND_COLOR
    color_map["gnd"] = GND_COLOR

    for n in ordered_nodes:
        x_min, x_max = node_bus_span[n]
        add_wire(n, QPointF(x_min, bus_y), QPointF(x_max, bus_y))

        v = voltages.get(n.lower())
        v_txt = f"{v:.3f} V" if v is not None else "N/D"
        badge = QGraphicsTextItem()
        badge.setHtml(
            f"<span style='background-color:{color_map[n.lower()]}; color:white; "
            f"font-weight:bold;'>&nbsp;{n} &middot; {v_txt}&nbsp;</span>"
        )
        badge.setFont(QFont("Segoe UI", 9, QFont.Bold))
        badge.setPos(node_x[n] - 30, bus_y + 10)
        badge.setZValue(6)
        scene.addItem(badge)

    # Incluye también nodos que solo tienen puntos (p. ej. tierra)
    all_keys = list(node_paths.keys())
    for k in node_dots.keys():
        if k not in node_paths:
            all_keys.append(k)

    for node_key in all_keys:
        path = node_paths[node_key]
        for dot in node_dots[node_key]:
            path.addEllipse(dot, 6, 6)

        display_name = canonical_names.get(node_key, node_key)
        voltage = voltages.get(node_key)

        node_item = InteractiveNodeItem(
            node_name=display_name,
            voltage=voltage,
            color=color_map.get(node_key, "#2d3436"),
            on_hover_enter=view_ref.show_node_span,
            on_hover_move=view_ref.show_node_span,
            on_hover_leave=view_ref.hide_node_span
        )
        node_item.setPath(path)
        scene.addItem(node_item)
        node_items[node_key] = node_item

    return scene, node_items


# ---------------------------------------------------------------------------
# 4. DIÁLOGO PRINCIPAL DEL VISOR DE CIRCUITO
# ---------------------------------------------------------------------------

class CircuitViewerDialog(QDialog):
    def __init__(self, lab_zip_name, zip_bytes, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Simulador y Esquemático - {lab_zip_name}")
        self.resize(1060, 650)
        self.node_items = {}
        self.init_ui(zip_bytes)

    def init_ui(self, zip_bytes):
        main_layout = QVBoxLayout(self)

        try:
            cir_name, cir_text = extract_cir_from_zip(zip_bytes)
            components = parse_netlist_components(cir_text)
            voltages = simulate_cir_with_pyspice(cir_text)
        except Exception as e:
            QMessageBox.critical(self, "Error al procesar el circuito", str(e))
            self.reject()
            return

        header = QLabel(
            f"Archivo: <b>{cir_name}</b>  |  "
            "Pasa el cursor sobre cualquier nodo o selecciónalo en la tabla para resaltarlo (usa la rueda del ratón para hacer zoom)."
        )
        header.setStyleSheet("font-size: 13px; color: #2f3640; padding: 4px;")
        main_layout.addWidget(header)

        content_layout = QHBoxLayout()

        # Panel izquierdo: Esquemático interactivo
        dummy_scene = QGraphicsScene()
        self.view = SchematicView(dummy_scene)
        real_scene, self.node_items = build_schematic_scene(components, voltages, self.view)
        self.view.setScene(real_scene)
        content_layout.addWidget(self.view, 3)

        # Panel derecho: Tabla de voltajes + código del .cir
        side_panel = QVBoxLayout()

        table_label = QLabel("Voltajes por Nodo (PySpice):")
        table_label.setStyleSheet("font-weight: bold; font-size: 13px;")
        side_panel.addWidget(table_label)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Nodo", "Voltaje (V)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.itemSelectionChanged.connect(self.on_table_selection_changed)

        for node, volt in sorted(voltages.items()):
            if node == "gnd":
                continue
            row_idx = self.table.rowCount()
            self.table.insertRow(row_idx)

            name_item = QTableWidgetItem(node)
            node_item = self.node_items.get(node)
            if node_item:
                name_item.setBackground(QBrush(node_item.base_color))
                name_item.setForeground(QBrush(QColor("white")))
            self.table.setItem(row_idx, 0, name_item)
            self.table.setItem(row_idx, 1, QTableWidgetItem(f"{volt:.4f} V"))

        side_panel.addWidget(self.table, 2)

        cir_label = QLabel("Instrucciones del archivo (.cir):")
        cir_label.setStyleSheet("font-weight: bold; font-size: 13px; margin-top: 6px;")
        side_panel.addWidget(cir_label)

        cir_viewer = QPlainTextEdit()
        cir_viewer.setReadOnly(True)
        cir_viewer.setPlainText(cir_text)
        cir_viewer.setFont(QFont("Consolas", 10))
        side_panel.addWidget(cir_viewer, 2)

        content_layout.addLayout(side_panel, 1)
        main_layout.addLayout(content_layout)

        close_btn = QPushButton("Cerrar Visor")
        close_btn.clicked.connect(self.accept)
        main_layout.addWidget(close_btn, alignment=Qt.AlignRight)

    def on_table_selection_changed(self):
        selected_items = self.table.selectedItems()
        selected_node = selected_items[0].text().lower() if selected_items else None
        for node_key, item in self.node_items.items():
            item.set_highlighted(node_key == selected_node)