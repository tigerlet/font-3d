"""
TrueType Font to 3D Model Generator
Function: Convert characters from any TrueType font into 3D models with hole structures (STL format)
Core Dependencies: fontTools, shapely, trimesh
"""
# ==================== Import Libraries ====================
from fontTools.ttLib import TTFont  # Font file parsing
from fontTools.pens.basePen import BasePen  # Glyph contour collection
from shapely.geometry import Polygon  # Polygon geometry processing
import trimesh  # 3D mesh generation
import os  # File path handling
import numpy as np
# ==================== Data Structure Definitions ====================
"""
ContourPoint: 2D coordinate point, tuple[float, float]
RawContour: Raw contour data, list[ContourPoint]
ProcessedPolygon: Processed polygon structure {
    "polygon": shapely.Polygon,
    "is_outer": bool,   # Whether it's an outer contour
    "children": list    # Nested child contours
}
"""
# ==================== Custom Exception ====================
class FontProcessingError(Exception):
    """Exception for font processing errors"""

    def __init__(self, message):
        super().__init__(f"Font processing error: {message}")


# ==================== Contour Collection Pen ====================
class ContourPen(BasePen):
    """
    Font contour collection tool (inherits from BasePen)
    Attributes:
    - contours: list[RawContour] All collected contours
    - current_contour: RawContour Current contour being drawn
    Methods:
    - _moveTo: Start a new contour
    - _lineTo: Draw a straight line
    - _curveToOne: Process Bezier curves (simplified implementation)
    - _closePath: Close the current contour
    """

    def __init__(self, glyphSet):
        super().__init__(glyphSet)
        self.contours = []
        self.current_contour = []

    def _moveTo(self, pt):
        """Start a new contour path
        Args:
            pt (ContourPoint): Path start point (x, y)
        """
        self.current_contour = [pt]

    def _lineTo(self, pt):
        """Draw a straight line to the specified point
        Args:
            pt (ContourPoint): Line end point (x, y)
        """
        self.current_contour.append(pt)

    def cubic_bezier(self, t, P0, P1, P2, P3):
        """Calculate point on cubic Bezier curve"""
        x = (1 - t) ** 3 * P0[0] + 3 * (1 - t) ** 2 * t * P1[0] + 3 * (1 - t) * t ** 2 * P2[0] + t ** 3 * P3[0]
        y = (1 - t) ** 3 * P0[1] + 3 * (1 - t) ** 2 * t * P1[1] + 3 * (1 - t) * t ** 2 * P2[1] + t ** 3 * P3[1]
        return (x, y)

    def _curveToOne(self, pt1, pt2, pt3):
        """Process cubic Bezier curve
        Args:
            pt1: Control point 1
            pt2: Control point 2
            pt3: Curve end point
        """
        p0 = self.current_contour[-1]
        t_values = np.linspace(0, 1, 100)
        curve_points = [self.cubic_bezier(t, p0, pt1, pt2, pt3) for t in t_values]
        self.current_contour.extend(curve_points)

    def _closePath(self):
        """Close the current contour path"""
        if len(self.current_contour) > 0:
            self.contours.append(self.current_contour)
            self.current_contour = []


# ==================== Core Functions ====================
def get_glyph_contours(font_path, glyph_name):
    """
    Get contour data of a glyph

    Args:
        font_path (str): Path to the font file
        glyph_name (str): Glyph name (e.g., 'uni4E2D')

    Returns:
        list[RawContour]: List of contour data

    Raises:
        FileNotFoundError: Font file does not exist
        FontProcessingError: Contour collection failed
    """
    if not os.path.exists(font_path):
        raise FileNotFoundError(f"Font file not found: {font_path}")

    try:
        font = TTFont(font_path)
        glyph_set = font.getGlyphSet()
        glyph = glyph_set[glyph_name]

        pen = ContourPen(glyph_set)
        glyph.draw(pen)
        return pen.contours
    except KeyError:
        raise FontProcessingError(f"Glyph missing: {glyph_name}")
    except Exception as e:
        raise FontProcessingError(f"Contour collection failed: {str(e)}")


def build_contour_hierarchy(contours):
    """
    Build hierarchical structure with holes
    Args:
        contours (list[RawContour]): Raw contour data

    Returns:
        list[ProcessedPolygon]: Hierarchical structure data

    Implementation Steps:
    1. Convert contours to Shapely polygons
    2. Determine inner/outer contours by area sign
    3. Build contour hierarchy tree
    """
    processed = []

    # Convert raw data to polygons
    for contour in contours:
        coords = [(x, y) for x, y in contour]
        if len(coords) < 3:
            continue  # Skip invalid contours

        # Calculate signed area (determine contour direction)
        area = 0.5 * sum(x * y1 - x1 * y
                         for (x, y), (x1, y1) in zip(coords, coords[1:] + coords[:1]))
        is_outer = area < 0  # Outer contours are clockwise

        # Create polygon and fix geometry
        poly = Polygon(coords).buffer(0)
        processed.append({
            "polygon": poly,
            "is_outer": is_outer,
            "children": []
        })

    # Sort by area descending (outer layers first)
    processed.sort(key=lambda x: x["polygon"].area, reverse=True)

    # Build hierarchy
    hierarchy = []
    # Add outer contours to hierarchy first
    for poly in processed:
        if poly["is_outer"]:
            hierarchy.insert(0, poly)
    # Find parent outer contours for inner contours
    for poly in processed:
        if not poly["is_outer"]:
            # Find parent outer contour
            for parent in hierarchy:
                if parent["polygon"].contains(poly["polygon"]):
                    parent["children"].append(poly)
                    break

    return hierarchy


def extrude_contours(hierarchy, height=10.0):
    """
    Extrude 3D mesh
    Args:
        hierarchy (list[ProcessedPolygon]): Hierarchical structure data
        height (float): Extrusion height

    Returns:
        trimesh.Trimesh: Combined 3D mesh

    Implementation Details:
    - Handle polygons with holes
    - Automatic geometry repair
    - Mesh merging
    """
    meshes = []

    for outer in hierarchy:
        # Handle holes
        if outer["children"]:
            holes = [child["polygon"].exterior.coords[:-1] for child in outer["children"]]
            shape = Polygon(outer["polygon"].exterior, holes=holes).buffer(0)
        else:
            shape = outer["polygon"]

        # Generate 3D mesh
        mesh = trimesh.creation.extrude_polygon(shape, height=height)
        meshes.append(mesh)

    combined = trimesh.util.concatenate(meshes)
    combined.merge_vertices()
    combined.remove_unreferenced_vertices()
    return combined


# ==================== Main Generation Function ====================
def generate_stl_from_string(font_path, text, output_file, height=10.0, spacing=2.0):
    """
    Generate 3D model from text string
    Args:
        font_path (str): Path to the font file
        text (str): Input text
        output_file (str): Output STL file path
        height (float): Model height (mm)
        spacing (float): Character spacing (font units)

    Raises:
        ValueError: Invalid input parameters
        FontProcessingError: Generation failed
    """
    # Parameter validation
    if not text or not isinstance(text, str):
        raise ValueError("Invalid input text")
    if not font_path.lower().endswith(('.ttf', '.otf')):
        raise ValueError("Only TTF/OTF fonts are supported")

    try:
        font = TTFont(font_path)
        cmap = font.getBestCmap()  # Get character encoding mapping
    except Exception as e:
        raise FontProcessingError(f"Font loading failed: {str(e)}")

    all_meshes = []  # All character 3D meshes
    x_offset = 0.0  # X-axis offset

    # Process each character
    for char in text:
        code_point = ord(char)
        glyph_name = cmap.get(code_point, f"uni{code_point:04X}")

        try:
            # Step 1: Get contour data
            contours = get_glyph_contours(font_path, glyph_name)
            if not contours:
                print(f"Skipping empty character: {char}")
                continue

            # Build hierarchy
            hierarchy = build_contour_hierarchy(contours)

            # Generate 3D mesh for one character
            char_mesh = extrude_contours(hierarchy, height)

            # Calculate character width
            bounds = char_mesh.bounds
            char_width = abs(bounds[1][0] - bounds[0][0])

            # Apply position offset
            char_mesh.apply_translation([x_offset, 0, 0])

            all_meshes.append(char_mesh)

            # Update offset
            x_offset += char_width + spacing
        except Exception as e:
            print(f"Failed to generate character '{char}': {str(e)}")
            continue

    # Export final model
    if not all_meshes:
        raise FontProcessingError("No valid model generated")

    final_mesh = trimesh.util.concatenate(all_meshes)
    final_mesh.merge_vertices()
    final_mesh.remove_unreferenced_vertices()
    final_mesh.export(output_file)
    print("\nGeneration Result:")
    print(f"Vertex count: {len(final_mesh.vertices)}")
    print(f"Triangle faces: {len(final_mesh.faces)}")
    print(f"Model size: {final_mesh.extents}")
    print(f"Model generated successfully: {output_file}")


# ==================== Usage Example ====================
if __name__ == "__main__":
    # Generate 3D model for Chinese characters
    generate_stl_from_string(
        font_path="simkai.ttf",
        text="Xu Yuming",
        output_file="chinese_char.stl",
        height=25.0,
        spacing=10.0
    )
