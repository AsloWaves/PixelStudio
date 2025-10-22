# Pixel Studio

A full-featured pixel art drawing application with intelligent tracing capabilities.

## Features

### Core Features
- **Multi-tab Interface** - Work on multiple projects simultaneously
- **Layer System** - Create, delete, reorder, and manage layers
- **Home Page** - Quick access to recent projects
- **File Management** - Save, load, open, import, and recent files support
- **Resizable Panels** - Drag sash handles to resize tool and layer panels
- **Layout Presets** - Switch between Default, Wide Canvas, and Focus Mode layouts
- **Multi-Format Import** - Import PNG, JPG, BMP, GIF, TIFF, WebP images

### Drawing Tools
- **Pencil (P)** - Standard drawing tool
- **Magic Pencil (M)** - Intelligent line tracing that snaps to dark pixels
- **Eraser (E)** - Erase pixels
- **Line (L)** - Draw straight lines
- **Rectangle (R)** - Draw rectangles
- **Ellipse (O)** - Draw ellipses
- **Fill (F)** - Flood fill tool
- **Eyedropper (I)** - Pick colors from canvas
- **Hand (H)** - Pan the canvas
- **Zoom (Z)** - Zoom in/out

### Magic Pencil Tool
The Magic Pencil is a unique tool designed for tracing reference images:
1. Load a reference image as a layer
2. Create a new layer for tracing
3. Select the Magic Pencil tool (M)
4. Adjust the search radius with the slider
5. Draw over dark lines - the tool automatically snaps to the darkest pixel nearby
6. Perfect for tracing ship blueprints, technical drawings, and reference photos

### Interface Elements
- **Tool Panel** - Left sidebar with all drawing tools
- **Canvas Area** - Center workspace with tabbed documents
- **Layer Panel** - Right sidebar for layer management
- **Menu Bar** - File, Edit, View, and Layer menus
- **Status Bar** - Shows current tool and cursor position

### Keyboard Shortcuts

#### File Operations
- `Ctrl+N` - New project
- `Ctrl+O` - Open project
- `Ctrl+I` - Import image (as layer or new document)
- `Ctrl+S` - Save project
- `Ctrl+Shift+S` - Save As
- `Ctrl+E` - Export image

#### Edit Operations
- `Ctrl+Z` - Undo
- `Ctrl+Y` - Redo

#### View Operations
- `Ctrl++` - Zoom in
- `Ctrl+-` - Zoom out
- `Ctrl+0` - Reset zoom to 100%

#### Tool Selection
- `P` - Pencil
- `M` - Magic Pencil
- `E` - Eraser
- `L` - Line
- `R` - Rectangle
- `O` - Ellipse
- `F` - Fill
- `I` - Eyedropper
- `H` - Hand
- `Z` - Zoom

### File Formats
- **`.pxl`** - Pixel Studio project format (preserves layers)
- **`.png`** - Import/export as PNG images

## Usage

### Creating a New Project
1. Click "New Project" on home page or `File > New`
2. Enter dimensions or use preset (Shipbucket XXL2: 2500×505)
3. Start drawing!

### Tracing Reference Images
1. Open a reference image (`File > Open`)
2. Create a new layer for your tracing
3. Select the Magic Pencil tool
4. Adjust search radius as needed
5. Trace over the lines - the tool will snap to dark pixels

### Working with Layers
- **Add Layer**: Click `+` button or `Layer > New Layer`
- **Delete Layer**: Select layer and click `-` button
- **Reorder**: Use ▲▼ buttons to move layers up/down
- **Select Layer**: Click on layer name in layer list

### Saving Your Work
- **Save Project** (`Ctrl+S`): Saves as `.pxl` file with all layers
- **Export** (`Ctrl+E`): Exports as single `.png` image

## Use Cases

### HMS Hood Tracing
Perfect for tracing historical ship reference photos:
1. Load HMS Hood 1936 plan view as reference
2. Create new layer
3. Use Magic Pencil to trace hull outline
4. Adjust search radius for different line thicknesses
5. Export at Shipbucket scale (2 pixels = 1 foot)

### Pixel Art Creation
Standard pixel art workflow:
1. Create new project with desired dimensions
2. Use Pencil tool for precise pixel placement
3. Use layers to organize elements
4. Export as PNG when complete

## Technical Details

- Built with Python, Tkinter, and PIL/Pillow
- Supports RGBA color mode
- Layer-based compositing
- Configurable brush sizes and tool parameters
- Recent projects stored in `config.json`

## Installation

Requirements:
- Python 3.7+
- PIL/Pillow library

```bash
pip install Pillow
python main.py
```

## Project Structure

```
PixelStudio/
├── main.py          # Main application
├── config.json      # User configuration (auto-generated)
└── README.md        # This file
```

## Tips

1. **Magic Pencil Radius**: Start with radius 10, adjust based on reference image resolution
2. **Layers**: Use separate layers for different ship components (hull, superstructure, weapons)
3. **Color Swatches**: Left-click primary color, right-click to use secondary color
4. **Keyboard Shortcuts**: Learn tool shortcuts (P, M, E, etc.) for faster workflow

## Future Enhancements

- [ ] Undo/Redo implementation
- [ ] Shape tool implementations (Line, Rectangle, Ellipse)
- [ ] Zoom and pan functionality
- [ ] Grid overlay
- [ ] Animation support (frames/timeline)
- [ ] Onion skinning
- [ ] More advanced fill algorithms
- [ ] Selection tools
- [ ] Transform tools (rotate, scale, flip)

## License

MIT License - Feel free to modify and use for your projects!

---

Created for pixel art and technical drawing, with special focus on ship blueprint tracing.
