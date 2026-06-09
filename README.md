# GlyphExtrude — TTF to 3D Model Generator v4.0

A PyQt5-based GUI application that converts TrueType/OpenType fonts into 3D models with texture mapping support.
![example1.png](example1.png)
![example2.png](example2.png)
## Features

- **Font to 3D Conversion**: Convert any TTF/OTF font character into an extruded 3D mesh
- **Multi-character Support**: Generate 3D models for entire strings/text
- **Texture Mapping**: Apply texture images with multiple UV mapping types (planar, cylindrical, spherical, box)
- **Nested Contour Handling**: Properly handles complex characters with nested structures (e.g., Chinese characters with holes like "国")
- **Multiple Export Formats**: OBJ (with textures), STL, PLY, 3MF
- **2D Contour Preview**: Visualize font glyph contours before 3D generation
- **Adjustable Parameters**: Control extrusion height, character spacing, and scale
- **Config Persistence**: Automatically saves and loads preferences

## Requirements

```
Python 3.x
PyQt5
fontTools
shapely
trimesh
numpy
```

Install dependencies:

```bash
pip install pyqt5 fonttools shapely trimesh numpy
```

## Usage

Run the application:

```bash
python GlyphExtrude.py
```

### Basic Workflow

1. **Select Font**: Click "Select" in the Font group to choose a TTF or OTF file
2. **Enter Text**: Type the text you want to convert in the Text field
3. **Adjust Settings** (optional): Go to the "Settings" tab to adjust:
   - Geometry: Height, spacing, and scale
   - Texture: Enable/disable texture mapping, select image, choose UV type and scale
4. **Generate**: Click "Generate 3D" to create the 3D mesh
5. **Preview**: View the 2D contour and 3D mesh information
6. **Export**: Use buttons in the 3D Mesh panel to export in your preferred format, or click "Save STL" from the main tab

## Architecture

### Core Components

- **`FontManager`**: Loads and manages font files, extracts glyph information
- **`ContourPen`**: Custom pen class that collects glyph contour data from font outlines
- **`build_contour_hierarchy`**: Analyzes contour relationships to determine outer/inner boundaries and nested structures
- **`extrude_contours`**: Converts 2D hierarchical contours into 3D meshes using polygon extrusion
- **`generate_uv_coordinates`**: Generates texture mapping coordinates based on selected mapping type
- **`export_obj_with_texture`**: Exports mesh with MTL material file for textured OBJ output

### UI Components

- **`ContourView`**: Widget for rendering 2D contour previews
- **`TexturePreviewWidget`**: Displays selected texture images
- **`FontPreviewWidget`**: Shows font previews
- **`MeshView`**: 3D mesh information and export controls
- **`MainWindow`**: Main application window with tabbed interface

## Configuration

Settings are automatically saved to `~/.ttf23d.json`, including:

- Last used font file
- Geometry preferences (height, spacing, scale)
- Texture settings (image path, UV type, UV scale)

## Export Formats

| Format | Extension | Notes |
|--------|-----------|-------|
| OBJ | `.obj` | Supports texture mapping with MTL file |
| STL | `.stl` | Standard 3D printing format |
| PLY | `.ply` | Polygon file format |
| 3MF | `.3mf` | 3D Manufacturing Format |

## License

This project is for font-to-3D conversion purposes. Please ensure you have the appropriate rights to use any fonts you convert with this tool.
