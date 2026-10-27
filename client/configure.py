"""Local action editor. No action is executed here."""
import json
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def configure(config_path):
    from client import load_config, write_json
    config_path = Path(config_path)
    config = load_config(config_path)
    actions = list(config["actions"])
    root = tk.Tk()
    root.title("PC 시작 작업 설정")
    root.geometry("640x500")
    root.minsize(500, 420)
    frame = ttk.Frame(root, padding=20)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="이 PC에서 실행할 작업", font=("", 16, "bold")).pack(anchor="w")
    ttk.Label(frame, text="등록한 작업만 모바일에 표시됩니다. 변경 후 에이전트를 다시 시작해 주세요.").pack(anchor="w", pady=(8, 16))
    listing = tk.Listbox(frame, height=9, exportselection=False)
    listing.pack(fill="both", expand=True)

    def refresh():
        listing.delete(0, tk.END)
        for action in actions:
            listing.insert(tk.END, action["label"] + "  ·  " + action["kind"])

    ttk.Label(frame, text="작업 이름").pack(anchor="w", pady=(16, 4))
    label = ttk.Entry(frame)
    label.pack(fill="x")
    row = ttk.Frame(frame)
    row.pack(fill="x", pady=12)

    def add(kind):
        name = label.get().strip()
        if not name or len(name) > 100:
            messagebox.showerror("작업 이름", "작업 이름을 1~100자로 입력해 주세요.")
            return
        if len(actions) >= 50:
            messagebox.showerror("작업 개수", "최대 50개까지 등록할 수 있습니다.")
            return
        if kind == "folder":
            selected = filedialog.askdirectory()
        else:
            filters = [("프로그램", "*.exe *.com")] if kind == "program" else [("스크립트", "*.cmd *.bat *.ps1 *.py")]
            selected = filedialog.askopenfilename(filetypes=filters)
        if selected:
            actions.append({"id": uuid.uuid4().hex, "label": name, "kind": kind, "path": str(Path(selected).resolve()), "args": []})
            label.delete(0, tk.END)
            refresh()

    for kind, text in (("program", "프로그램 추가"), ("folder", "폴더 추가"), ("script", "스크립트 추가")):
        ttk.Button(row, text=text, command=lambda k=kind: add(k)).pack(side="left", padx=(0, 8))

    def remove():
        selection = listing.curselection()
        if selection:
            actions.pop(selection[0])
            refresh()

    def save():
        config["actions"] = actions
        # Validate the new configuration before replacing the private file.
        original = json.loads(config_path.read_text(encoding="utf-8"))
        try:
            write_json(config_path, config)
            load_config(config_path)
        except (OSError, ValueError) as error:
            write_json(config_path, original)
            messagebox.showerror("저장 실패", str(error))
            return
        messagebox.showinfo("저장 완료", "작업을 저장했습니다. 에이전트를 다시 시작하면 모바일 목록에 반영됩니다.")
        root.destroy()

    bottom = ttk.Frame(frame)
    bottom.pack(fill="x", pady=(8, 0))
    ttk.Button(bottom, text="선택한 작업 제거", command=remove).pack(side="left")
    ttk.Button(bottom, text="저장하고 닫기", command=save).pack(side="right")
    refresh()
    root.mainloop()
