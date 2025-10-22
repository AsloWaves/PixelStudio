"""
Pixel Studio - A pixel art drawing application
Similar to Aseprite with Magic Pencil functionality
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
from PIL import Image, ImageDraw, ImageTk
import json
import os
from datetime import datetime
import math
import sys
import threading
import queue
from collections import deque

# Debug logging system (disabled by default)
# DEBUG_LOG = "C:\\Research\\PixelStudio\\debug.log"
# def log(message):
#     """Write to debug log file"""
#     with open(DEBUG_LOG, 'a') as f:
#         f.write(f"{datetime.now()}: {message}\n")
#     print(message)

# Configuration
CONFIG_FILE = "config.json"
RECENT_PROJECTS_MAX = 10


class MagicPencilWorker(threading.Thread):
    """Background worker thread for Magic Pencil pixel searching"""

    def __init__(self):
        super().__init__(daemon=True)
        self.request_queue = queue.Queue(maxsize=10)  # Limit queue to prevent backlog
        self.response_queue = queue.Queue()
        self.running = True

    def run(self):
        """Main worker loop - processes pixel search requests"""
        while self.running:
            try:
                # Get request with timeout to check running flag
                request = self.request_queue.get(timeout=0.1)

                # Unpack request
                request_id = request['id']
                mode = request['mode']
                reference_img = request['reference_image']
                current_layer_img = request['current_layer_image']
                x = request['x']
                y = request['y']
                radius = request['radius']
                threshold = request['threshold']
                current_color = request['current_color']
                last_drawn_x = request['last_drawn_x']
                last_drawn_y = request['last_drawn_y']

                # Perform pixel search based on mode
                if mode == "directional":
                    snap_x, snap_y, found = self._find_directional_pixel(
                        reference_img, current_layer_img, x, y, radius, threshold,
                        current_color, last_drawn_x, last_drawn_y
                    )
                elif mode == "connected":
                    snap_x, snap_y, found = self._find_connected_pixel(
                        reference_img, current_layer_img, x, y, radius, threshold,
                        current_color, last_drawn_x, last_drawn_y
                    )
                else:
                    snap_x, snap_y, found = self._find_darkest_pixel(
                        reference_img, x, y, radius, threshold
                    )

                # Send result back
                self.response_queue.put({
                    'id': request_id,
                    'x': snap_x,
                    'y': snap_y,
                    'found': found
                })

            except queue.Empty:
                continue
            except Exception as e:
                # Log error but keep running
                print(f"Worker error: {e}")
                continue

    def stop(self):
        """Stop the worker thread"""
        self.running = False

    def _find_darkest_pixel(self, image, x, y, radius, dark_threshold):
        """Find darkest pixel within radius"""
        pixels = image.load()
        darkest_value = 255
        darkest_x, darkest_y = x, y

        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                check_x = x + dx
                check_y = y + dy

                if 0 <= check_x < image.width and 0 <= check_y < image.height:
                    distance = math.sqrt(dx*dx + dy*dy)
                    if distance <= radius:
                        pixel = pixels[check_x, check_y]
                        brightness = (pixel[0] + pixel[1] + pixel[2]) / 3
                        if brightness < darkest_value:
                            darkest_value = brightness
                            darkest_x = check_x
                            darkest_y = check_y

        found_dark_pixel = darkest_value < dark_threshold
        return darkest_x, darkest_y, found_dark_pixel

    def _find_directional_pixel(self, reference_image, current_layer_image, x, y, radius,
                                dark_threshold, current_color, last_drawn_x, last_drawn_y):
        """Find best pixel using directional scoring"""
        pixels = reference_image.load()
        layer_pixels = current_layer_image.load()

        best_score = -999999
        best_x, best_y = x, y

        # Calculate movement direction
        movement_dx = 0
        movement_dy = 0
        has_movement = False

        if last_drawn_x is not None and last_drawn_y is not None:
            movement_dx = x - last_drawn_x
            movement_dy = y - last_drawn_y
            movement_length = math.sqrt(movement_dx**2 + movement_dy**2)
            if movement_length > 0:
                movement_dx /= movement_length
                movement_dy /= movement_length
                has_movement = True

        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                check_x = x + dx
                check_y = y + dy

                if not (0 <= check_x < reference_image.width and 0 <= check_y < reference_image.height):
                    continue

                distance = math.sqrt(dx*dx + dy*dy)
                if distance > radius:
                    continue

                pixel = pixels[check_x, check_y]
                brightness = (pixel[0] + pixel[1] + pixel[2]) / 3

                if brightness >= dark_threshold:
                    continue

                score = 0
                darkness = 255 - brightness
                score += darkness * 1.0

                if has_movement and (last_drawn_x != check_x or last_drawn_y != check_y):
                    pixel_dx = check_x - last_drawn_x
                    pixel_dy = check_y - last_drawn_y
                    pixel_length = math.sqrt(pixel_dx**2 + pixel_dy**2)

                    if pixel_length > 0:
                        pixel_dx /= pixel_length
                        pixel_dy /= pixel_length
                        dot = movement_dx * pixel_dx + movement_dy * pixel_dy

                        if dot < -0.3:
                            continue

                        score += dot * 100

                layer_pixel = layer_pixels[check_x, check_y]
                if layer_pixel == current_color:
                    score -= 500

                dist_from_cursor = math.sqrt(dx**2 + dy**2)
                score -= dist_from_cursor * 2.0

                if score > best_score:
                    best_score = score
                    best_x = check_x
                    best_y = check_y

        found = best_score > -999999
        return best_x, best_y, found

    def _find_connected_pixel(self, reference_image, current_layer_image, x, y, radius,
                             dark_threshold, current_color, last_drawn_x, last_drawn_y):
        """Find best pixel using connected pixel following"""
        pixels = reference_image.load()
        layer_pixels = current_layer_image.load()

        if last_drawn_x is None or last_drawn_y is None:
            return self._find_darkest_pixel(reference_image, x, y, radius, dark_threshold)

        visited = set()
        queue_items = deque([(last_drawn_x, last_drawn_y, 0)])
        best_x, best_y = x, y
        best_distance = 999999
        found = False
        max_iterations = 200

        iterations = 0
        while queue_items and iterations < max_iterations:
            iterations += 1
            px, py, dist = queue_items.popleft()

            if (px, py) in visited:
                continue
            visited.add((px, py))

            if 0 <= px < reference_image.width and 0 <= py < reference_image.height:
                pixel = pixels[px, py]
                brightness = (pixel[0] + pixel[1] + pixel[2]) / 3

                if brightness < dark_threshold:
                    cursor_dist = math.sqrt((px - x)**2 + (py - y)**2)

                    if cursor_dist <= radius:
                        layer_pixel = layer_pixels[px, py]
                        is_already_drawn = (layer_pixel == current_color)

                        if not is_already_drawn:
                            if cursor_dist < best_distance:
                                best_distance = cursor_dist
                                best_x = px
                                best_y = py
                                found = True
                                if cursor_dist < 3:
                                    return best_x, best_y, found

                    if dist < radius:
                        for ndx, ndy in [(-1,0), (1,0), (0,-1), (0,1), (-1,-1), (-1,1), (1,-1), (1,1)]:
                            nx, ny = px + ndx, py + ndy
                            if (nx, ny) not in visited:
                                queue_items.append((nx, ny, dist + 1))

        return best_x, best_y, found


class WorkerThread(threading.Thread):
    """General-purpose worker thread for CPU-intensive operations"""

    def __init__(self):
        super().__init__(daemon=True)
        self.task_queue = queue.Queue()
        self.result_queue = queue.Queue()
        self.running = True

    def run(self):
        """Main worker loop - processes various task types"""
        while self.running:
            try:
                task = self.task_queue.get(timeout=0.1)

                task_id = task['id']
                task_type = task['type']
                task_data = task['data']

                try:
                    # Process task based on type
                    if task_type == 'FILE_SAVE':
                        result = self._save_document(task_data)
                    elif task_type == 'FILE_LOAD':
                        result = self._load_document(task_data)
                    elif task_type == 'FILE_EXPORT':
                        result = self._export_image(task_data)
                    elif task_type == 'FILE_IMPORT':
                        result = self._import_image(task_data)
                    elif task_type == 'COMPOSITE':
                        result = self._composite_layers(task_data)
                    elif task_type == 'COMPOSITE_BELOW':
                        result = self._composite_below_active(task_data)
                    elif task_type == 'FILL':
                        result = self._flood_fill(task_data)
                    elif task_type == 'SAVE_STATE':
                        result = self._save_undo_state(task_data)
                    else:
                        result = {'success': False, 'error': f'Unknown task type: {task_type}'}

                    # Send result back
                    self.result_queue.put({
                        'id': task_id,
                        'type': task_type,
                        'success': result.get('success', True),
                        'data': result
                    })

                except Exception as e:
                    # Send error result
                    self.result_queue.put({
                        'id': task_id,
                        'type': task_type,
                        'success': False,
                        'error': str(e)
                    })
                    print(f"Worker task error: {e}")
                    import traceback
                    traceback.print_exc()

            except queue.Empty:
                continue

    def stop(self):
        """Stop the worker thread"""
        self.running = False

    def _save_document(self, data):
        """Save document to file"""
        filepath = data['filepath']
        width = data['width']
        height = data['height']
        layers = data['layers']

        doc_data = {
            "width": width,
            "height": height,
            "layers": []
        }

        # Save each layer as PNG
        base_path = os.path.splitext(filepath)[0]
        for i, layer_info in enumerate(layers):
            layer_path = f"{base_path}_layer{i}.png"
            layer_info['image'].save(layer_path)
            doc_data["layers"].append({
                "name": layer_info['name'],
                "visible": layer_info['visible'],
                "file": os.path.basename(layer_path)
            })

        # Save metadata
        with open(filepath, 'w') as f:
            json.dump(doc_data, f, indent=2)

        return {'success': True, 'filepath': filepath}

    def _load_document(self, data):
        """Load document from file"""
        filepath = data['filepath']

        with open(filepath, 'r') as f:
            doc_data = json.load(f)

        layers = []
        base_dir = os.path.dirname(filepath)

        for layer_data in doc_data["layers"]:
            layer_path = os.path.join(base_dir, layer_data["file"])
            layer_image = Image.open(layer_path).convert("RGBA")
            layers.append({
                'name': layer_data["name"],
                'visible': layer_data["visible"],
                'image': layer_image
            })

        return {
            'success': True,
            'width': doc_data["width"],
            'height': doc_data["height"],
            'layers': layers,
            'filepath': filepath
        }

    def _export_image(self, data):
        """Export composite image"""
        filepath = data['filepath']
        composite = data['composite']

        composite.save(filepath)

        return {'success': True, 'filepath': filepath}

    def _import_image(self, data):
        """Import and process image"""
        filepath = data['filepath']
        target_width = data.get('target_width')
        target_height = data.get('target_height')

        img = Image.open(filepath).convert("RGBA")

        # Resize if requested
        if target_width and target_height:
            if img.width != target_width or img.height != target_height:
                resize_mode = data.get('resize_mode', 'fit')
                if resize_mode == 'resize':
                    img = img.resize((target_width, target_height), Image.LANCZOS)
                elif resize_mode == 'fit':
                    new_img = Image.new("RGBA", (target_width, target_height), (0, 0, 0, 0))
                    new_img.paste(img, (0, 0))
                    img = new_img

        return {
            'success': True,
            'image': img,
            'original_width': img.width,
            'original_height': img.height,
            'filepath': filepath
        }

    def _composite_layers(self, data):
        """Composite all visible layers"""
        width = data['width']
        height = data['height']
        layers = data['layers']

        composite = Image.new("RGBA", (width, height), (255, 255, 255, 255))
        for layer_info in layers:
            if layer_info['visible']:
                composite = Image.alpha_composite(composite, layer_info['image'])

        return {'success': True, 'composite': composite}

    def _composite_below_active(self, data):
        """Composite layers below active layer"""
        width = data['width']
        height = data['height']
        layers = data['layers']
        active_index = data['active_index']

        composite = Image.new("RGBA", (width, height), (255, 255, 255, 255))
        for i, layer_info in enumerate(layers):
            if i < active_index and layer_info['visible']:
                composite = Image.alpha_composite(composite, layer_info['image'])

        return {'success': True, 'composite': composite}

    def _flood_fill(self, data):
        """Perform flood fill on image"""
        image = data['image'].copy()  # Work on copy
        x = data['x']
        y = data['y']
        color = data['color']

        from PIL import ImageDraw
        ImageDraw.floodfill(image, (x, y), color)

        return {'success': True, 'image': image}

    def _save_undo_state(self, data):
        """Create deep copy of layers for undo"""
        layers = data['layers']

        state = []
        for layer_info in layers:
            state.append({
                'name': layer_info['name'],
                'image': layer_info['image'].copy(),
                'visible': layer_info['visible'],
                'locked': layer_info.get('locked', False)
            })

        return {'success': True, 'state': state}


class PixelStudio:
    def __init__(self, root):
        self.root = root
        self.root.title("Pixel Studio")
        self.root.geometry("1400x900")

        # Application state
        self.documents = []
        self.current_doc = None
        self.recent_projects = []
        self.config = self.load_config()

        # Tool state
        self.current_tool = "pencil"
        self.current_color = (0, 0, 0, 255)
        self.secondary_color = (255, 255, 255, 255)
        self.brush_size = 1
        self.magic_pencil_radius = 10
        self.magic_pencil_mode = "directional"  # "directional" or "connected"
        self.magic_pencil_threshold = 200  # Darkness threshold (0=black, 255=white)

        # Drawing state
        self.is_drawing = False
        self.last_x = None
        self.last_y = None
        self.last_drawn_x = None  # Last position where magic pencil actually drew
        self.last_drawn_y = None

        # Continuous drawing for Magic Pencil
        self.magic_pencil_timer = None
        self.magic_pencil_draw_x = None
        self.magic_pencil_draw_y = None

        # Threading for Magic Pencil
        self.magic_worker = MagicPencilWorker()
        self.magic_worker.start()
        self.magic_request_id = 0
        self.pending_magic_results = {}  # Track pending requests

        # General-purpose worker thread
        self.worker = WorkerThread()
        self.worker.start()
        self.task_id = 0
        self.pending_tasks = {}  # Track pending tasks

        # Start polling for results
        self.poll_magic_results()
        self.poll_worker_results()

        # Show home page or create UI
        if not self.config.get("skip_home", False):
            self.show_home_page()
        else:
            self.create_ui()

    def load_config(self):
        """Load application configuration"""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)
                    self.recent_projects = config.get("recent_projects", [])
                    return config
            except:
                return {}
        return {}

    def save_config(self):
        """Save application configuration"""
        config = {
            "recent_projects": self.recent_projects[:RECENT_PROJECTS_MAX],
            "skip_home": self.config.get("skip_home", False)
        }
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f, indent=2)

    def add_recent_project(self, filepath):
        """Add project to recent projects list"""
        if filepath in self.recent_projects:
            self.recent_projects.remove(filepath)
        self.recent_projects.insert(0, filepath)
        self.recent_projects = self.recent_projects[:RECENT_PROJECTS_MAX]
        self.save_config()

    def show_home_page(self):
        """Display home page with recent projects"""
        self.home_frame = tk.Frame(self.root, bg="#2b2b2b")
        self.home_frame.pack(fill=tk.BOTH, expand=True)

        # Title
        title = tk.Label(self.home_frame, text="Pixel Studio",
                        font=("Arial", 32, "bold"), bg="#2b2b2b", fg="white")
        title.pack(pady=50)

        # Buttons frame
        button_frame = tk.Frame(self.home_frame, bg="#2b2b2b")
        button_frame.pack(pady=20)

        # New Project button
        new_btn = tk.Button(button_frame, text="New Project",
                           command=self.new_project_dialog,
                           font=("Arial", 14), width=20, height=2,
                           bg="#4a4a4a", fg="white", relief=tk.FLAT)
        new_btn.pack(pady=10)

        # Open Project button
        open_btn = tk.Button(button_frame, text="Open Project",
                            command=self.open_project,
                            font=("Arial", 14), width=20, height=2,
                            bg="#4a4a4a", fg="white", relief=tk.FLAT)
        open_btn.pack(pady=10)

        # Recent projects section
        if self.recent_projects:
            recent_label = tk.Label(self.home_frame, text="Recent Projects",
                                   font=("Arial", 16, "bold"), bg="#2b2b2b", fg="white")
            recent_label.pack(pady=(40, 10))

            recent_list_frame = tk.Frame(self.home_frame, bg="#2b2b2b")
            recent_list_frame.pack()

            for project_path in self.recent_projects[:5]:
                if os.path.exists(project_path):
                    filename = os.path.basename(project_path)
                    proj_btn = tk.Button(recent_list_frame, text=filename,
                                        command=lambda p=project_path: self.open_project_file(p),
                                        font=("Arial", 11), width=40, height=1,
                                        bg="#3a3a3a", fg="white", relief=tk.FLAT,
                                        anchor='w', padx=10)
                    proj_btn.pack(pady=2)

    def close_home_page(self):
        """Close home page and show main UI"""
        if hasattr(self, 'home_frame'):
            self.home_frame.destroy()
        self.create_ui()

    def create_ui(self):
        """Create main application UI"""
        # Menu bar
        self.create_menu_bar()

        # Main container
        self.main_container = tk.PanedWindow(self.root, orient=tk.HORIZONTAL, bg="#2b2b2b",
                                             sashwidth=5, sashrelief=tk.RAISED)
        self.main_container.pack(fill=tk.BOTH, expand=True)

        # Left panel - Tools
        self.create_tool_panel(self.main_container)

        # Center panel - Canvas with tabs
        self.create_center_panel(self.main_container)

        # Right panel - Layers and properties
        self.create_right_panel(self.main_container)

        # Set sash positions to give center panel most of the space
        # Wait for window to be drawn then set positions
        self.root.update_idletasks()
        window_width = self.root.winfo_width()
        self.main_container.sash_place(0, 100, 0)  # First sash at 100px (tools width)
        self.main_container.sash_place(1, window_width - 250, 0)  # Second sash 250px from right (layer panel)

        # Status bar
        self.create_status_bar()

    def create_menu_bar(self):
        """Create menu bar"""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        # File menu
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="New", command=self.new_project_dialog, accelerator="Ctrl+N")
        file_menu.add_command(label="Open", command=self.open_project, accelerator="Ctrl+O")
        file_menu.add_command(label="Import", command=self.import_image, accelerator="Ctrl+I")
        file_menu.add_separator()
        file_menu.add_command(label="Save", command=self.save_project, accelerator="Ctrl+S")
        file_menu.add_command(label="Save As", command=self.save_project_as, accelerator="Ctrl+Shift+S")
        file_menu.add_command(label="Export", command=self.export_image, accelerator="Ctrl+E")
        file_menu.add_separator()

        # Recent files submenu
        self.recent_menu = tk.Menu(file_menu, tearoff=0)
        file_menu.add_cascade(label="Open Recent", menu=self.recent_menu)
        self.update_recent_menu()

        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.quit)

        # Edit menu
        edit_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Edit", menu=edit_menu)
        edit_menu.add_command(label="Undo", command=self.undo, accelerator="Ctrl+Z")
        edit_menu.add_command(label="Redo", command=self.redo, accelerator="Ctrl+Y")
        edit_menu.add_separator()
        edit_menu.add_command(label="Clear Canvas", command=self.clear_canvas)

        # View menu
        view_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="View", menu=view_menu)
        view_menu.add_command(label="Zoom In", command=self.zoom_in, accelerator="Ctrl++")
        view_menu.add_command(label="Zoom Out", command=self.zoom_out, accelerator="Ctrl+-")
        view_menu.add_command(label="Zoom 100%", command=self.zoom_reset, accelerator="Ctrl+0")
        view_menu.add_separator()
        view_menu.add_checkbutton(label="Show Grid", command=self.toggle_grid)
        view_menu.add_separator()

        # Layout submenu
        layout_menu = tk.Menu(view_menu, tearoff=0)
        view_menu.add_cascade(label="Layout", menu=layout_menu)
        layout_menu.add_command(label="Default", command=lambda: self.apply_layout("default"))
        layout_menu.add_command(label="Wide Canvas", command=lambda: self.apply_layout("wide"))
        layout_menu.add_command(label="Focus Mode", command=lambda: self.apply_layout("focus"))
        layout_menu.add_separator()
        layout_menu.add_command(label="Save Current Layout", command=self.save_layout)

        # Layer menu
        layer_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Layer", menu=layer_menu)
        layer_menu.add_command(label="New Layer", command=self.new_layer)
        layer_menu.add_command(label="Duplicate Layer", command=self.duplicate_layer)
        layer_menu.add_command(label="Delete Layer", command=self.delete_layer)
        layer_menu.add_separator()
        layer_menu.add_command(label="Merge Down", command=self.merge_layer_down)

        # Bind keyboard shortcuts
        self.root.bind("<Control-n>", lambda e: self.new_project_dialog())
        self.root.bind("<Control-o>", lambda e: self.open_project())
        self.root.bind("<Control-i>", lambda e: self.import_image())
        self.root.bind("<Control-s>", lambda e: self.save_project())
        self.root.bind("<Control-Shift-S>", lambda e: self.save_project_as())
        self.root.bind("<Control-e>", lambda e: self.export_image())
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Control-y>", lambda e: self.redo())

    def update_recent_menu(self):
        """Update recent files menu"""
        self.recent_menu.delete(0, tk.END)
        for project_path in self.recent_projects:
            if os.path.exists(project_path):
                filename = os.path.basename(project_path)
                self.recent_menu.add_command(
                    label=filename,
                    command=lambda p=project_path: self.open_project_file(p)
                )

    def create_tool_panel(self, parent):
        """Create left tool panel with scrollable canvas"""
        # Container frame
        container = tk.Frame(parent, width=180, bg="#3a3a3a")
        parent.add(container, minsize=150, width=180)

        # Create canvas and scrollbar for scrolling
        canvas = tk.Canvas(container, bg="#3a3a3a", highlightthickness=0)
        scrollbar = tk.Scrollbar(container, orient=tk.VERTICAL, command=canvas.yview)
        tool_frame = tk.Frame(canvas, bg="#3a3a3a")

        # Configure scrolling
        tool_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=tool_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        # Pack canvas and scrollbar
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Enable mouse wheel scrolling only when over tool panel
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1*(event.delta/120)), "units")

        # Bind to container and tool_frame, not globally
        container.bind("<Enter>", lambda e: container.bind_all("<MouseWheel>", _on_mousewheel))
        container.bind("<Leave>", lambda e: container.unbind_all("<MouseWheel>"))

        tk.Label(tool_frame, text="Tools", bg="#3a3a3a", fg="white",
                font=("Arial", 10, "bold")).pack(pady=10)

        # Tools container for grid layout
        tools_container = tk.Frame(tool_frame, bg="#3a3a3a")
        tools_container.pack(pady=5)

        tools = [
            ("Pencil", "pencil", "P"),
            ("Magic Pencil", "magic_pencil", "M"),
            ("Eraser", "eraser", "E"),
            ("Line", "line", "L"),
            ("Rectangle", "rectangle", "R"),
            ("Ellipse", "ellipse", "O"),
            ("Fill", "fill", "F"),
            ("Eyedropper", "eyedropper", "I"),
            ("Hand", "hand", "H"),
            ("Zoom", "zoom", "Z")
        ]

        for idx, (name, tool_id, shortcut) in enumerate(tools):
            row = idx // 2  # Integer division for row
            col = idx % 2   # Modulo for column (0 or 1)

            btn = tk.Button(tools_container, text=f"{name}\n({shortcut})",
                           command=lambda t=tool_id: self.select_tool(t),
                           width=10, height=2, bg="#4a4a4a", fg="white")
            btn.grid(row=row, column=col, pady=2, padx=2)

            # Bind keyboard shortcut
            self.root.bind(shortcut.lower(), lambda e, t=tool_id: self.select_tool(t))

        # Brush size
        tk.Label(tool_frame, text="Brush Size", bg="#3a3a3a", fg="white").pack(pady=(20, 5))
        self.brush_size_scale = tk.Scale(tool_frame, from_=1, to=20, orient=tk.HORIZONTAL,
                                         command=self.update_brush_size, bg="#4a4a4a", fg="white")
        self.brush_size_scale.set(1)
        self.brush_size_scale.pack(padx=5)

        # Magic Pencil radius (always visible now)
        self.magic_radius_label = tk.Label(tool_frame, text="Search Radius", bg="#3a3a3a", fg="white")
        self.magic_radius_label.pack(pady=(20, 5))
        self.magic_radius_scale = tk.Scale(tool_frame, from_=2, to=50, orient=tk.HORIZONTAL,
                                           command=self.update_magic_radius, bg="#4a4a4a", fg="white")
        self.magic_radius_scale.set(10)
        self.magic_radius_scale.pack(padx=5)

        # Magic Pencil mode selector
        tk.Label(tool_frame, text="Magic Pencil Mode", bg="#3a3a3a", fg="white").pack(pady=(10, 5))
        self.magic_mode_var = tk.StringVar(value="directional")
        mode_frame = tk.Frame(tool_frame, bg="#3a3a3a")
        mode_frame.pack()

        tk.Radiobutton(mode_frame, text="Directional", variable=self.magic_mode_var,
                      value="directional", command=self.update_magic_mode,
                      bg="#3a3a3a", fg="white", selectcolor="#4a4a4a",
                      activebackground="#3a3a3a", activeforeground="white").pack(anchor=tk.W)
        tk.Radiobutton(mode_frame, text="Connected", variable=self.magic_mode_var,
                      value="connected", command=self.update_magic_mode,
                      bg="#3a3a3a", fg="white", selectcolor="#4a4a4a",
                      activebackground="#3a3a3a", activeforeground="white").pack(anchor=tk.W)

        # Magic Pencil darkness threshold
        tk.Label(tool_frame, text="Darkness Threshold", bg="#3a3a3a", fg="white").pack(pady=(10, 5))
        self.magic_threshold_scale = tk.Scale(tool_frame, from_=50, to=250, orient=tk.HORIZONTAL,
                                              command=self.update_magic_threshold, bg="#4a4a4a", fg="white")
        self.magic_threshold_scale.set(200)
        self.magic_threshold_scale.pack(padx=5)
        tk.Label(tool_frame, text="(Lower = darker lines only)", bg="#3a3a3a", fg="gray",
                font=("Arial", 8)).pack()

        # Color swatches
        tk.Label(tool_frame, text="Colors", bg="#3a3a3a", fg="white").pack(pady=(20, 5))

        color_frame = tk.Frame(tool_frame, bg="#3a3a3a")
        color_frame.pack()

        self.primary_color_btn = tk.Button(color_frame, bg="black", width=6, height=3,
                                           command=self.choose_primary_color)
        self.primary_color_btn.grid(row=0, column=0, padx=2)

        self.secondary_color_btn = tk.Button(color_frame, bg="white", width=6, height=3,
                                            command=self.choose_secondary_color)
        self.secondary_color_btn.grid(row=0, column=1, padx=2)

        # Add spacing at bottom to ensure scrollability
        tk.Label(tool_frame, text="", bg="#3a3a3a").pack(pady=30)

    def create_center_panel(self, parent):
        """Create center panel with tabbed interface"""
        center_frame = tk.Frame(parent, bg="#2b2b2b")
        parent.add(center_frame, minsize=400, stretch="always")

        # Tab control
        self.notebook = ttk.Notebook(center_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", self.on_tab_changed)

        # If no home page was shown, create a default document
        if not hasattr(self, 'home_frame'):
            self.new_project(800, 600)

    def create_right_panel(self, parent):
        """Create right panel for layers"""
        right_frame = tk.Frame(parent, width=250, bg="#3a3a3a")
        parent.add(right_frame, minsize=200, width=250)

        tk.Label(right_frame, text="Layers", bg="#3a3a3a", fg="white",
                font=("Arial", 10, "bold")).pack(pady=10)

        # Layer controls
        layer_btn_frame = tk.Frame(right_frame, bg="#3a3a3a")
        layer_btn_frame.pack()

        tk.Button(layer_btn_frame, text="+", command=self.new_layer,
                 width=3, bg="#4a4a4a", fg="white").grid(row=0, column=0, padx=2)
        tk.Button(layer_btn_frame, text="-", command=self.delete_layer,
                 width=3, bg="#4a4a4a", fg="white").grid(row=0, column=1, padx=2)
        tk.Button(layer_btn_frame, text="▲", command=self.move_layer_up,
                 width=3, bg="#4a4a4a", fg="white").grid(row=0, column=2, padx=2)
        tk.Button(layer_btn_frame, text="▼", command=self.move_layer_down,
                 width=3, bg="#4a4a4a", fg="white").grid(row=0, column=3, padx=2)

        # Layer list container with scrollbar
        layer_container = tk.Frame(right_frame, bg="#3a3a3a")
        layer_container.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        layer_scrollbar = tk.Scrollbar(layer_container)
        layer_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.layer_canvas = tk.Canvas(layer_container, bg="#2b2b2b",
                                     yscrollcommand=layer_scrollbar.set,
                                     highlightthickness=0)
        self.layer_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        layer_scrollbar.config(command=self.layer_canvas.yview)

        # Frame to hold layer widgets
        self.layer_list_frame = tk.Frame(self.layer_canvas, bg="#2b2b2b")
        self.layer_canvas_window = self.layer_canvas.create_window((0, 0), window=self.layer_list_frame, anchor='nw')

        # Bind to update scroll region
        self.layer_list_frame.bind('<Configure>', lambda e: self.layer_canvas.configure(scrollregion=self.layer_canvas.bbox('all')))

    def create_status_bar(self):
        """Create status bar"""
        self.status_bar = tk.Label(self.root, text="Ready", bd=1, relief=tk.SUNKEN,
                                   anchor=tk.W, bg="#3a3a3a", fg="white")
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def set_status(self, message):
        """Update status bar message"""
        if hasattr(self, 'status_bar'):
            self.status_bar.config(text=message)

    def select_tool(self, tool_id):
        """Select a drawing tool"""
        self.current_tool = tool_id
        self.status_bar.config(text=f"Tool: {tool_id.replace('_', ' ').title()}")

    def update_brush_size(self, value):
        """Update brush size"""
        self.brush_size = int(float(value))

    def update_magic_radius(self, value):
        """Update magic pencil search radius"""
        self.magic_pencil_radius = int(float(value))

    def update_magic_mode(self):
        """Update magic pencil mode"""
        self.magic_pencil_mode = self.magic_mode_var.get()
        mode_name = "Directional" if self.magic_pencil_mode == "directional" else "Connected"
        self.status_bar.config(text=f"Magic Pencil Mode: {mode_name}")

    def update_magic_threshold(self, value):
        """Update magic pencil darkness threshold"""
        self.magic_pencil_threshold = int(float(value))
        self.status_bar.config(text=f"Darkness Threshold: {self.magic_pencil_threshold}")

    def choose_primary_color(self):
        """Choose primary color"""
        color = colorchooser.askcolor(title="Choose Primary Color")
        if color[0]:
            rgb = tuple(int(c) for c in color[0])
            self.current_color = rgb + (255,)
            self.primary_color_btn.config(bg=color[1])

    def choose_secondary_color(self):
        """Choose secondary color"""
        color = colorchooser.askcolor(title="Choose Secondary Color")
        if color[0]:
            rgb = tuple(int(c) for c in color[0])
            self.secondary_color = rgb + (255,)
            self.secondary_color_btn.config(bg=color[1])

    def poll_magic_results(self):
        """Poll for Magic Pencil results from worker thread"""
        needs_update = False

        try:
            # Process all available results
            while True:
                result = self.magic_worker.response_queue.get_nowait()
                request_id = result['id']

                # Apply result if still relevant
                if request_id in self.pending_magic_results:
                    context = self.pending_magic_results[request_id]
                    if result['found']:
                        snap_x = result['x']
                        snap_y = result['y']

                        # Draw the pixel
                        layer = context['layer']
                        if self.brush_size == 1:
                            if 0 <= snap_x < layer.image.width and 0 <= snap_y < layer.image.height:
                                layer.image.putpixel((snap_x, snap_y), self.current_color)
                        else:
                            draw = ImageDraw.Draw(layer.image)
                            r = self.brush_size // 2
                            draw.ellipse([snap_x-r, snap_y-r, snap_x+r, snap_y+r], fill=self.current_color)

                        # Update last drawn position
                        self.last_drawn_x = snap_x
                        self.last_drawn_y = snap_y

                        # Mark that we need to update canvas
                        needs_update = True

                    # Remove from pending
                    del self.pending_magic_results[request_id]

        except queue.Empty:
            pass

        # Update canvas if any results were processed
        if needs_update and self.current_doc:
            self.update_canvas()

        # Schedule next poll (every 16ms ≈ 60fps)
        self.root.after(16, self.poll_magic_results)

    def continuous_magic_draw(self):
        """Continuously draw with magic pencil while button is held"""
        if self.magic_pencil_draw_x is not None and self.magic_pencil_draw_y is not None:
            # Draw at the current position
            self.draw_magic_point(self.magic_pencil_draw_x, self.magic_pencil_draw_y)

            # Schedule next draw (every 50ms = 20 times per second)
            self.magic_pencil_timer = self.root.after(50, self.continuous_magic_draw)

    def start_continuous_magic_draw(self, x, y):
        """Start continuous magic pencil drawing"""
        self.magic_pencil_draw_x = x
        self.magic_pencil_draw_y = y

        # Cancel existing timer if any
        if self.magic_pencil_timer is not None:
            self.root.after_cancel(self.magic_pencil_timer)

        # Start continuous drawing
        self.continuous_magic_draw()

    def stop_continuous_magic_draw(self):
        """Stop continuous magic pencil drawing"""
        # Cancel the timer
        if self.magic_pencil_timer is not None:
            self.root.after_cancel(self.magic_pencil_timer)
            self.magic_pencil_timer = None

        # Clear position
        self.magic_pencil_draw_x = None
        self.magic_pencil_draw_y = None

    def poll_worker_results(self):
        """Poll for results from general worker thread"""
        try:
            # Process all available results
            while True:
                result = self.worker.result_queue.get_nowait()
                task_id = result['id']
                task_type = result['type']

                # Handle result if still relevant
                if task_id in self.pending_tasks:
                    callback = self.pending_tasks[task_id].get('callback')

                    if result['success']:
                        # Call callback with result data
                        if callback:
                            callback(True, result['data'])
                    else:
                        # Handle error
                        error = result.get('error', 'Unknown error')
                        print(f"Task {task_type} failed: {error}")
                        if callback:
                            callback(False, {'error': error})

                    # Remove from pending
                    del self.pending_tasks[task_id]

        except queue.Empty:
            pass

        # Schedule next poll (every 50ms)
        self.root.after(50, self.poll_worker_results)

    def submit_task(self, task_type, task_data, callback=None):
        """Submit a task to the worker thread"""
        self.task_id += 1
        task_id = self.task_id

        task = {
            'id': task_id,
            'type': task_type,
            'data': task_data
        }

        self.pending_tasks[task_id] = {
            'type': task_type,
            'callback': callback
        }

        self.worker.task_queue.put(task)
        return task_id

    # Continued in next part...
    def new_project_dialog(self):
        """Show new project dialog"""
        if hasattr(self, 'home_frame'):
            self.close_home_page()

        dialog = tk.Toplevel(self.root)
        dialog.title("New Project")
        dialog.geometry("300x200")
        dialog.transient(self.root)

        tk.Label(dialog, text="Width:").grid(row=0, column=0, padx=10, pady=10, sticky='e')
        width_entry = tk.Entry(dialog, width=10)
        width_entry.insert(0, "800")
        width_entry.grid(row=0, column=1, padx=10, pady=10)

        tk.Label(dialog, text="Height:").grid(row=1, column=0, padx=10, pady=10, sticky='e')
        height_entry = tk.Entry(dialog, width=10)
        height_entry.insert(0, "600")
        height_entry.grid(row=1, column=1, padx=10, pady=10)

        # Preset buttons
        preset_frame = tk.Frame(dialog)
        preset_frame.grid(row=2, column=0, columnspan=2, pady=10)

        def set_shipbucket():
            width_entry.delete(0, tk.END)
            width_entry.insert(0, "2500")
            height_entry.delete(0, tk.END)
            height_entry.insert(0, "505")

        tk.Button(preset_frame, text="Shipbucket XXL2", command=set_shipbucket).pack(side=tk.LEFT, padx=5)

        def create():
            try:
                w = int(width_entry.get())
                h = int(height_entry.get())
                self.new_project(w, h)
                dialog.destroy()
            except ValueError:
                messagebox.showerror("Error", "Invalid dimensions")

        tk.Button(dialog, text="Create", command=create, width=10).grid(row=3, column=0, columnspan=2, pady=20)

    def new_project(self, width, height):
        """Create a new project"""
        doc = Document(width, height)
        self.documents.append(doc)

        # Create tab with canvas
        tab_frame = tk.Frame(self.notebook)
        self.notebook.add(tab_frame, text=f"Untitled {len(self.documents)}")

        # Canvas container with scrollbars
        canvas_container = tk.Frame(tab_frame)
        canvas_container.pack(fill=tk.BOTH, expand=True)

        h_scrollbar = tk.Scrollbar(canvas_container, orient=tk.HORIZONTAL)
        h_scrollbar.pack(side=tk.BOTTOM, fill=tk.X)

        v_scrollbar = tk.Scrollbar(canvas_container, orient=tk.VERTICAL)
        v_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        canvas = tk.Canvas(canvas_container, bg="#1a1a1a",
                          xscrollcommand=h_scrollbar.set,
                          yscrollcommand=v_scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        h_scrollbar.config(command=canvas.xview)
        v_scrollbar.config(command=canvas.yview)

        doc.canvas = canvas
        doc.tab_frame = tab_frame

        # Bind mouse events
        canvas.bind("<Button-1>", self.on_mouse_down)
        canvas.bind("<B1-Motion>", self.on_mouse_drag)
        canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
        canvas.bind("<Button-3>", self.on_right_click)
        canvas.bind("<Motion>", self.on_mouse_move)
        canvas.bind("<Leave>", self.on_mouse_leave)
        canvas.bind("<MouseWheel>", self.on_mouse_wheel)  # Windows/Mac
        canvas.bind("<Button-4>", self.on_mouse_wheel)    # Linux scroll up
        canvas.bind("<Button-5>", self.on_mouse_wheel)    # Linux scroll down

        # Select the new tab
        self.notebook.select(tab_frame)
        self.current_doc = doc
        self.update_canvas()
        self.update_layer_list()

    # File operations (using threaded worker)
    def save_project(self):
        if self.current_doc and self.current_doc.filepath:
            self._save_document_async(self.current_doc.filepath)
        else:
            self.save_project_as()

    def save_project_as(self):
        if not self.current_doc: return
        filepath = filedialog.asksaveasfilename(
            defaultextension=".pxl",
            filetypes=[("Pixel Studio Files", "*.pxl"), ("All Files", "*.*")]
        )
        if filepath:
            self._save_document_async(filepath)
            # Update tab name
            tab_index = self.documents.index(self.current_doc)
            self.notebook.tab(tab_index, text=os.path.basename(filepath))

    def _save_document_async(self, filepath):
        """Save document using worker thread"""
        if not self.current_doc:
            return

        # Prepare layer data (copy images for thread safety)
        layers_data = []
        for layer in self.current_doc.layers:
            layers_data.append({
                'name': layer.name,
                'visible': layer.visible,
                'image': layer.image.copy()
            })

        # Submit task
        def on_save_complete(success, data):
            if success:
                self.current_doc.filepath = data['filepath']
                self.add_recent_project(data['filepath'])
                self.set_status(f"Saved: {os.path.basename(data['filepath'])}")
            else:
                messagebox.showerror("Save Error", f"Failed to save file: {data.get('error', 'Unknown error')}")

        self.set_status("Saving...")
        self.submit_task('FILE_SAVE', {
            'filepath': filepath,
            'width': self.current_doc.width,
            'height': self.current_doc.height,
            'layers': layers_data
        }, callback=on_save_complete)

    def open_project(self):
        filepath = filedialog.askopenfilename(
            filetypes=[("Pixel Studio Files", "*.pxl"), ("PNG Files", "*.png"),
                      ("All Files", "*.*")]
        )
        if filepath:
            self.open_project_file(filepath)

    def open_project_file(self, filepath):
        """Open a specific project file using worker thread"""
        if hasattr(self, 'home_frame'):
            self.close_home_page()

        self.set_status(f"Loading {os.path.basename(filepath)}...")

        def on_load_complete(success, data):
            if not success:
                messagebox.showerror("Error", f"Failed to open file: {data.get('error', 'Unknown error')}")
                self.set_status("Ready")
                return

            try:
                if filepath.endswith('.pxl'):
                    # Create document from loaded data
                    doc = Document(data['width'], data['height'])
                    doc.layers = []
                    for layer_data in data['layers']:
                        layer = Layer(layer_data['name'], data['width'], data['height'])
                        layer.image = layer_data['image']
                        layer.visible = layer_data['visible']
                        doc.layers.append(layer)
                    doc.filepath = data['filepath']

                    # Reset history with loaded state
                    doc.history = []
                    doc.history_index = -1
                    doc._save_state()
                else:
                    # Simple image load
                    doc = Document(data['original_width'], data['original_height'])
                    doc.layers[0].image = data['image']
                    doc.filepath = data['filepath']

                self.documents.append(doc)

                # Create tab
                tab_frame = tk.Frame(self.notebook)
                self.notebook.add(tab_frame, text=os.path.basename(filepath))

                # Canvas setup
                canvas_container = tk.Frame(tab_frame)
                canvas_container.pack(fill=tk.BOTH, expand=True)

                canvas = tk.Canvas(canvas_container, bg="#1a1a1a")
                canvas.pack(fill=tk.BOTH, expand=True)

                doc.canvas = canvas
                doc.tab_frame = tab_frame

                # Bind events
                canvas.bind("<Button-1>", self.on_mouse_down)
                canvas.bind("<B1-Motion>", self.on_mouse_drag)
                canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
                canvas.bind("<Button-3>", self.on_right_click)
                canvas.bind("<Motion>", self.on_mouse_move)
                canvas.bind("<Leave>", self.on_mouse_leave)
                canvas.bind("<MouseWheel>", self.on_mouse_wheel)
                canvas.bind("<Button-4>", self.on_mouse_wheel)
                canvas.bind("<Button-5>", self.on_mouse_wheel)

                self.notebook.select(tab_frame)
                self.current_doc = doc
                self.update_canvas()
                self.update_layer_list()
                self.add_recent_project(filepath)
                self.set_status(f"Loaded: {os.path.basename(filepath)}")

            except Exception as e:
                messagebox.showerror("Error", f"Failed to create document: {str(e)}")
                self.set_status("Ready")

        # Submit load task
        if filepath.endswith('.pxl'):
            self.submit_task('FILE_LOAD', {'filepath': filepath}, callback=on_load_complete)
        else:
            self.submit_task('FILE_IMPORT', {'filepath': filepath}, callback=on_load_complete)

    def export_image(self):
        if not self.current_doc: return
        filepath = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG Files", "*.png"), ("All Files", "*.*")]
        )
        if filepath:
            # Get composite in background thread
            self.set_status("Exporting...")

            # Prepare layer data for compositing
            layers_data = []
            for layer in self.current_doc.layers:
                layers_data.append({
                    'visible': layer.visible,
                    'image': layer.image.copy()
                })

            def on_composite_done(success, data):
                if not success:
                    messagebox.showerror("Export Error", f"Failed to export: {data.get('error', 'Unknown error')}")
                    self.set_status("Ready")
                    return

                # Now export the composite
                composite = data['composite']

                def on_export_done(success, export_data):
                    if success:
                        self.set_status(f"Exported: {os.path.basename(filepath)}")
                    else:
                        messagebox.showerror("Export Error", f"Failed to save file: {export_data.get('error', 'Unknown error')}")
                        self.set_status("Ready")

                self.submit_task('FILE_EXPORT', {
                    'filepath': filepath,
                    'composite': composite
                }, callback=on_export_done)

            self.submit_task('COMPOSITE', {
                'width': self.current_doc.width,
                'height': self.current_doc.height,
                'layers': layers_data
            }, callback=on_composite_done)

    def import_image(self):
        """Import an image as a new layer or document"""
        filepath = filedialog.askopenfilename(
            title="Import Image",
            filetypes=[
                ("Image Files", "*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp"),
                ("PNG Files", "*.png"),
                ("JPEG Files", "*.jpg *.jpeg"),
                ("BMP Files", "*.bmp"),
                ("GIF Files", "*.gif"),
                ("TIFF Files", "*.tiff *.tif"),
                ("WebP Files", "*.webp"),
                ("All Files", "*.*")
            ]
        )

        if not filepath:
            return

        try:
            img = Image.open(filepath).convert("RGBA")

            # Ask user if they want to import as new document or new layer
            if self.current_doc:
                response = messagebox.askyesnocancel(
                    "Import Image",
                    "Import as new layer in current document?\n\n" +
                    "Yes: Add as new layer\n" +
                    "No: Open as new document\n" +
                    "Cancel: Cancel import"
                )

                if response is None:  # Cancel
                    return
                elif response:  # Yes - add as layer
                    # Check if image size matches
                    if img.width != self.current_doc.width or img.height != self.current_doc.height:
                        resize = messagebox.askyesno(
                            "Size Mismatch",
                            f"Image size ({img.width}x{img.height}) doesn't match " +
                            f"document ({self.current_doc.width}x{self.current_doc.height}).\n\n" +
                            "Resize image to fit?"
                        )
                        if resize:
                            img = img.resize((self.current_doc.width, self.current_doc.height), Image.LANCZOS)
                        else:
                            # Create canvas sized image and paste imported image
                            new_img = Image.new("RGBA", (self.current_doc.width, self.current_doc.height), (0, 0, 0, 0))
                            new_img.paste(img, (0, 0))
                            img = new_img

                    # Add as new layer
                    self.current_doc._save_state()
                    layer_name = os.path.basename(filepath)
                    layer = Layer(layer_name, self.current_doc.width, self.current_doc.height)
                    layer.image = img
                    self.current_doc.layers.append(layer)
                    self.current_doc.active_layer_index = len(self.current_doc.layers) - 1
                    self.update_layer_list()
                    self.update_canvas()
                    return

            # Import as new document (No or no current doc)
            if hasattr(self, 'home_frame'):
                self.close_home_page()

            doc = Document(img.width, img.height)
            doc.layers[0].image = img
            doc.layers[0].name = os.path.basename(filepath)
            self.documents.append(doc)

            # Create tab
            tab_frame = tk.Frame(self.notebook)
            self.notebook.add(tab_frame, text=os.path.basename(filepath))

            # Canvas setup
            canvas_container = tk.Frame(tab_frame)
            canvas_container.pack(fill=tk.BOTH, expand=True)

            canvas = tk.Canvas(canvas_container, bg="#1a1a1a")
            canvas.pack(fill=tk.BOTH, expand=True)

            doc.canvas = canvas
            doc.tab_frame = tab_frame

            # Bind events
            canvas.bind("<Button-1>", self.on_mouse_down)
            canvas.bind("<B1-Motion>", self.on_mouse_drag)
            canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
            canvas.bind("<Button-3>", self.on_right_click)
            canvas.bind("<Motion>", self.on_mouse_move)
            canvas.bind("<Leave>", self.on_mouse_leave)
            canvas.bind("<MouseWheel>", self.on_mouse_wheel)  # Windows/Mac
            canvas.bind("<Button-4>", self.on_mouse_wheel)    # Linux scroll up
            canvas.bind("<Button-5>", self.on_mouse_wheel)    # Linux scroll down

            self.notebook.select(tab_frame)
            self.current_doc = doc
            self.update_canvas()
            self.update_layer_list()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to import image: {str(e)}")

    def apply_layout(self, layout_name):
        """Apply a layout preset"""
        if not hasattr(self, 'main_container'):
            return

        self.root.update_idletasks()
        window_width = self.root.winfo_width()

        if layout_name == "default":
            # Default layout: Tools 100px, Canvas center, Layers 250px
            self.main_container.sash_place(0, 100, 0)
            self.main_container.sash_place(1, window_width - 250, 0)

        elif layout_name == "wide":
            # Wide canvas: narrow side panels
            self.main_container.sash_place(0, 80, 0)
            self.main_container.sash_place(1, window_width - 200, 0)

        elif layout_name == "focus":
            # Focus mode: minimal side panels
            self.main_container.sash_place(0, 60, 0)
            self.main_container.sash_place(1, window_width - 150, 0)

        self.status_bar.config(text=f"Applied {layout_name.title()} layout")

    def save_layout(self):
        """Save current layout to config"""
        if not hasattr(self, 'main_container'):
            return

        sash0_pos = self.main_container.sash_coord(0)[0]
        sash1_pos = self.main_container.sash_coord(1)[0]

        self.config["custom_layout"] = {
            "sash0": sash0_pos,
            "sash1": sash1_pos,
            "window_width": self.root.winfo_width(),
            "window_height": self.root.winfo_height()
        }
        self.save_config()
        messagebox.showinfo("Layout Saved", "Current layout has been saved")

    # Undo/Redo
    def undo(self):
        if self.current_doc and self.current_doc.undo():
            self.update_canvas()
            self.update_layer_list()
            self.status_bar.config(text="Undo")

    def redo(self):
        if self.current_doc and self.current_doc.redo():
            self.update_canvas()
            self.update_layer_list()
            self.status_bar.config(text="Redo")
    def clear_canvas(self):
        if self.current_doc:
            self.current_doc._save_state()
            self.current_doc.get_active_layer().clear()
            self.update_canvas()

    def zoom_in(self):
        if self.current_doc:
            self.current_doc.zoom_level = min(self.current_doc.zoom_level * 1.5, 16.0)
            self.update_canvas()
            self.status_bar.config(text=f"Zoom: {int(self.current_doc.zoom_level * 100)}%")

    def zoom_out(self):
        if self.current_doc:
            self.current_doc.zoom_level = max(self.current_doc.zoom_level / 1.5, 0.1)
            self.update_canvas()
            self.status_bar.config(text=f"Zoom: {int(self.current_doc.zoom_level * 100)}%")

    def zoom_reset(self):
        if self.current_doc:
            self.current_doc.zoom_level = 1.0
            self.update_canvas()
            self.status_bar.config(text="Zoom: 100%")

    def toggle_grid(self): pass

    def new_layer(self):
        if self.current_doc:
            self.current_doc._save_state()
            self.current_doc.add_layer(f"Layer {len(self.current_doc.layers) + 1}")
            self.update_layer_list()

    def duplicate_layer(self): pass
    def delete_layer(self):
        if self.current_doc and len(self.current_doc.layers) > 1:
            self.current_doc._save_state()
            self.current_doc.remove_layer(self.current_doc.active_layer_index)
            self.update_layer_list()
            self.update_canvas()

    def merge_layer_down(self): pass

    def move_layer_up(self):
        """Move current layer up in the stack (towards top)"""
        if not self.current_doc:
            return

        idx = self.current_doc.active_layer_index
        # Can't move up if already at top
        if idx >= len(self.current_doc.layers) - 1:
            return

        self.current_doc._save_state()

        # Swap with layer above
        self.current_doc.layers[idx], self.current_doc.layers[idx + 1] = \
            self.current_doc.layers[idx + 1], self.current_doc.layers[idx]

        # Update active index to follow the layer
        self.current_doc.active_layer_index = idx + 1

        self.update_layer_list()
        self.update_canvas()

    def move_layer_down(self):
        """Move current layer down in the stack (towards bottom)"""
        if not self.current_doc:
            return

        idx = self.current_doc.active_layer_index
        # Can't move down if already at bottom
        if idx <= 0:
            return

        self.current_doc._save_state()

        # Swap with layer below
        self.current_doc.layers[idx], self.current_doc.layers[idx - 1] = \
            self.current_doc.layers[idx - 1], self.current_doc.layers[idx]

        # Update active index to follow the layer
        self.current_doc.active_layer_index = idx - 1

        self.update_layer_list()
        self.update_canvas()

    def on_tab_changed(self, event):
        """Handle tab change"""
        tab_index = self.notebook.index(self.notebook.select())
        if tab_index < len(self.documents):
            self.current_doc = self.documents[tab_index]
            self.update_layer_list()

    def on_layer_select(self, layer_index):
        """Handle layer selection"""
        if self.current_doc:
            self.current_doc.active_layer_index = layer_index
            self.update_layer_list()

    def toggle_layer_visibility(self, layer_index):
        """Toggle layer visibility"""
        if self.current_doc:
            self.current_doc._save_state()
            self.current_doc.layers[layer_index].visible = not self.current_doc.layers[layer_index].visible
            self.update_layer_list()
            self.update_canvas()

    def toggle_layer_lock(self, layer_index):
        """Toggle layer lock"""
        if self.current_doc:
            self.current_doc._save_state()
            self.current_doc.layers[layer_index].locked = not self.current_doc.layers[layer_index].locked
            self.update_layer_list()

    def update_layer_list(self):
        """Update layer list with custom widgets"""
        # Clear existing widgets
        for widget in self.layer_list_frame.winfo_children():
            widget.destroy()

        if not self.current_doc:
            return

        # Create layer widgets (reverse order for top-to-bottom display)
        for i, layer in enumerate(reversed(self.current_doc.layers)):
            actual_index = len(self.current_doc.layers) - 1 - i
            is_active = actual_index == self.current_doc.active_layer_index

            # Layer frame
            layer_frame = tk.Frame(self.layer_list_frame,
                                  bg="#4a4a4a" if is_active else "#2b2b2b",
                                  relief=tk.RAISED if is_active else tk.FLAT,
                                  borderwidth=2 if is_active else 0)
            layer_frame.pack(fill=tk.X, padx=2, pady=1)

            # Visibility toggle button
            vis_text = "👁" if layer.visible else "⚫"  # Eye for visible, black circle for hidden
            vis_btn = tk.Button(layer_frame, text=vis_text, width=3,
                               command=lambda idx=actual_index: self.toggle_layer_visibility(idx),
                               bg="#4a4a4a" if layer.visible else "#2a2a2a",
                               fg="white", relief=tk.FLAT,
                               font=("Arial", 10))
            vis_btn.pack(side=tk.LEFT, padx=2)

            # Lock toggle button
            is_locked = getattr(layer, 'locked', False)
            lock_text = "🔒" if is_locked else "🔓"  # Locked/unlocked padlock
            lock_btn = tk.Button(layer_frame, text=lock_text, width=3,
                                command=lambda idx=actual_index: self.toggle_layer_lock(idx),
                                bg="#4a4a4a" if is_locked else "#2a2a2a",
                                fg="white", relief=tk.FLAT,
                                font=("Arial", 10))
            lock_btn.pack(side=tk.LEFT, padx=2)

            # Layer name
            name_label = tk.Label(layer_frame, text=layer.name,
                                 bg="#4a4a4a" if is_active else "#2b2b2b",
                                 fg="white", anchor='w')
            name_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

            # Click to select
            for widget in [layer_frame, name_label]:
                widget.bind("<Button-1>", lambda e, idx=actual_index: self.on_layer_select(idx))

    def update_canvas(self):
        """Update canvas display"""
        if not self.current_doc:
            return

        # Composite all layers
        composite = self.current_doc.get_composite()

        # Apply zoom if needed
        if self.current_doc.zoom_level != 1.0:
            new_width = int(self.current_doc.width * self.current_doc.zoom_level)
            new_height = int(self.current_doc.height * self.current_doc.zoom_level)
            composite = composite.resize((new_width, new_height), Image.NEAREST)

        # Convert to PhotoImage
        self.current_doc.photo = ImageTk.PhotoImage(composite)

        canvas = self.current_doc.canvas

        # Delete only the previous image item, not overlays
        if hasattr(self.current_doc, 'canvas_image_id') and self.current_doc.canvas_image_id:
            canvas.delete(self.current_doc.canvas_image_id)

        # Create new image and store its ID
        self.current_doc.canvas_image_id = canvas.create_image(0, 0, anchor=tk.NW, image=self.current_doc.photo, tags="image")

        # Update scroll region based on zoom
        zoomed_width = int(self.current_doc.width * self.current_doc.zoom_level)
        zoomed_height = int(self.current_doc.height * self.current_doc.zoom_level)
        canvas.config(scrollregion=(0, 0, zoomed_width, zoomed_height))

        # Ensure image is at the bottom
        canvas.tag_lower("image")

    def on_mouse_down(self, event):
        """Handle mouse down"""
        if not self.current_doc: return

        # Convert to canvas coordinates
        canvas = self.current_doc.canvas
        canvas_x = canvas.canvasx(event.x)
        canvas_y = canvas.canvasy(event.y)

        # Convert from canvas coordinates to image coordinates (account for zoom)
        zoom = self.current_doc.zoom_level
        x = int(canvas_x / zoom)
        y = int(canvas_y / zoom)

        # Clear cursor preview while drawing
        canvas.delete("cursor")

        # Save state for undo (only for drawing tools)
        if self.current_tool in ["pencil", "magic_pencil", "eraser", "fill", "line", "rectangle", "ellipse"]:
            self.current_doc._save_state()

        self.is_drawing = True
        self.last_x = x
        self.last_y = y

        if self.current_tool == "pencil":
            self.draw_point(x, y)
        elif self.current_tool == "magic_pencil":
            self.draw_magic_point(x, y)
            # Start continuous drawing
            self.start_continuous_magic_draw(x, y)
        elif self.current_tool == "eraser":
            self.erase_point(x, y)
        elif self.current_tool == "eyedropper":
            self.pick_color(x, y)
        elif self.current_tool == "fill":
            self.flood_fill(x, y)
        elif self.current_tool in ["line", "rectangle", "ellipse"]:
            # Store start point for shape tools
            self.line_start_x = x
            self.line_start_y = y
        elif self.current_tool == "hand":
            # Store start point for panning
            self.pan_start_x = event.x
            self.pan_start_y = event.y
        elif self.current_tool == "zoom":
            # Zoom in (left click) centered on cursor
            canvas = self.current_doc.canvas

            # Get cursor position in canvas coordinates
            canvas_x = canvas.canvasx(event.x)
            canvas_y = canvas.canvasy(event.y)

            # Calculate position in image space (before zoom)
            old_zoom = self.current_doc.zoom_level
            img_x = canvas_x / old_zoom
            img_y = canvas_y / old_zoom

            # Zoom in
            self.zoom_in()

            # Calculate where that image point should be in new canvas coordinates
            new_zoom = self.current_doc.zoom_level
            new_canvas_x = img_x * new_zoom
            new_canvas_y = img_y * new_zoom

            # Get scroll region size
            scroll_region = canvas.cget('scrollregion').split()
            if scroll_region:
                region_width = float(scroll_region[2])
                region_height = float(scroll_region[3])

                # Calculate desired scroll position to keep cursor over same point
                # We want: scroll_left + event.x = new_canvas_x
                desired_left = new_canvas_x - event.x
                desired_top = new_canvas_y - event.y

                # Convert to fraction for moveto
                if region_width > 0:
                    canvas.xview_moveto(desired_left / region_width)
                if region_height > 0:
                    canvas.yview_moveto(desired_top / region_height)

    def on_mouse_drag(self, event):
        """Handle mouse drag"""
        if not self.current_doc or not self.is_drawing: return

        canvas = self.current_doc.canvas
        canvas_x = canvas.canvasx(event.x)
        canvas_y = canvas.canvasy(event.y)

        # Convert from canvas coordinates to image coordinates (account for zoom)
        zoom = self.current_doc.zoom_level
        x = int(canvas_x / zoom)
        y = int(canvas_y / zoom)

        if self.current_tool == "pencil":
            if self.last_x is not None:
                self.draw_line(self.last_x, self.last_y, x, y)
            self.last_x = x
            self.last_y = y
        elif self.current_tool == "magic_pencil":
            if self.last_x is not None:
                self.draw_magic_line(self.last_x, self.last_y, x, y)
            self.last_x = x
            self.last_y = y
            # Update position for continuous drawing
            self.magic_pencil_draw_x = x
            self.magic_pencil_draw_y = y
        elif self.current_tool == "eraser":
            if self.last_x is not None:
                self.erase_line(self.last_x, self.last_y, x, y)
            self.last_x = x
            self.last_y = y
        elif self.current_tool in ["line", "rectangle", "ellipse"]:
            # For shape tools, show preview while dragging
            self.update_shape_preview(x, y)
        elif self.current_tool == "hand":
            # Pan the canvas
            if hasattr(self, 'pan_start_x'):
                dx = event.x - self.pan_start_x
                dy = event.y - self.pan_start_y

                # Get current scroll position
                xview = canvas.xview()
                yview = canvas.yview()

                # Get scroll region
                scroll_region = canvas.cget('scrollregion').split()
                if scroll_region:
                    region_width = float(scroll_region[2])
                    region_height = float(scroll_region[3])

                    # Calculate movement as fraction of total size
                    if region_width > 0:
                        x_fraction = -dx / region_width
                        new_x = xview[0] + x_fraction
                        canvas.xview_moveto(max(0, min(1, new_x)))

                    if region_height > 0:
                        y_fraction = -dy / region_height
                        new_y = yview[0] + y_fraction
                        canvas.yview_moveto(max(0, min(1, new_y)))

                self.pan_start_x = event.x
                self.pan_start_y = event.y

    def on_mouse_up(self, event):
        """Handle mouse up"""
        if not self.current_doc: return

        canvas = self.current_doc.canvas
        canvas_x = canvas.canvasx(event.x)
        canvas_y = canvas.canvasy(event.y)

        # Convert from canvas coordinates to image coordinates (account for zoom)
        zoom = self.current_doc.zoom_level
        x = int(canvas_x / zoom)
        y = int(canvas_y / zoom)

        # Finalize shape tools
        if self.is_drawing and self.current_tool == "line":
            if hasattr(self, 'line_start_x'):
                canvas.delete("preview")  # Clear preview
                self.draw_line(self.line_start_x, self.line_start_y, x, y)
                delattr(self, 'line_start_x')
                delattr(self, 'line_start_y')
        elif self.is_drawing and self.current_tool == "rectangle":
            if hasattr(self, 'line_start_x'):
                canvas.delete("preview")  # Clear preview
                self.draw_rectangle(self.line_start_x, self.line_start_y, x, y)
                delattr(self, 'line_start_x')
                delattr(self, 'line_start_y')
        elif self.is_drawing and self.current_tool == "ellipse":
            if hasattr(self, 'line_start_x'):
                canvas.delete("preview")  # Clear preview
                self.draw_ellipse_shape(self.line_start_x, self.line_start_y, x, y)
                delattr(self, 'line_start_x')
                delattr(self, 'line_start_y')

        self.is_drawing = False
        self.last_x = None
        self.last_y = None
        # Reset magic pencil tracking for next stroke
        self.last_drawn_x = None
        self.last_drawn_y = None

        # Stop continuous magic pencil drawing
        self.stop_continuous_magic_draw()

    def on_right_click(self, event):
        """Handle right click (secondary color or zoom out)"""
        if self.current_tool == "zoom":
            # Right click on zoom tool = zoom out centered on cursor
            canvas = self.current_doc.canvas

            # Get cursor position in canvas coordinates
            canvas_x = canvas.canvasx(event.x)
            canvas_y = canvas.canvasy(event.y)

            # Calculate position in image space (before zoom)
            old_zoom = self.current_doc.zoom_level
            img_x = canvas_x / old_zoom
            img_y = canvas_y / old_zoom

            # Zoom out
            self.zoom_out()

            # Calculate where that image point should be in new canvas coordinates
            new_zoom = self.current_doc.zoom_level
            new_canvas_x = img_x * new_zoom
            new_canvas_y = img_y * new_zoom

            # Get scroll region size
            scroll_region = canvas.cget('scrollregion').split()
            if scroll_region:
                region_width = float(scroll_region[2])
                region_height = float(scroll_region[3])

                # Calculate desired scroll position to keep cursor over same point
                desired_left = new_canvas_x - event.x
                desired_top = new_canvas_y - event.y

                # Convert to fraction for moveto
                if region_width > 0:
                    canvas.xview_moveto(desired_left / region_width)
                if region_height > 0:
                    canvas.yview_moveto(desired_top / region_height)
        else:
            # Swap colors temporarily for other tools
            temp = self.current_color
            self.current_color = self.secondary_color
            self.on_mouse_down(event)
            self.current_color = temp

    def on_mouse_wheel(self, event):
        """Handle mouse wheel for zoom (always available regardless of tool)"""
        if not self.current_doc:
            return

        canvas = self.current_doc.canvas

        # Get cursor position in canvas coordinates
        canvas_x = canvas.canvasx(event.x)
        canvas_y = canvas.canvasy(event.y)

        # Calculate position in image space (before zoom)
        old_zoom = self.current_doc.zoom_level

        # Check if coordinates are within bounds
        if old_zoom == 0:
            return

        img_x = canvas_x / old_zoom
        img_y = canvas_y / old_zoom

        # Determine zoom direction
        # Windows/Mac: event.delta > 0 means scroll up (zoom in)
        # Linux: event.num == 4 means scroll up (zoom in), 5 means scroll down (zoom out)
        if hasattr(event, 'delta'):
            # Windows/Mac
            zoom_in = event.delta > 0
        else:
            # Linux
            zoom_in = event.num == 4

        # Zoom in or out
        if zoom_in:
            self.current_doc.zoom_level = min(self.current_doc.zoom_level * 1.2, 16.0)
        else:
            self.current_doc.zoom_level = max(self.current_doc.zoom_level / 1.2, 0.1)

        # Update canvas
        self.update_canvas()
        self.status_bar.config(text=f"Zoom: {int(self.current_doc.zoom_level * 100)}%")

        # Calculate where that image point should be in new canvas coordinates
        new_zoom = self.current_doc.zoom_level
        new_canvas_x = img_x * new_zoom
        new_canvas_y = img_y * new_zoom

        # Get scroll region size
        scroll_region = canvas.cget('scrollregion').split()
        if scroll_region:
            region_width = float(scroll_region[2])
            region_height = float(scroll_region[3])

            # Calculate desired scroll position to keep cursor over same point
            desired_left = new_canvas_x - event.x
            desired_top = new_canvas_y - event.y

            # Convert to fraction for moveto
            if region_width > 0:
                canvas.xview_moveto(max(0, desired_left / region_width))
            if region_height > 0:
                canvas.yview_moveto(max(0, desired_top / region_height))

    def on_mouse_move(self, event):
        """Handle mouse move (update cursor position and draw cursor ghost)"""
        if not self.current_doc:
            return

        canvas = self.current_doc.canvas
        canvas_x = canvas.canvasx(event.x)
        canvas_y = canvas.canvasy(event.y)

        # Convert from canvas coordinates to image coordinates (account for zoom)
        zoom = self.current_doc.zoom_level
        img_x = int(canvas_x / zoom)
        img_y = int(canvas_y / zoom)

        tool_name = self.current_tool.replace('_', ' ').title()
        self.status_bar.config(text=f"X: {img_x}, Y: {img_y} | Tool: {tool_name}")

        # Draw cursor preview for certain tools
        # Note: cursor graphics are drawn in canvas coordinates, so scale by zoom
        canvas.delete("cursor")

        if self.current_tool == "eraser":
            # Show eraser size circle - match actual eraser size, scaled by zoom
            r = max(self.brush_size // 2, 3) * zoom  # Match erase_point() radius, scaled
            oval_id = canvas.create_oval(canvas_x - r, canvas_y - r, canvas_x + r, canvas_y + r,
                             outline="red", width=2, tags="cursor")
            canvas.tag_raise("cursor")
            # Also draw a crosshair at center
            canvas.create_line(canvas_x - 3, canvas_y, canvas_x + 3, canvas_y, fill="red", width=1, tags="cursor")
            canvas.create_line(canvas_x, canvas_y - 3, canvas_x, canvas_y + 3, fill="red", width=1, tags="cursor")

        elif self.current_tool == "magic_pencil":
            # Show search radius circle (cyan), scaled by zoom
            r = self.magic_pencil_radius * zoom
            canvas.create_oval(canvas_x - r, canvas_y - r, canvas_x + r, canvas_y + r,
                             outline="cyan", width=3, tags="cursor")
            # Also show brush size (green), scaled by zoom
            br = max(self.brush_size * 2, 5) * zoom
            canvas.create_oval(canvas_x - br, canvas_y - br, canvas_x + br, canvas_y + br,
                             outline="lime", width=3, tags="cursor")
            canvas.tag_raise("cursor")
            # Crosshair at center
            canvas.create_line(canvas_x - 3, canvas_y, canvas_x + 3, canvas_y, fill="white", width=1, tags="cursor")
            canvas.create_line(canvas_x, canvas_y - 3, canvas_x, canvas_y + 3, fill="white", width=1, tags="cursor")

    def on_mouse_leave(self, event):
        """Handle mouse leaving canvas"""
        if self.current_doc:
            self.current_doc.canvas.delete("cursor")

    # Drawing functions
    def draw_point(self, x, y):
        """Draw a point"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return  # Don't draw on locked layers

        # For single pixel brush, use putpixel for precision
        if self.brush_size == 1:
            if 0 <= x < layer.image.width and 0 <= y < layer.image.height:
                layer.image.putpixel((x, y), self.current_color)
        else:
            draw = ImageDraw.Draw(layer.image)
            r = self.brush_size // 2
            draw.ellipse([x-r, y-r, x+r, y+r], fill=self.current_color)

        self.update_canvas()

    def draw_line(self, x1, y1, x2, y2):
        """Draw a line"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return  # Don't draw on locked layers
        draw = ImageDraw.Draw(layer.image)
        draw.line([x1, y1, x2, y2], fill=self.current_color, width=self.brush_size)
        self.update_canvas()

    def draw_magic_point(self, x, y, update_display=True):
        """Draw with magic pencil - submit async request to worker thread"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return x, y, False  # Don't draw on locked layers

        # Get composite of layers below to find dark pixels in reference images
        reference_composite = self.current_doc.get_composite_below_active()

        # Create unique request ID
        self.magic_request_id += 1
        request_id = self.magic_request_id

        # Submit async request to worker thread (non-blocking)
        try:
            self.magic_worker.request_queue.put_nowait({
                'id': request_id,
                'mode': self.magic_pencil_mode,
                'reference_image': reference_composite.copy(),  # Copy for thread safety
                'current_layer_image': layer.image.copy(),  # Copy for thread safety
                'x': x,
                'y': y,
                'radius': self.magic_pencil_radius,
                'threshold': self.magic_pencil_threshold,
                'current_color': self.current_color,
                'last_drawn_x': self.last_drawn_x,
                'last_drawn_y': self.last_drawn_y
            })

            # Track pending request
            self.pending_magic_results[request_id] = {
                'layer': layer,
                'needs_update': False
            }

        except queue.Full:
            # Queue full - skip this request to keep UI responsive
            pass

        # Return immediately - result will be processed in poll_magic_results
        return x, y, True  # Assume success for smooth drawing

    def draw_magic_line(self, x1, y1, x2, y2):
        """Draw line with magic pencil - interpolate points for smooth drawing"""
        # Calculate distance between points
        distance = math.sqrt((x2 - x1)**2 + (y2 - y1)**2)

        # If distance is small, just draw one point
        if distance < 3:
            snap_x, snap_y, found = self.draw_magic_point(x2, y2, update_display=True)
            if found:
                self.last_x = snap_x
                self.last_y = snap_y
            return

        # Interpolate points along the line for smoother drawing
        # Use fewer points for better performance (every 3-4 pixels)
        num_points = max(int(distance / 3), 1)

        any_drawn = False
        for i in range(num_points + 1):
            t = i / num_points
            interp_x = int(x1 + (x2 - x1) * t)
            interp_y = int(y1 + (y2 - y1) * t)

            snap_x, snap_y, found = self.draw_magic_point(interp_x, interp_y, update_display=False)
            if found:
                self.last_x = snap_x
                self.last_y = snap_y
                any_drawn = True

        # Update canvas once after all points are drawn
        if any_drawn:
            self.update_canvas()

    def find_darkest_pixel(self, image, x, y, radius):
        """Find darkest pixel within radius. Returns (x, y, found) where found indicates if a dark pixel was detected."""
        pixels = image.load()
        darkest_value = 255
        darkest_x, darkest_y = x, y
        dark_threshold = self.magic_pencil_threshold  # Only consider pixels darker than this (0=black, 255=white)

        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                check_x = x + dx
                check_y = y + dy

                # Check bounds
                if 0 <= check_x < image.width and 0 <= check_y < image.height:
                    # Check circular distance
                    distance = math.sqrt(dx*dx + dy*dy)
                    if distance <= radius:
                        pixel = pixels[check_x, check_y]
                        # Calculate brightness
                        brightness = (pixel[0] + pixel[1] + pixel[2]) / 3
                        if brightness < darkest_value:
                            darkest_value = brightness
                            darkest_x = check_x
                            darkest_y = check_y

        # Only return the position if we found a pixel darker than threshold
        found_dark_pixel = darkest_value < dark_threshold
        return darkest_x, darkest_y, found_dark_pixel

    def find_directional_pixel(self, reference_image, current_layer, x, y, radius):
        """
        Find best pixel using directional scoring (Option B).
        Considers: darkness, direction of movement, distance from path, and already-drawn pixels.
        Returns (x, y, found)
        """
        pixels = reference_image.load()
        layer_pixels = current_layer.image.load()

        best_score = -999999
        best_x, best_y = x, y
        dark_threshold = self.magic_pencil_threshold

        # Calculate movement direction if we have previous position
        movement_dx = 0
        movement_dy = 0
        has_movement = False

        if self.last_drawn_x is not None and self.last_drawn_y is not None:
            movement_dx = x - self.last_drawn_x
            movement_dy = y - self.last_drawn_y
            movement_length = math.sqrt(movement_dx**2 + movement_dy**2)
            if movement_length > 0:
                movement_dx /= movement_length
                movement_dy /= movement_length
                has_movement = True

        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                check_x = x + dx
                check_y = y + dy

                # Check bounds
                if not (0 <= check_x < reference_image.width and 0 <= check_y < reference_image.height):
                    continue

                # Check circular distance
                distance = math.sqrt(dx*dx + dy*dy)
                if distance > radius:
                    continue

                # Get pixel brightness
                pixel = pixels[check_x, check_y]
                brightness = (pixel[0] + pixel[1] + pixel[2]) / 3

                # Skip if too bright (not part of a line)
                if brightness >= dark_threshold:
                    continue

                # Start scoring
                score = 0

                # Darkness component (darker = better, 0-255 range)
                darkness = 255 - brightness
                score += darkness * 1.0

                # Direction component - favor pixels in movement direction
                if has_movement and (self.last_drawn_x != check_x or self.last_drawn_y != check_y):
                    pixel_dx = check_x - self.last_drawn_x
                    pixel_dy = check_y - self.last_drawn_y
                    pixel_length = math.sqrt(pixel_dx**2 + pixel_dy**2)

                    if pixel_length > 0:
                        pixel_dx /= pixel_length
                        pixel_dy /= pixel_length

                        # Dot product: 1.0 = same direction, -1.0 = opposite, 0 = perpendicular
                        dot = movement_dx * pixel_dx + movement_dy * pixel_dy

                        # Skip pixels behind us
                        if dot < -0.3:
                            continue

                        # Reward forward pixels
                        score += dot * 100

                # Check if already drawn on current layer
                layer_pixel = layer_pixels[check_x, check_y]
                if layer_pixel == self.current_color:
                    score -= 500  # Heavy penalty for already drawn pixels

                # Distance from cursor (prefer closer pixels)
                dist_from_cursor = math.sqrt(dx**2 + dy**2)
                score -= dist_from_cursor * 2.0

                if score > best_score:
                    best_score = score
                    best_x = check_x
                    best_y = check_y

        # Only return success if we found something dark enough
        found = best_score > -999999
        return best_x, best_y, found

    def find_connected_pixel(self, reference_image, current_layer, x, y, radius):
        """
        Find best pixel using connected pixel following (Option C).
        Follows dark pixels connected to the last drawn position.
        Returns (x, y, found)
        """
        pixels = reference_image.load()
        layer_pixels = current_layer.image.load()
        dark_threshold = self.magic_pencil_threshold

        # If no previous position, fall back to finding darkest nearby pixel
        if self.last_drawn_x is None or self.last_drawn_y is None:
            return self.find_darkest_pixel(reference_image, x, y, radius)

        # Use deque for faster BFS operations
        from collections import deque

        # BFS to find connected dark pixels starting from last drawn position
        visited = set()
        queue = deque([(self.last_drawn_x, self.last_drawn_y, 0)])  # (x, y, distance)
        best_x, best_y = x, y
        best_distance = 999999
        found = False
        max_iterations = 200  # Limit iterations for performance

        iterations = 0
        while queue and iterations < max_iterations:
            iterations += 1
            px, py, dist = queue.popleft()

            if (px, py) in visited:
                continue
            visited.add((px, py))

            # Check if this pixel is dark enough
            if 0 <= px < reference_image.width and 0 <= py < reference_image.height:
                pixel = pixels[px, py]
                brightness = (pixel[0] + pixel[1] + pixel[2]) / 3

                if brightness < dark_threshold:
                    # Calculate distance to cursor
                    cursor_dist = math.sqrt((px - x)**2 + (py - y)**2)

                    # Check if within radius
                    if cursor_dist <= radius:
                        # Check if not already drawn
                        layer_pixel = layer_pixels[px, py]
                        is_already_drawn = (layer_pixel == self.current_color)

                        # Prefer undrawn pixels closer to cursor
                        if not is_already_drawn:
                            if cursor_dist < best_distance:
                                best_distance = cursor_dist
                                best_x = px
                                best_y = py
                                found = True
                                # Early exit if we found something very close
                                if cursor_dist < 3:
                                    return best_x, best_y, found

                    # Add neighbors to queue if not too far from start
                    if dist < radius:
                        for ndx, ndy in [(-1,0), (1,0), (0,-1), (0,1), (-1,-1), (-1,1), (1,-1), (1,1)]:
                            nx, ny = px + ndx, py + ndy
                            if (nx, ny) not in visited:
                                queue.append((nx, ny, dist + 1))

        return best_x, best_y, found

    def erase_point(self, x, y):
        """Erase a point"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return  # Don't erase on locked layers

        # For single pixel brush, use putpixel for precision
        if self.brush_size == 1:
            if 0 <= x < layer.image.width and 0 <= y < layer.image.height:
                layer.image.putpixel((x, y), (255, 255, 255, 0))
        else:
            draw = ImageDraw.Draw(layer.image)
            r = self.brush_size // 2
            draw.ellipse([x-r, y-r, x+r, y+r], fill=(255, 255, 255, 0))

        self.update_canvas()

    def erase_line(self, x1, y1, x2, y2):
        """Erase a line"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return  # Don't erase on locked layers
        draw = ImageDraw.Draw(layer.image)
        draw.line([x1, y1, x2, y2], fill=(255, 255, 255, 0), width=self.brush_size)
        self.update_canvas()

    def pick_color(self, x, y):
        """Pick color from canvas"""
        composite = self.current_doc.get_composite()
        if 0 <= x < composite.width and 0 <= y < composite.height:
            pixel = composite.getpixel((x, y))
            self.current_color = pixel
            # Update color button
            color_hex = f"#{pixel[0]:02x}{pixel[1]:02x}{pixel[2]:02x}"
            self.primary_color_btn.config(bg=color_hex)

    def flood_fill(self, x, y):
        """Flood fill at position using worker thread"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return  # Don't fill on locked layers

        # Check bounds
        if not (0 <= x < layer.image.width and 0 <= y < layer.image.height):
            return

        # Save state for undo
        self.current_doc._save_state()

        # Submit fill task
        self.set_status("Filling...")

        def on_fill_complete(success, data):
            if success:
                # Update layer with filled image
                layer.image = data['image']
                self.update_canvas()
                self.set_status("Ready")
            else:
                messagebox.showerror("Fill Error", f"Failed to fill: {data.get('error', 'Unknown error')}")
                self.set_status("Ready")

        self.submit_task('FILL', {
            'image': layer.image.copy(),
            'x': x,
            'y': y,
            'color': self.current_color
        }, callback=on_fill_complete)

    def draw_rectangle(self, x1, y1, x2, y2):
        """Draw a rectangle"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return  # Don't draw on locked layers
        # Normalize coordinates to work in any drag direction
        left = min(x1, x2)
        top = min(y1, y2)
        right = max(x1, x2)
        bottom = max(y1, y2)
        draw = ImageDraw.Draw(layer.image)
        draw.rectangle([left, top, right, bottom], outline=self.current_color, width=self.brush_size)
        self.update_canvas()

    def draw_ellipse_shape(self, x1, y1, x2, y2):
        """Draw an ellipse"""
        layer = self.current_doc.get_active_layer()
        if getattr(layer, 'locked', False):
            return  # Don't draw on locked layers
        # Normalize coordinates to work in any drag direction
        left = min(x1, x2)
        top = min(y1, y2)
        right = max(x1, x2)
        bottom = max(y1, y2)
        draw = ImageDraw.Draw(layer.image)
        draw.ellipse([left, top, right, bottom], outline=self.current_color, width=self.brush_size)
        self.update_canvas()

    def update_shape_preview(self, x, y):
        """Update preview for shape tools"""
        if not self.current_doc or not hasattr(self, 'line_start_x'):
            return

        canvas = self.current_doc.canvas
        zoom = self.current_doc.zoom_level

        # Remove old preview
        canvas.delete("preview")

        # Convert image coordinates to canvas coordinates for preview drawing
        canvas_x1 = self.line_start_x * zoom
        canvas_y1 = self.line_start_y * zoom
        canvas_x2 = x * zoom
        canvas_y2 = y * zoom

        # Convert color to hex
        color_hex = f"#{self.current_color[0]:02x}{self.current_color[1]:02x}{self.current_color[2]:02x}"

        # Draw preview based on tool (scaled brush size)
        scaled_brush = max(1, int(self.brush_size * zoom))

        if self.current_tool == "line":
            canvas.create_line(canvas_x1, canvas_y1, canvas_x2, canvas_y2,
                             fill=color_hex, width=scaled_brush,
                             dash=(4, 4), tags="preview")

        elif self.current_tool == "rectangle":
            canvas.create_rectangle(canvas_x1, canvas_y1, canvas_x2, canvas_y2,
                                   outline=color_hex, width=scaled_brush,
                                   dash=(4, 4), tags="preview")

        elif self.current_tool == "ellipse":
            canvas.create_oval(canvas_x1, canvas_y1, canvas_x2, canvas_y2,
                              outline=color_hex, width=scaled_brush,
                              dash=(4, 4), tags="preview")


class Document:
    """Represents a document with layers"""
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.layers = [Layer("Background", width, height)]
        self.active_layer_index = 0
        self.filepath = None
        self.canvas = None
        self.tab_frame = None
        self.photo = None
        self.zoom_level = 1.0  # 1.0 = 100%

        # Undo/Redo system
        self.history = []
        self.history_index = -1
        self.max_history = 50  # Limit history to prevent memory issues
        self._save_state()  # Save initial state

    def add_layer(self, name):
        """Add a new layer"""
        layer = Layer(name, self.width, self.height)
        self.layers.append(layer)
        self.active_layer_index = len(self.layers) - 1

    def remove_layer(self, index):
        """Remove a layer"""
        if len(self.layers) > 1:
            del self.layers[index]
            if self.active_layer_index >= len(self.layers):
                self.active_layer_index = len(self.layers) - 1

    def get_active_layer(self):
        """Get the active layer"""
        return self.layers[self.active_layer_index]

    def get_composite(self):
        """Composite all visible layers"""
        composite = Image.new("RGBA", (self.width, self.height), (255, 255, 255, 255))
        for layer in self.layers:
            if layer.visible:
                composite = Image.alpha_composite(composite, layer.image)
        return composite

    def get_composite_below_active(self):
        """Composite all visible layers below the active layer (for Magic Pencil tracing)"""
        composite = Image.new("RGBA", (self.width, self.height), (255, 255, 255, 255))
        # Only composite layers below the active layer
        for i, layer in enumerate(self.layers):
            if i < self.active_layer_index and layer.visible:
                composite = Image.alpha_composite(composite, layer.image)
        return composite

    def _save_state(self):
        """Save current state for undo/redo"""
        # Remove any states after current index (when doing new action after undo)
        self.history = self.history[:self.history_index + 1]

        # Create deep copy of all layer images
        state = []
        for layer in self.layers:
            state.append({
                'name': layer.name,
                'image': layer.image.copy(),
                'visible': layer.visible,
                'locked': getattr(layer, 'locked', False)
            })

        self.history.append(state)
        self.history_index += 1

        # Limit history size
        if len(self.history) > self.max_history:
            self.history.pop(0)
            self.history_index -= 1

    def can_undo(self):
        """Check if undo is available"""
        return self.history_index > 0

    def can_redo(self):
        """Check if redo is available"""
        return self.history_index < len(self.history) - 1

    def undo(self):
        """Undo last action"""
        if self.can_undo():
            self.history_index -= 1
            self._restore_state()
            return True
        return False

    def redo(self):
        """Redo last undone action"""
        if self.can_redo():
            self.history_index += 1
            self._restore_state()
            return True
        return False

    def _restore_state(self):
        """Restore state from history"""
        if 0 <= self.history_index < len(self.history):
            state = self.history[self.history_index]

            # Restore layers
            self.layers = []
            for layer_data in state:
                layer = Layer(layer_data['name'], self.width, self.height)
                layer.image = layer_data['image'].copy()
                layer.visible = layer_data['visible']
                layer.locked = layer_data['locked']
                self.layers.append(layer)

            # Ensure active layer is valid
            if self.active_layer_index >= len(self.layers):
                self.active_layer_index = len(self.layers) - 1

    def save(self, filepath):
        """Save document"""
        data = {
            "width": self.width,
            "height": self.height,
            "layers": []
        }

        # Save each layer as PNG
        base_path = os.path.splitext(filepath)[0]
        for i, layer in enumerate(self.layers):
            layer_path = f"{base_path}_layer{i}.png"
            layer.image.save(layer_path)
            data["layers"].append({
                "name": layer.name,
                "visible": layer.visible,
                "file": os.path.basename(layer_path)
            })

        # Save metadata
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)

        self.filepath = filepath

    @staticmethod
    def load(filepath):
        """Load document"""
        with open(filepath, 'r') as f:
            data = json.load(f)

        doc = Document(data["width"], data["height"])
        doc.layers = []

        base_dir = os.path.dirname(filepath)
        for layer_data in data["layers"]:
            layer_path = os.path.join(base_dir, layer_data["file"])
            layer = Layer(layer_data["name"], data["width"], data["height"])
            layer.image = Image.open(layer_path).convert("RGBA")
            layer.visible = layer_data["visible"]
            doc.layers.append(layer)

        doc.filepath = filepath

        # Reset history with loaded state
        doc.history = []
        doc.history_index = -1
        doc._save_state()

        return doc

    def export(self, filepath):
        """Export as single image"""
        composite = self.get_composite()
        composite.save(filepath)


class Layer:
    """Represents a single layer"""
    def __init__(self, name, width, height):
        self.name = name
        self.image = Image.new("RGBA", (width, height), (255, 255, 255, 0))
        self.visible = True
        self.locked = False

    def clear(self):
        """Clear layer"""
        self.image = Image.new("RGBA", self.image.size, (255, 255, 255, 0))


if __name__ == "__main__":
    root = tk.Tk()
    app = PixelStudio(root)

    # Cleanup on exit
    def on_closing():
        app.magic_worker.stop()
        app.worker.stop()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()
