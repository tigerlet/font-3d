"""
TrueType Font to 3D Model Generator with GUI
A PyQt5-based application to convert TTF/OTF fonts to 3D models
Enhanced v4.0 with Texture Mapping
"""

import sys
import os
import json
import numpy as np
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QLineEdit, QPushButton, QSlider, QFileDialog,
    QMessageBox, QSplitter, QCheckBox, QDoubleSpinBox,
    QTabWidget, QGridLayout, QComboBox
)
from PyQt5.QtCore import Qt, QPointF
from PyQt5.QtGui import QPainter, QPen, QColor, QPolygonF, QBrush, QFont, QPixmap

from fontTools.ttLib import TTFont
from fontTools.pens.basePen import BasePen
from shapely.geometry import Polygon
import trimesh


class ContourPen(BasePen):
    """Font contour collection pen with enhanced functionality"""

    def __init__(self, glyphSet):
        super().__init__(glyphSet)
        self.contours = []
        self.current_contour = []

    def _moveTo(self, pt):
        self.current_contour = [pt]

    def _lineTo(self, pt):
        self.current_contour.append(pt)

    def cubic_bezier(self, t, P0, P1, P2, P3):
        """Calculate point on cubic Bezier curve"""
        x = (1 - t) ** 3 * P0[0] + 3 * (1 - t) ** 2 * t * P1[0] + \
            3 * (1 - t) * t ** 2 * P2[0] + t ** 3 * P3[0]
        y = (1 - t) ** 3 * P0[1] + 3 * (1 - t) ** 2 * t * P1[1] + \
            3 * (1 - t) * t ** 2 * P2[1] + t ** 3 * P3[1]
        return (x, y)

    def _curveToOne(self, pt1, pt2, pt3):
        p0 = self.current_contour[-1]
        t_values = np.linspace(0, 1, 40)
        curve_points = [self.cubic_bezier(t, p0, pt1, pt2, pt3) for t in t_values]
        self.current_contour.extend(curve_points)

    def _closePath(self):
        if len(self.current_contour) > 0:
            self.contours.append(self.current_contour)
            self.current_contour = []


class FontManager:
    """Font management class for better handling font files"""

    def __init__(self):
        self.font = None
        self.font_path = None
        self.cmap = None
        self.glyph_set = None
        self.font_info = {}

    def load_font(self, font_path):
        if not os.path.exists(font_path):
            raise FileNotFoundError(f"Font file not found: {font_path}")

        try:
            self.font = TTFont(font_path)
            self.font_path = font_path
            self.cmap = self.font.getBestCmap()
            self.glyph_set = self.font.getGlyphSet()

            self.font_info = {
                'file': os.path.basename(font_path),
                'units_per_em': self.font['head'].unitsPerEm if 'head' in self.font else 1000,
                'num_glyphs': len(self.glyph_set),
                'has_cmap': self.cmap is not None
            }

            return True
        except Exception as e:
            self.font = None
            self.font_path = None
            self.cmap = None
            self.glyph_set = None
            raise Exception(f"Failed to load font: {str(e)}")

    def is_loaded(self):
        return self.font is not None

    def get_glyph_contours(self, glyph_name):
        if not self.is_loaded():
            return []

        try:
            glyph = self.glyph_set[glyph_name]
            pen = ContourPen(self.glyph_set)
            glyph.draw(pen)
            return pen.contours
        except Exception:
            return []


def build_contour_hierarchy(contours):
    """Build hierarchy for fonts - correctly handles complex characters like '国'"""
    # First, process all contours
    all_contours = []
    for contour in contours:
        coords = [(x, y) for x, y in contour]
        if len(coords) < 3:
            continue
            
        # Calculate area and winding
        area = 0.0
        n = len(coords)
        for i in range(n):
            x1, y1 = coords[i]
            x2, y2 = coords[(i + 1) % n]
            area += (x1 * y2 - x2 * y1)
        area *= 0.5
        
        try:
            poly = Polygon(coords)
            if not poly.is_valid:
                poly = poly.buffer(0)
                if not poly.is_valid:
                    continue
            all_contours.append({
                'polygon': poly,
                'coords': coords,
                'area': abs(area),
                'is_ccw': area > 0
            })
        except Exception:
            continue
    
    if not all_contours:
        return []
    
    # Sort by area descending
    all_contours.sort(key=lambda x: x['area'], reverse=True)
    
    # Build contour tree - handle nested structures properly
    # Each contour can be:
    # 1. A top-level outer contour
    # 2. A hole inside another contour
    # 3. An outer contour inside a hole (like '玉' inside '国')
    
    # First, determine containment relationships
    parent = [None] * len(all_contours)
    children = [[] for _ in range(len(all_contours))]
    
    for i in range(len(all_contours)):
        # Find the smallest contour that contains this one
        for j in range(i):
            try:
                if all_contours[j]['polygon'].contains(all_contours[i]['polygon']):
                    # Check if this is a better (smaller) parent
                    if parent[i] is None or all_contours[j]['area'] < all_contours[parent[i]]['area']:
                        parent[i] = j
            except Exception:
                continue
    
    # Build children lists
    for i in range(len(all_contours)):
        if parent[i] is not None:
            children[parent[i]].append(i)
    
    # Now build the hierarchy
    # Depth 0: top-level outer contours
    # Depth 1: holes
    # Depth 2: inner outer contours (like '玉' inside '国')
    # Depth 3: holes inside inner contours
    
    hierarchy = []
    
    # We'll process contours by their depth in the containment tree
    # Outer contours are at even depths (0, 2, 4...), holes at odd depths
    
    for i in range(len(all_contours)):
        # Calculate depth of this contour
        depth = 0
        p = parent[i]
        while p is not None:
            depth += 1
            p = parent[p]
        
        # If it's an outer contour (even depth)
        if depth % 2 == 0:
            # Collect all direct children (holes)
            hole_indices = children[i]
            holes = []
            for hi in hole_indices:
                holes.append(all_contours[hi])
            
            # Add this contour to hierarchy
            hierarchy.append({
                'polygon': all_contours[i]['polygon'],
                'is_outer': True,
                'children': holes
            })
    
    return hierarchy


def extrude_contours(hierarchy, height=10.0):
    """Extrude 2D contours to 3D mesh - works with nested structures"""
    meshes = []
    for item in hierarchy:
        try:
            # Get exterior
            exterior = list(item['polygon'].exterior.coords)
            
            # Get holes
            holes = []
            for child in item['children']:
                try:
                    holes.append(list(child['polygon'].exterior.coords))
                except Exception:
                    continue
            
            # Create the polygon with holes
            try:
                shape = Polygon(exterior, holes=holes)
            except Exception:
                # Fallback: create without holes
                shape = Polygon(exterior)
                # Add holes using difference
                for hole_coords in holes:
                    try:
                        hole_poly = Polygon(hole_coords)
                        if shape.is_valid and hole_poly.is_valid and shape.contains(hole_poly):
                            shape = shape.difference(hole_poly)
                    except Exception:
                        pass
            
            # Ensure shape is valid
            if not shape.is_valid:
                shape = shape.buffer(0)
                if not shape.is_valid:
                    # Last resort: just the exterior
                    shape = Polygon(exterior).buffer(0)
                    if not shape.is_valid:
                        continue
            
            # Extrude
            mesh = trimesh.creation.extrude_polygon(shape, height=height)
            meshes.append(mesh)
        except Exception:
            continue
    
    if not meshes:
        return None
    
    # Combine
    if len(meshes) == 1:
        result = meshes[0]
    else:
        result = trimesh.util.concatenate(meshes)
    
    # Clean up
    result.merge_vertices(merge_norm=True)
    result.remove_unreferenced_vertices()
    
    return result


def generate_uv_coordinates(mesh, mapping_type='planar', scale=1.0):
    """
    Generate UV texture coordinates for the mesh

    Args:
        mesh: trimesh object
        mapping_type: 'planar', 'cylindrical', 'spherical', or 'box'
        scale: UV scaling factor

    Returns:
        uv coordinates array
    """
    vertices = mesh.vertices
    min_bounds = mesh.bounds[0]
    max_bounds = mesh.bounds[1]
    range_bounds = max_bounds - min_bounds
    range_bounds[range_bounds == 0] = 1.0

    uv = np.zeros((len(vertices), 2))

    if mapping_type == 'planar':
        for i, v in enumerate(vertices):
            uv[i, 0] = (v[0] - min_bounds[0]) / range_bounds[0] * scale
            uv[i, 1] = (v[1] - min_bounds[1]) / range_bounds[1] * scale

    elif mapping_type == 'cylindrical':
        center_x = (min_bounds[0] + max_bounds[0]) / 2
        center_z = (min_bounds[2] + max_bounds[2]) / 2
        for i, v in enumerate(vertices):
            dx = v[0] - center_x
            dz = v[2] - center_z
            theta = np.arctan2(dz, dx)
            uv[i, 0] = (theta + np.pi) / (2 * np.pi) * scale
            uv[i, 1] = (v[1] - min_bounds[1]) / range_bounds[1] * scale

    elif mapping_type == 'spherical':
        center = (min_bounds + max_bounds) / 2
        for i, v in enumerate(vertices):
            dv = v - center
            r = np.linalg.norm(dv)
            if r > 0:
                theta = np.arctan2(dv[2], dv[0])
                phi = np.arccos(dv[1] / r)
                uv[i, 0] = (theta + np.pi) / (2 * np.pi) * scale
                uv[i, 1] = phi / np.pi * scale

    elif mapping_type == 'box':
        for i, v in enumerate(vertices):
            normalized = (v - min_bounds) / range_bounds
            dx = abs(normalized[0] - 0.5)
            dy = abs(normalized[1] - 0.5)
            dz = abs(normalized[2] - 0.5)

            if dx >= dy and dx >= dz:
                uv[i, 0] = normalized[1] * scale
                uv[i, 1] = normalized[2] * scale
            elif dy >= dz:
                uv[i, 0] = normalized[0] * scale
                uv[i, 1] = normalized[2] * scale
            else:
                uv[i, 0] = normalized[0] * scale
                uv[i, 1] = normalized[1] * scale

    return uv


def export_obj_with_texture(mesh, filepath, texture_filepath, uv):
    """Export mesh as OBJ with MTL texture file"""
    base_dir = os.path.dirname(filepath)
    base_name = os.path.splitext(os.path.basename(filepath))[0]
    mtl_path = os.path.join(base_dir, f"{base_name}.mtl")
    texture_basename = os.path.basename(texture_filepath)

    with open(mtl_path, 'w') as mtl:
        mtl.write(f"newmtl {base_name}_mat\n")
        mtl.write("Ka 1.0 1.0 1.0\n")
        mtl.write("Kd 1.0 1.0 1.0\n")
        mtl.write("Ks 0.0 0.0 0.0\n")
        mtl.write(f"map_Kd {texture_basename}\n")

    with open(filepath, 'w') as obj:
        obj.write(f"mtllib {os.path.basename(mtl_path)}\n")
        obj.write(f"usemtl {base_name}_mat\n")

        for v in mesh.vertices:
            obj.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")

        for u, v in uv:
            obj.write(f"vt {u:.6f} {1.0 - v:.6f}\n")

        for a, b, c in mesh.faces:
            obj.write(f"f {a + 1}/{a + 1} {b + 1}/{b + 1} {c + 1}/{c + 1}\n")


class ContourView(QWidget):
    """2D contour visualization widget"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.contours = []
        self.setMinimumSize(300, 300)
        self.setStyleSheet("background-color: white;")

    def set_contours(self, contours):
        self.contours = contours
        self.update()

    def clear(self):
        self.contours = []
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        if not self.contours:
            painter.setPen(QPen(QColor(128, 128, 128), 1, Qt.DashLine))
            painter.drawText(self.rect(), Qt.AlignCenter, "No contours to display")
            return

        all_points = []
        for c in self.contours:
            all_points.extend(c)
        all_points = np.array(all_points)

        min_x, max_x = np.min(all_points[:, 0]), np.max(all_points[:, 0])
        min_y, max_y = np.min(all_points[:, 1]), np.max(all_points[:, 1])
        pad = 30
        w, h = self.width(), self.height()
        sx = (w - 2 * pad) / (max_x - min_x) if max_x != min_x else 1
        sy = (h - 2 * pad) / (max_y - min_y) if max_y != min_y else 1
        s = min(sx, sy)

        def tf(p):
            return QPointF(pad + (p[0] - min_x) * s, h - pad - (p[1] - min_y) * s)

        painter.setPen(QPen(Qt.black, 2))
        painter.setBrush(Qt.NoBrush)
        
        # Simply draw all contours as outlines - this avoids hole issues
        for c in self.contours:
            if not c:
                continue
            # Create polygon points
            poly_points = [tf(p) for p in c]
            # Ensure polygon is closed
            if len(poly_points) > 1:
                # Check if first and last points are the same
                first = poly_points[0]
                last = poly_points[-1]
                if abs(first.x() - last.x()) > 0.1 or abs(first.y() - last.y()) > 0.1:
                    poly_points.append(first)
            # Draw the outline
            painter.drawPolyline(QPolygonF(poly_points))


class TexturePreviewWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pix = None
        self.setMinimumSize(200, 150)
        self.setStyleSheet("background:#f0f0f0; border:1px solid #ccc")

    def set_texture(self, path):
        if path and os.path.exists(path):
            self.pix = QPixmap(path)
        else:
            self.pix = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.pix and not self.pix.isNull():
            s = self.pix.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawPixmap((self.width() - s.width()) // 2, (self.height() - s.height()) // 2, s)
        else:
            p.drawText(self.rect(), Qt.AlignCenter, "No texture")


class FontPreviewWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = None
        self.setMinimumSize(200, 80)
        self.setStyleSheet("background:#f5f5f5; border:1px solid #ccc")

    def set_font(self, path):
        self.path = path
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.path:
            name = os.path.splitext(os.path.basename(self.path))[0]
            p.setFont(QFont(name, 24))
        p.drawText(self.rect(), Qt.AlignCenter, "AaBbCc 123")


class MeshView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mesh = None
        self.uv = None
        self.tex = None
        layout = QVBoxLayout(self)

        self.info = QLabel("No mesh")
        self.info.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.info)

        hl = QHBoxLayout()
        self.view_btn = QPushButton("View 3D")
        self.view_btn.clicked.connect(self.view)
        self.view_btn.setEnabled(False)
        hl.addWidget(self.view_btn)

        self.obj_btn = QPushButton("Export OBJ (textured)")
        self.obj_btn.clicked.connect(self.export_obj)
        self.obj_btn.setEnabled(False)
        hl.addWidget(self.obj_btn)

        self.ply_btn = QPushButton("Export PLY")
        self.ply_btn.clicked.connect(lambda: self.export_generic("PLY", "*.ply"))
        self.ply_btn.setEnabled(False)
        hl.addWidget(self.ply_btn)

        self.mf_btn = QPushButton("Export 3MF")
        self.mf_btn.clicked.connect(lambda: self.export_generic("3MF", "*.3mf"))
        self.mf_btn.setEnabled(False)
        hl.addWidget(self.mf_btn)

        layout.addLayout(hl)

    def set_mesh(self, m, uv=None, tex=None):
        self.mesh = m
        self.uv = uv
        self.tex = tex
        if m:
            self.info.setText(f"V:{len(m.vertices)} F:{len(m.faces)}")
            self.view_btn.setEnabled(True)
            self.obj_btn.setEnabled(True)
            self.ply_btn.setEnabled(True)
            self.mf_btn.setEnabled(True)
        else:
            self.info.setText("No mesh")
            self.view_btn.setEnabled(False)
            self.obj_btn.setEnabled(False)
            self.ply_btn.setEnabled(False)
            self.mf_btn.setEnabled(False)

    def view(self):
        if self.mesh:
            self.mesh.show()

    def export_obj(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save OBJ", "", "OBJ (*.obj)")
        if not path: return
        try:
            if self.tex and self.uv is not None:
                import shutil
                dest = os.path.join(os.path.dirname(path), os.path.basename(self.tex))
                shutil.copy(self.tex, dest)
                export_obj_with_texture(self.mesh, path, dest, self.uv)
                QMessageBox.information(self, "OK", "OBJ + texture exported!")
            else:
                self.mesh.export(path)
                QMessageBox.information(self, "OK", "OBJ exported")
        except Exception as e:
            QMessageBox.critical(self, "Err", str(e))

    def export_generic(self, name, ext):
        path, _ = QFileDialog.getSaveFileName(self, f"Save {name}", "", f"{name} ({ext})")
        if path:
            self.mesh.export(path)
            QMessageBox.information(self, "OK", f"{name} saved")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.fm = FontManager()
        self.mesh = None
        self.uv = None
        self.tex_path = None
        self.cfg_path = os.path.expanduser("~/.ttf23d.json")
        self.load_cfg()
        self.init_ui()

    def load_cfg(self):
        self.cfg = {"font": "", "h": 30, "sp": 10, "sc": 1, "tex": "", "uv": "planar", "uvs": 1}
        if os.path.exists(self.cfg_path):
            try:
                with open(self.cfg_path) as f:
                    self.cfg.update(json.load(f))
            except:
                pass
        self.tex_path = self.cfg.get("tex", "")

    def save_cfg(self):
        try:
            with open(self.cfg_path, "w") as f:
                json.dump(self.cfg, f)
        except:
            pass

    def init_ui(self):
        self.setWindowTitle("TTF → 3D Model v4.0 (Texture)")
        self.setGeometry(100, 100, 1400, 900)
        cw = QWidget()
        self.setCentralWidget(cw)
        main = QVBoxLayout(cw)

        tabs = QTabWidget()
        tab1 = QWidget()
        lo1 = QVBoxLayout(tab1)

        # Font
        g1 = QGroupBox("Font")
        h1 = QHBoxLayout()
        h1.addWidget(QLabel("Path:"))
        self.f_edit = QLineEdit(self.cfg.get("font", ""))
        self.f_edit.setReadOnly(True)
        h1.addWidget(self.f_edit)
        self.f_btn = QPushButton("Select")
        self.f_btn.clicked.connect(self.pick_font)
        h1.addWidget(self.f_btn)
        g1.setLayout(h1)
        lo1.addWidget(g1)

        self.f_prev = FontPreviewWidget()
        lo1.addWidget(self.f_prev)

        # Text
        g2 = QGroupBox("Text")
        lo2 = QVBoxLayout(g2)
        self.t_edit = QLineEdit("Hello World")
        lo2.addWidget(self.t_edit)
        lo1.addWidget(g2)

        # Samples
        g3 = QGroupBox("Samples")
        h3 = QHBoxLayout()
        for t, l in [("Hello", "Hello"), ("ABCD", "ABCD"), ("123", "123"), ("Test", "Test")]:
            b = QPushButton(l)
            b.clicked.connect(lambda _, x=t: self.t_edit.setText(x))
            h3.addWidget(b)
        g3.setLayout(h3)
        lo1.addWidget(g3)

        # Actions
        g4 = QGroupBox("Actions")
        h4 = QHBoxLayout()
        self.gen = QPushButton("Generate 3D")
        self.gen.clicked.connect(self.make)
        self.gen.setStyleSheet("background:#4CAF50; color:white; padding:8px")
        h4.addWidget(self.gen)
        self.stl = QPushButton("Save STL")
        self.stl.clicked.connect(self.save_stl)
        self.stl.setEnabled(False)
        h4.addWidget(self.stl)
        self.clr = QPushButton("Clear")
        self.clr.clicked.connect(self.clear)
        h4.addWidget(self.clr)
        g4.setLayout(h4)
        lo1.addWidget(g4)
        tabs.addTab(tab1, "Main")

        # Advanced
        tab2 = QWidget()
        loa = QVBoxLayout(tab2)
        g5 = QGroupBox("Geometry")
        grid = QGridLayout(g5)
        grid.addWidget(QLabel("Height:"), 0, 0)
        self.h_slide = QSlider(Qt.Horizontal)
        self.h_slide.setRange(1, 200)
        self.h_slide.setValue(self.cfg.get("h", 30))
        grid.addWidget(self.h_slide, 0, 1)
        grid.addWidget(QLabel(str(self.h_slide.value())), 0, 2)
        self.h_lab = QLabel()
        self.h_slide.valueChanged.connect(lambda v: self.h_lab.setText(str(v)))

        grid.addWidget(QLabel("Spacing:"), 1, 0)
        self.s_slide = QSlider(Qt.Horizontal)
        self.s_slide.setRange(0, 50)
        self.s_slide.setValue(self.cfg.get("sp", 10))
        grid.addWidget(self.s_slide, 1, 1)
        self.s_lab = QLabel(str(self.s_slide.value()))
        self.s_slide.valueChanged.connect(lambda v: self.s_lab.setText(str(v)))
        grid.addWidget(self.s_lab, 1, 2)

        grid.addWidget(QLabel("Scale:"), 2, 0)
        self.sc_spin = QDoubleSpinBox()
        self.sc_spin.setRange(0.1, 5)
        self.sc_spin.setValue(self.cfg.get("sc", 1))
        grid.addWidget(self.sc_spin, 2, 1)
        loa.addWidget(g5)

        # Texture
        g6 = QGroupBox("Texture Mapping")
        lot = QVBoxLayout(g6)
        self.tex_en = QCheckBox("Enable Texture")
        lot.addWidget(self.tex_en)

        ht = QHBoxLayout()
        ht.addWidget(QLabel("Image:"))
        self.tex_edit = QLineEdit(self.cfg.get("tex", ""))
        self.tex_edit.setReadOnly(True)
        ht.addWidget(self.tex_edit)
        self.t_btn = QPushButton("Select")
        self.t_btn.clicked.connect(self.pick_tex)
        ht.addWidget(self.t_btn)
        lot.addLayout(ht)

        self.t_prev = TexturePreviewWidget()
        self.t_prev.set_texture(self.cfg.get("tex", ""))
        lot.addWidget(self.t_prev)

        ug = QGridLayout()
        ug.addWidget(QLabel("UV Type:"), 0, 0)
        self.uvc = QComboBox()
        self.uvc.addItems(["planar", "cylindrical", "spherical", "box"])
        self.uvc.setCurrentText(self.cfg.get("uv", "planar"))
        ug.addWidget(self.uvc, 0, 1)
        ug.addWidget(QLabel("UV Scale:"), 1, 0)
        self.uvs = QDoubleSpinBox()
        self.uvs.setRange(0.1, 10)
        self.uvs.setValue(self.cfg.get("uvs", 1))
        ug.addWidget(self.uvs, 1, 1)
        lot.addLayout(ug)
        loa.addWidget(g6)
        tabs.addTab(tab2, "Settings")
        main.addWidget(tabs)

        # Preview
        sp = QSplitter(Qt.Horizontal)
        cg = QGroupBox("2D Contour")
        cl = QVBoxLayout(cg)
        self.cview = ContourView()
        cl.addWidget(self.cview)
        sp.addWidget(cg)

        mg = QGroupBox("3D Mesh")
        ml = QVBoxLayout(mg)
        self.mview = MeshView()
        ml.addWidget(self.mview)
        sp.addWidget(mg)
        sp.setSizes([650, 650])
        main.addWidget(sp)

        # Load last
        if self.cfg.get("font") and os.path.exists(self.cfg["font"]):
            try:
                self.fm.load_font(self.cfg["font"])
                self.f_prev.set_font(self.cfg["font"])
            except:
                pass

    def pick_font(self):
        p, _ = QFileDialog.getOpenFileName(self, "Font", "", "TTF/OTF (*.ttf *.otf)")
        if p:
            try:
                self.fm.load_font(p)
                self.f_edit.setText(p)
                self.f_prev.set_font(p)
                self.cfg["font"] = p
                self.save_cfg()
            except Exception as e:
                QMessageBox.critical(self, "Err", str(e))

    def pick_tex(self):
        p, _ = QFileDialog.getOpenFileName(self, "Texture", "", "Image (*.png *.jpg *.jpeg)")
        if p:
            self.tex_path = p
            self.tex_edit.setText(p)
            self.t_prev.set_texture(p)
            self.cfg["tex"] = p
            self.save_cfg()

    def make(self):
        if not self.fm.is_loaded():
            QMessageBox.warning(self, "!", "Select font first")
            return
        txt = self.t_edit.text().strip()
        if not txt:
            QMessageBox.warning(self, "!", "Enter text")
            return

        h = self.h_slide.value()
        sp = self.s_slide.value()
        sc = self.sc_spin.value()
        self.cfg.update({"h": h, "sp": sp, "sc": sc, "uv": self.uvc.currentText(), "uvs": self.uvs.value()})
        self.save_cfg()

        try:
            meshes = []
            contours = []  # for 2D display
            xo = 0
            
            # Get font metrics
            units_per_em = self.fm.font_info.get('units_per_em', 1000)
            
            for ch in txt:
                c = ord(ch)
                gn = self.fm.cmap.get(c)
                if not gn: continue
                
                # Get glyph metrics if available
                glyph_width = units_per_em * 0.5  # default fallback width
                try:
                    if 'hmtx' in self.fm.font:
                        glyph_width = self.fm.font['hmtx'].metrics[gn][0]
                except Exception:
                    pass
                
                cs = self.fm.get_glyph_contours(gn)
                if not cs: continue
                
                # Save ALL contours for 2D display
                scs = [[(x * sc, y * sc) for x, y in c] for c in cs]
                for c in scs:
                    contours.append([(x + xo, y) for x, y in c])
                
                # Process for 3D mesh
                hier = build_contour_hierarchy(scs)
                m = extrude_contours(hier, h)
                if not m:
                    # Still advance position even if mesh failed
                    xo += glyph_width * sc + sp * sc
                    continue
                
                m.apply_translation([xo, 0, 0])
                meshes.append(m)
                
                # Advance position using glyph width instead of mesh bounds
                xo += glyph_width * sc + sp * sc

            if not meshes:
                # Still show 2D contours even if no 3D mesh
                if contours:
                    self.cview.set_contours(contours)
                QMessageBox.warning(self, "!", "No mesh")
                return

            full = trimesh.util.concatenate(meshes)
            full.merge_vertices(merge_norm=True)
            full.remove_unreferenced_vertices()
            self.mesh = full
            
            # Show 2D contours
            self.cview.set_contours(contours)

            self.uv = None
            if self.tex_en.isChecked() and self.tex_path and os.path.exists(self.tex_path):
                self.uv = generate_uv_coordinates(full, self.uvc.currentText(), self.uvs.value())

            self.mview.set_mesh(full, self.uv, self.tex_path if self.tex_en.isChecked() else None)
            self.stl.setEnabled(True)
            QMessageBox.information(self, "OK", "Generated!")
        except Exception as e:
            QMessageBox.critical(self, "Err", str(e))

    def save_stl(self):
        p, _ = QFileDialog.getSaveFileName(self, "STL", "", "*.stl")
        if p:
            self.mesh.export(p)
            QMessageBox.information(self, "OK", "STL saved")

    def clear(self):
        self.mesh = None
        self.uv = None
        self.cview.clear()
        self.mview.set_mesh(None)
        self.stl.setEnabled(False)


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()