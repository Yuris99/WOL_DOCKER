"""Local action editor. No action is executed here.

Same visual language as the web screen: task pieces as tiles (icon + name), an editor panel for the
chosen piece (name, kind, path, icon, icon colour), and one save for the whole list."""
import ctypes
import json
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from task_icons import COLORS, ICONS, KIND_DEFAULT, render

KINDS = (("program", "프로그램"), ("folder", "폴더"), ("script", "스크립트"))
UI = {"bg": "#f2f4f7", "surface": "#ffffff", "surface2": "#eceef1", "line": "#e3e5e9", "line_strong": "#c9ccd2",
      "ink": "#0a0a0a", "ink_hover": "#2b2d31", "muted": "#5f636a", "pill": "#e4e6ea", "pill_hover": "#d8dbe0",
      "negative": "#c4242a", "positive": "#2e7d32"}
FONT = "Malgun Gothic"
MAX_ACTIONS = 50


def _rounded(canvas, x1, y1, x2, y2, r, **options):
    points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(points, smooth=True, **options)


def _button(parent, text, command, primary=False, **options):
    bg, hover, fg = (UI["ink"], UI["ink_hover"], "#ffffff") if primary else (UI["pill"], UI["pill_hover"], UI["ink"])
    button = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=hover, activeforeground=fg,
                       relief="flat", bd=0, padx=16, pady=7, cursor="hand2", font=(FONT, 10, "bold" if primary else "normal"), **options)
    button.bind("<Enter>", lambda e: button.configure(bg=hover))
    button.bind("<Leave>", lambda e: button.configure(bg=bg))
    return button


def configure(config_path):
    from client import load_config, write_json
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    config_path = Path(config_path)
    config = load_config(config_path)
    actions = [dict(action) for action in config["actions"]]
    state = {"index": 0 if actions else None, "dirty": False}

    root = tk.Tk()
    root.title("PC 시작 작업 · 작업 조각")
    scale = root.winfo_fpixels("1i") / 96
    px = lambda value: int(round(value * scale))
    root.geometry("%dx%d" % (px(900), px(660)))
    root.minsize(px(720), px(620))
    root.configure(bg=UI["bg"])

    # Header
    header = tk.Frame(root, bg=UI["bg"])
    header.pack(fill="x", padx=px(24), pady=(px(20), px(12)))
    tk.Label(header, text="작업 조각", bg=UI["bg"], fg=UI["ink"], font=(FONT, 16, "bold")).pack(anchor="w")
    tk.Label(header, text="휴대폰에서 골라 담을 작업입니다. 저장한 뒤 에이전트를 다시 시작하면 휴대폰 목록에 반영됩니다.",
             bg=UI["bg"], fg=UI["muted"], font=(FONT, 10)).pack(anchor="w", pady=(px(2), 0))

    # Footer
    footer = tk.Frame(root, bg=UI["bg"])
    footer.pack(side="bottom", fill="x", padx=px(24), pady=(px(8), px(18)))
    status = tk.Label(footer, text="", bg=UI["bg"], fg=UI["muted"], font=(FONT, 10), anchor="w")
    status.pack(side="left", fill="x", expand=True)

    body = tk.Frame(root, bg=UI["bg"])
    body.pack(fill="both", expand=True, padx=px(24))

    # Editor panel (right)
    panel = tk.Frame(body, bg=UI["surface"], highlightthickness=1, highlightbackground=UI["line"], width=px(330))
    panel.pack(side="right", fill="y", padx=(px(16), 0))
    panel.pack_propagate(False)
    inner = tk.Frame(panel, bg=UI["surface"])
    inner.pack(fill="both", expand=True, padx=px(18), pady=px(16))

    def caption(text, top=12):
        tk.Label(inner, text=text, bg=UI["surface"], fg=UI["muted"], font=(FONT, 9)).pack(anchor="w", pady=(px(top), px(4)))

    caption("이름", top=0)
    name_var = tk.StringVar()
    name_entry = tk.Entry(inner, textvariable=name_var, font=(FONT, 11), relief="flat", bg=UI["surface"], fg=UI["ink"],
                          highlightthickness=1, highlightbackground=UI["line_strong"], highlightcolor=UI["ink"], insertbackground=UI["ink"])
    name_entry.pack(fill="x", ipady=px(5))

    caption("종류")
    kind_row = tk.Frame(inner, bg=UI["surface"])
    kind_row.pack(fill="x")
    kind_buttons = {}
    for kind, text in KINDS:
        button = tk.Label(kind_row, text=text, font=(FONT, 10), padx=px(10), pady=px(5), cursor="hand2")
        button.pack(side="left", padx=(0, px(6)))
        button.bind("<Button-1>", lambda e, k=kind: set_kind(k))
        kind_buttons[kind] = button

    caption("경로")
    path_row = tk.Frame(inner, bg=UI["surface"])
    path_row.pack(fill="x")
    path_label = tk.Label(path_row, text="", bg=UI["surface"], fg=UI["ink"], font=(FONT, 9), anchor="w", justify="left", wraplength=px(200))
    path_label.pack(side="left", fill="x", expand=True)
    _button(path_row, "찾아보기", lambda: browse()).pack(side="right")

    caption("아이콘")
    icon_grid = tk.Frame(inner, bg=UI["surface"])
    icon_grid.pack(anchor="w")
    icon_cells = {}
    cell = px(34)
    for n, icon in enumerate(ICONS):
        canvas = tk.Canvas(icon_grid, width=cell, height=cell, bg=UI["surface"], highlightthickness=0, cursor="hand2")
        canvas.grid(row=n // 8, column=n % 8, padx=(0, px(3)), pady=(0, px(3)))
        canvas.bind("<Button-1>", lambda e, i=icon: set_field("icon", i))
        icon_cells[icon] = canvas

    caption("아이콘 색")
    color_row = tk.Frame(inner, bg=UI["surface"])
    color_row.pack(anchor="w")
    color_cells = {}
    for color in ("",) + tuple(COLORS):
        canvas = tk.Canvas(color_row, width=px(30), height=px(30), bg=UI["surface"], highlightthickness=0, cursor="hand2")
        canvas.pack(side="left", padx=(0, px(6)))
        canvas.bind("<Button-1>", lambda e, c=color: set_field("color", c))
        color_cells[color] = canvas

    remove_button = tk.Label(inner, text="이 작업 삭제", bg=UI["surface"], fg=UI["negative"], font=(FONT, 10), cursor="hand2")
    remove_button.pack(side="bottom", anchor="w")
    remove_button.bind("<Button-1>", lambda e: remove())
    empty_note = tk.Label(panel, text="왼쪽에서 작업을 고르거나\n새 작업을 추가하세요.", bg=UI["surface"], fg=UI["muted"], font=(FONT, 10))

    # Tile grid (left)
    grid_frame = tk.Frame(body, bg=UI["bg"])
    grid_frame.pack(side="left", fill="both", expand=True)
    tiles = tk.Canvas(grid_frame, bg=UI["bg"], highlightthickness=0, takefocus=1)
    scroll = tk.Scrollbar(grid_frame, orient="vertical", command=tiles.yview)
    tiles.configure(yscrollcommand=scroll.set)
    tiles.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    layout = {"columns": 3, "w": px(150), "h": px(96), "gap": px(10)}

    def icon_of(action):
        return action.get("icon") if action.get("icon") in ICONS else KIND_DEFAULT.get(action["kind"], "window")

    def tone(action, on_ink=False):
        color = COLORS.get(action.get("color"))
        return (color[2] if on_ink else color[1]) if color else ("#ffffff" if on_ink else UI["muted"])

    def draw_tiles():
        tiles.delete("all")
        width = max(tiles.winfo_width(), px(300))
        columns = max(2, (width + layout["gap"]) // (px(140) + layout["gap"]))
        w = (width - layout["gap"] * (columns - 1) - px(2)) // columns
        h, gap = layout["h"], layout["gap"]
        layout.update(columns=columns, w=w)
        for n, action in enumerate(actions + [None]):
            if action is None and len(actions) >= MAX_ACTIONS:
                break
            x, y = px(1) + (n % columns) * (w + gap), px(1) + (n // columns) * (h + gap)
            tag = "tile-%d" % n
            if action is None:
                _rounded(tiles, x, y, x + w, y + h, px(8), fill=UI["bg"], outline=UI["line_strong"], dash=(4, 3), tags=tag)
                tiles.create_text(x + w // 2, y + h // 2, text="+  작업 추가", fill=UI["muted"], font=(FONT, 10), tags=tag)
                tiles.tag_bind(tag, "<Button-1>", lambda e: add())
                continue
            chosen = n == state["index"]
            _rounded(tiles, x, y, x + w, y + h, px(8), fill=UI["surface"], outline=UI["ink"] if chosen else UI["line"],
                     width=px(2) if chosen else 1, tags=tag)
            image = render(root, icon_of(action), px(22), tone(action), UI["surface"])
            tiles.create_image(x + px(12), y + px(12), image=image, anchor="nw", tags=tag)
            label = action["label"].strip() or "새 작업"
            tiles.create_text(x + px(12), y + h - px(12), text=label, anchor="sw", width=w - px(24), font=(FONT, 10, "bold"),
                              fill=UI["ink"] if action["label"].strip() else UI["muted"], tags=tag)
            if not action.get("path"):
                tiles.create_text(x + w - px(10), y + px(12), text="경로 없음", anchor="ne", font=(FONT, 8), fill=UI["negative"], tags=tag)
            tiles.tag_bind(tag, "<Button-1>", lambda e, i=n: select(i))
        rows = (len(actions) + (1 if len(actions) < MAX_ACTIONS else 0) + columns - 1) // columns
        tiles.configure(scrollregion=(0, 0, width, rows * (h + gap)))

    def draw_editor():
        index = state["index"]
        if index is None:
            inner.pack_forget()
            empty_note.place(relx=0.5, rely=0.45, anchor="center")
            return
        empty_note.place_forget()
        inner.pack(fill="both", expand=True, padx=px(18), pady=px(16))
        action = actions[index]
        if name_var.get() != action["label"]:
            name_var.set(action["label"])
        for kind, button in kind_buttons.items():
            on = kind == action["kind"]
            button.configure(bg=UI["ink"] if on else UI["pill"], fg="#ffffff" if on else UI["ink"])
        path = action.get("path", "")
        shown = path if len(path) <= 26 else "…" + path[-25:]
        path_label.configure(text=shown or "아직 고르지 않았습니다", fg=UI["ink"] if path else UI["negative"])
        current = icon_of(action)
        for icon, canvas in icon_cells.items():
            on = icon == current
            canvas.delete("all")
            _rounded(canvas, 1, 1, cell - 1, cell - 1, px(6), fill=UI["ink"] if on else UI["surface2"], outline="")
            canvas.create_image(cell // 2, cell // 2, image=render(root, icon, px(18), tone(action, on), UI["ink"] if on else UI["surface2"]))
        for color, canvas in color_cells.items():
            canvas.delete("all")
            size = px(30)
            if color == action.get("color", "") or (not color and action.get("color") not in COLORS):
                canvas.create_oval(1, 1, size - 2, size - 2, outline=UI["ink"], width=px(2))
            fill = COLORS[color][1] if color else UI["surface2"]
            canvas.create_oval(px(6), px(6), size - px(7), size - px(7), fill=fill, outline=UI["line_strong"] if not color else fill)
            if not color:
                canvas.create_line(px(9), size - px(9), size - px(9), px(9), fill=UI["muted"], width=px(1.5))

    def changed(message=""):
        state["dirty"] = True
        status.configure(text=message or "저장하지 않은 변경이 있습니다.", fg=UI["muted"])
        draw_tiles()
        draw_editor()

    def select(index):
        state["index"] = index
        draw_tiles()
        draw_editor()

    def set_kind(kind):
        action = actions[state["index"]]
        if action["kind"] == kind:
            return
        action["kind"] = kind
        if kind != "program":
            action["args"] = []
        message = ""
        if action.get("path"):
            action["path"] = ""
            message = "종류를 바꿔서 경로를 지웠습니다. 경로를 다시 골라 주세요."
        changed(message)

    def set_field(field, value):
        action = actions[state["index"]]
        if value:
            action[field] = value
        else:
            action.pop(field, None)
        changed()

    def browse():
        action = actions[state["index"]]
        if action["kind"] == "folder":
            selected = filedialog.askdirectory(parent=root)
        else:
            filters = [("프로그램", "*.exe *.com")] if action["kind"] == "program" else [("스크립트", "*.cmd *.bat *.ps1 *.py")]
            selected = filedialog.askopenfilename(parent=root, filetypes=filters)
        if selected:
            action["path"] = str(Path(selected).resolve())
            if not action["label"].strip():
                action["label"] = Path(selected).stem
                name_var.set(action["label"])
            changed()

    def on_name(*_):
        index = state["index"]
        if index is not None and actions[index]["label"] != name_var.get():
            actions[index]["label"] = name_var.get()
            changed()

    def add():
        if len(actions) >= MAX_ACTIONS:
            return
        actions.append({"id": uuid.uuid4().hex, "label": "", "kind": "program", "path": "", "args": []})
        state["index"] = len(actions) - 1
        changed("새 작업을 추가했습니다. 이름과 경로를 정해 주세요.")
        name_entry.focus_set()

    def remove():
        index = state["index"]
        removed = actions.pop(index)
        state["index"] = min(index, len(actions) - 1) if actions else None
        changed("‘%s’을(를) 목록에서 뺐습니다. 저장해야 반영됩니다." % (removed["label"].strip() or "새 작업"))

    def save():
        for index, action in enumerate(actions):
            action["label"] = action["label"].strip()
            if not action["label"] or len(action["label"]) > 100 or not action.get("path"):
                select(index)
                status.configure(text="이름(1~100자)과 경로가 모두 있어야 저장할 수 있습니다.", fg=UI["negative"])
                return False
        config["actions"] = actions
        # Validate the new configuration before replacing the private file.
        original = json.loads(config_path.read_text(encoding="utf-8"))
        try:
            write_json(config_path, config)
            load_config(config_path)
        except (OSError, ValueError) as error:
            write_json(config_path, original)
            status.configure(text="저장하지 못했습니다: %s" % error, fg=UI["negative"])
            return False
        state["dirty"] = False
        status.configure(text="저장했습니다. 에이전트를 다시 시작하면 휴대폰 목록에 반영됩니다.", fg=UI["positive"])
        draw_tiles()
        return True

    def close():
        if state["dirty"]:
            answer = messagebox.askyesnocancel("저장하지 않은 변경", "저장하지 않은 변경이 있습니다. 저장하고 닫을까요?", parent=root)
            if answer is None or (answer and not save()):
                return
        root.destroy()

    def move(step):
        if actions:
            current = state["index"] if state["index"] is not None else 0
            select(max(0, min(len(actions) - 1, current + step)))

    _button(footer, "저장", save, primary=True).pack(side="right")
    _button(footer, "닫기", close).pack(side="right", padx=(0, px(8)))
    name_var.trace_add("write", on_name)
    tiles.bind("<Configure>", lambda e: draw_tiles())
    tiles.bind("<Button-1>", lambda e: tiles.focus_set(), add="+")
    tiles.bind("<MouseWheel>", lambda e: tiles.yview_scroll(-1 if e.delta > 0 else 1, "units"))
    for key, step in (("<Left>", -1), ("<Right>", 1), ("<Up>", -layout["columns"]), ("<Down>", layout["columns"])):
        tiles.bind(key, lambda e, s=step, k=key: move(s if k in ("<Left>", "<Right>") else (-1 if k == "<Up>" else 1) * layout["columns"]))
    root.bind("<Control-s>", lambda e: save())
    root.protocol("WM_DELETE_WINDOW", close)
    draw_tiles()
    draw_editor()
    root.mainloop()
