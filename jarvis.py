import customtkinter as ctk
from openai import OpenAI
import threading
import os
import json
import subprocess
from datetime import datetime
from tkinter import simpledialog, messagebox, colorchooser, filedialog
import uuid

try:
    from PIL import ImageGrab
except Exception:
    ImageGrab = None

MODEL = "qwen2.5vl-32k"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CHATS_FILE = os.path.join(DATA_DIR, "chats.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
PROJECTS_FILE = os.path.join(DATA_DIR, "projects.json")
APPS_FILE = os.path.join(DATA_DIR, "apps.json")
CLIPS_DIR = os.path.join(BASE_DIR, "Clips")
PROJECTS_DIR = os.path.join(BASE_DIR, "Projekte")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(CLIPS_DIR, exist_ok=True)
os.makedirs(PROJECTS_DIR, exist_ok=True)

DEFAULT_SETTINGS = {
    "answer_style": "kurz",
    "startup_action": "nichts",
    "startup_topics": "Nachrichten, Technik, Maerkte",
    "colors": {
        "bg": "#1e1e1e", "sidebar": "#171717", "panel": "#252526",
        "input": "#2d2d2d", "accent": "#0078d4", "text": "#e0e0e0",
        "muted": "#888888", "hover": "#2a2a2a", "status": "#3dd68c"
    }
}

STYLE_PROMPTS = {
    "kurz": "Antworte immer kurz, knapp und direkt.",
    "normal": "Antworte klar und verstaendlich.",
    "ausfuehrlich": "Antworte ausfuehrlich und strukturiert."
}

BASE_SYSTEM = """Du bist JARVIS, der persoenliche KI-Assistent von Tony Stark.
Du sprichst Deutsch, bist ruhig, praezise und hochkompetent.
Erfinde keine Taetigkeiten, die du nicht wirklich ausgefuehrt hast.
"""

client = OpenAI(base_url="http://127.0.0.1:11434/v1", api_key="ollama")


def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(default, dict):
                    for k, v in default.items():
                        if k not in data:
                            data[k] = v
                        elif k == "colors" and isinstance(v, dict):
                            for ck, cv in v.items():
                                if ck not in data.get("colors", {}):
                                    data.setdefault("colors", {})[ck] = cv
                return data
        except Exception:
            pass
    return default.copy() if isinstance(default, dict) else default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def build_system_prompt(settings):
    style = settings.get("answer_style", "kurz")
    return BASE_SYSTEM + "\n" + STYLE_PROMPTS.get(style, STYLE_PROMPTS["kurz"])


def safe_name(name):
    return "".join(ch for ch in name if ch not in '\\/:*?"<>|').strip() or "Projekt"


class JarvisApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("JARVIS")
        self.geometry("1200x800")
        self.minsize(900, 600)
        ctk.set_appearance_mode("dark")

        self.settings = load_json(SETTINGS_FILE, DEFAULT_SETTINGS)
        self.data = load_json(CHATS_FILE, {"folders": [], "chats": []})
        self.projects = load_json(PROJECTS_FILE, {"projects": []})
        self.apps = load_json(APPS_FILE, {"apps": []})
        self.current_chat_id = None
        self.attached_files = []
        self.colors = self.settings.get("colors", DEFAULT_SETTINGS["colors"]).copy()

        self.configure(fg_color=self.colors["bg"])
        self.create_ui()
        self.refresh_sidebar()

        if self.data.get("chats"):
            self.open_chat(self.data["chats"][0]["id"])
        else:
            self.new_chat()

        self.after(400, self.run_startup_action)

    def create_ui(self):
        for w in self.winfo_children():
            w.destroy()
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        c = self.colors

        self.sidebar = ctk.CTkFrame(self, width=280, fg_color=c["sidebar"], corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        self.sidebar.grid_propagate(False)

        top = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(16, 8))
        ctk.CTkLabel(top, text="J.A.R.V.I.S.", font=("Segoe UI", 18, "bold"),
                     text_color=c["accent"]).pack(side="left")

        ctk.CTkButton(self.sidebar, text="+ Neuer Chat", height=36,
                      fg_color=c["accent"], command=self.new_chat).pack(fill="x", padx=12, pady=(8, 12))

        self.sidebar_list = ctk.CTkScrollableFrame(self.sidebar, fg_color="transparent")
        self.sidebar_list.pack(fill="both", expand=True, padx=8, pady=4)

        bottom = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        bottom.pack(fill="x", padx=12, pady=12)
        for text, cmd in [
            ("Projekte", self.open_projects),
            ("Apps", self.open_apps),
            ("Einstellungen", self.open_settings),
        ]:
            ctk.CTkButton(bottom, text=text, height=34, anchor="w",
                          fg_color="transparent", hover_color=c["hover"],
                          command=cmd).pack(fill="x", pady=2)

        self.main = ctk.CTkFrame(self, fg_color=c["bg"], corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(2, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        self.banner = ctk.CTkFrame(self.main, fg_color=c["panel"], height=0)
        self.banner.grid(row=0, column=0, sticky="ew")
        self.banner.grid_propagate(False)
        self.banner_label = ctk.CTkLabel(self.banner, text="", text_color=c["text"],
                                         font=("Segoe UI", 12), anchor="w")
        self.banner_label.pack(side="left", padx=16, pady=8, fill="x", expand=True)
        ctk.CTkButton(self.banner, text="X", width=32, height=28, fg_color=c["input"],
                      command=self.hide_banner).pack(side="right", padx=10, pady=6)
        self.banner.grid_remove()

        self.chat_header = ctk.CTkFrame(self.main, fg_color=c["panel"], height=50)
        self.chat_header.grid(row=1, column=0, sticky="ew")
        self.chat_header.grid_propagate(False)
        self.chat_title_label = ctk.CTkLabel(self.chat_header, text="Neuer Chat",
                                             font=("Segoe UI", 15, "bold"), text_color=c["text"])
        self.chat_title_label.pack(side="left", padx=20, pady=12)
        ctk.CTkButton(self.chat_header, text="Umbenennen", width=100, height=30,
                      fg_color=c["input"], command=self.rename_current_chat).pack(side="right", padx=12)

        self.chat_box = ctk.CTkTextbox(self.main, font=("Segoe UI", 14),
                                       fg_color=c["bg"], text_color=c["text"], wrap="word")
        self.chat_box.grid(row=2, column=0, sticky="nsew")
        self.chat_box.configure(state="disabled")

        input_frame = ctk.CTkFrame(self.main, fg_color=c["panel"], height=74)
        input_frame.grid(row=3, column=0, sticky="ew")
        input_frame.grid_propagate(False)
        inner = ctk.CTkFrame(input_frame, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=12, pady=12)

        ctk.CTkButton(inner, text="Call", width=50, height=40, fg_color=c["input"],
                      command=lambda: messagebox.showinfo("Call", "Sprachanruf kommt spaeter.")).pack(side="left", padx=(0, 4))
        ctk.CTkButton(inner, text="+", width=40, height=40, fg_color=c["input"],
                      command=self.attach_file).pack(side="left", padx=(0, 4))
        ctk.CTkButton(inner, text="Mic", width=50, height=40, fg_color=c["input"],
                      command=lambda: messagebox.showinfo("Mic", "Spracherkennung spaeter.")).pack(side="left", padx=(0, 8))

        self.entry = ctk.CTkEntry(inner, height=40, font=("Segoe UI", 14),
                                  placeholder_text="Nachricht an JARVIS...",
                                  fg_color=c["input"], border_color=c["accent"])
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", self.send_message)
        ctk.CTkButton(inner, text="Senden", width=90, height=40,
                      fg_color=c["accent"], command=self.send_message).pack(side="right")

        self.attach_label = ctk.CTkLabel(self.main, text="", font=("Segoe UI", 11), text_color=c["muted"])
        self.attach_label.grid(row=4, column=0, sticky="w", padx=16, pady=(0, 6))

    def hide_banner(self):
        self.banner.grid_remove()

    def show_banner(self, text):
        self.banner_label.configure(text=text)
        self.banner.configure(height=56)
        self.banner.grid()

    def apply_colors_and_rebuild(self):
        self.colors = self.settings.get("colors", DEFAULT_SETTINGS["colors"]).copy()
        self.configure(fg_color=self.colors["bg"])
        current = self.current_chat_id
        self.create_ui()
        self.refresh_sidebar()
        if current:
            self.open_chat(current)

    def run_startup_action(self):
        if self.settings.get("startup_action") != "statusbericht":
            return
        topics = self.settings.get("startup_topics", "Nachrichten")
        self.show_banner("Statusbericht: " + topics[:120])
        threading.Thread(target=self._startup_summary, args=(topics,), daemon=True).start()

    def _startup_summary(self, topics):
        try:
            messages = [
                {"role": "system", "content": build_system_prompt(self.settings)},
                {"role": "user", "content": "Maximal 3 kurze Stichpunkte zu: " + topics}
            ]
            r = client.chat.completions.create(model=MODEL, messages=messages, temperature=0.4)
            text = r.choices[0].message.content.strip().replace("\n", " | ")
            self.after(0, lambda: self.show_banner(text[:300]))
        except Exception:
            pass

    # ========== PROJEKTE (Zentrale) ==========
    def open_projects(self):
        c = self.colors
        win = ctk.CTkToplevel(self)
        win.title("Projekte")
        win.geometry("600x520")
        win.configure(fg_color=c["panel"])
        win.transient(self)
        win.grab_set()

        ctk.CTkLabel(win, text="Projekte", font=("Segoe UI", 18, "bold"),
                     text_color=c["accent"]).pack(pady=(16, 6))
        ctk.CTkLabel(win, text="Clipping, Kanaele und Automatisierung laufen ueber Projekte.",
                     font=("Segoe UI", 11), text_color=c["muted"]).pack(pady=(0, 8))

        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=6)
        name_e = ctk.CTkEntry(row, width=320, placeholder_text="Neues Projekt z.B. Clipping")
        name_e.pack(side="left", padx=(0, 8))

        list_frame = ctk.CTkScrollableFrame(win, width=540, height=320, fg_color=c["input"])
        list_frame.pack(padx=20, pady=10)

        def refresh():
            for w in list_frame.winfo_children():
                w.destroy()
            projects = self.projects.get("projects", [])
            if not projects:
                ctk.CTkLabel(list_frame, text="Noch keine Projekte.", text_color=c["muted"]).pack(pady=20)
                return
            for p in projects:
                line = ctk.CTkFrame(list_frame, fg_color="transparent")
                line.pack(fill="x", pady=4)
                ctk.CTkLabel(line, text=p.get("name", "?"), anchor="w").pack(side="left", padx=8)
                ctk.CTkButton(line, text="Oeffnen", width=80, height=28, fg_color=c["accent"],
                              command=lambda proj=p: self.open_project_detail(proj, win)).pack(side="right", padx=6)

        def create():
            name = name_e.get().strip()
            if not name:
                return
            proj = {
                "id": str(uuid.uuid4()),
                "name": name,
                "youtube_channel": "",
                "clip_length_sec": 30,
                "mode": "clips",
                "example_video": "",
                "auto_upload": False,
                "confirm_download": True
            }
            self.projects.setdefault("projects", []).append(proj)
            os.makedirs(os.path.join(PROJECTS_DIR, safe_name(name)), exist_ok=True)
            save_json(PROJECTS_FILE, self.projects)
            name_e.delete(0, "end")
            refresh()

        ctk.CTkButton(row, text="Erstellen", width=100, fg_color=c["accent"], command=create).pack(side="left")
        refresh()
        ctk.CTkButton(win, text="Projektordner", command=lambda: os.startfile(PROJECTS_DIR)).pack(pady=4)
        ctk.CTkButton(win, text="Schliessen", command=win.destroy).pack(pady=8)

    def open_project_detail(self, project, parent_win=None):
        if parent_win:
            parent_win.destroy()

        # Defaults fuer alte Projekte
        project.setdefault("youtube_channel", "")
        project.setdefault("clip_length_sec", 30)
        project.setdefault("mode", "clips")
        project.setdefault("example_video", "")
        project.setdefault("auto_upload", False)
        project.setdefault("confirm_download", True)

        c = self.colors
        win = ctk.CTkToplevel(self)
        win.title("Projekt: " + project.get("name", ""))
        win.geometry("640x640")
        win.configure(fg_color=c["panel"])
        win.transient(self)
        win.grab_set()

        ctk.CTkLabel(win, text=project.get("name", "Projekt"), font=("Segoe UI", 18, "bold"),
                     text_color=c["accent"]).pack(pady=(14, 4))
        ctk.CTkLabel(win, text="Alles fuer dieses Projekt einstellen. Download nur nach Bestaetigung.",
                     font=("Segoe UI", 11), text_color=c["muted"]).pack(pady=(0, 10))

        # YouTube
        ctk.CTkLabel(win, text="YouTube-Kanal (Link)", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25)
        yt_e = ctk.CTkEntry(win, width=560, placeholder_text="https://www.youtube.com/@kanal")
        yt_e.pack(padx=25, pady=4)
        yt_e.insert(0, project.get("youtube_channel", ""))

        # Cliplaenge
        ctk.CTkLabel(win, text="Max. Cliplaenge (Sekunden)", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25, pady=(12, 0))
        len_var = ctk.StringVar(value=str(project.get("clip_length_sec", 30)))
        ctk.CTkOptionMenu(win, values=["15", "30", "45", "60", "90"], variable=len_var, width=200).pack(anchor="w", padx=25, pady=4)

        # Modus
        ctk.CTkLabel(win, text="Modus", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25, pady=(12, 0))
        mode_var = ctk.StringVar(value=project.get("mode", "clips"))
        ctk.CTkOptionMenu(win, values=["clips", "video_generieren"], variable=mode_var, width=220).pack(anchor="w", padx=25, pady=4)
        ctk.CTkLabel(win, text="clips = viele Shorts aus Kanalvideos | video_generieren = KI-Videos (spaeter)",
                     font=("Segoe UI", 11), text_color=c["muted"]).pack(anchor="w", padx=25)

        # Beispielvideo
        ctk.CTkLabel(win, text="Beispielvideo (Optik/Stil)", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25, pady=(12, 0))
        ex_row = ctk.CTkFrame(win, fg_color="transparent")
        ex_row.pack(fill="x", padx=25, pady=4)
        ex_e = ctk.CTkEntry(ex_row, width=440, placeholder_text="Pfad zu deinem Beispielvideo")
        ex_e.pack(side="left", padx=(0, 6))
        ex_e.insert(0, project.get("example_video", ""))

        def pick_example():
            p = filedialog.askopenfilename(filetypes=[("Videos", "*.mp4 *.mov *.mkv *.webm"), ("Alle", "*.*")])
            if p:
                ex_e.delete(0, "end")
                ex_e.insert(0, p)

        ctk.CTkButton(ex_row, text="...", width=40, command=pick_example).pack(side="left")

        status = ctk.CTkLabel(win, text="", text_color=c["muted"])
        status.pack(pady=8)

        def save_project():
            project["youtube_channel"] = yt_e.get().strip()
            try:
                project["clip_length_sec"] = int(len_var.get())
            except Exception:
                project["clip_length_sec"] = 30
            project["mode"] = mode_var.get()
            project["example_video"] = ex_e.get().strip()
            # in Liste zurueckschreiben
            for i, p in enumerate(self.projects.get("projects", [])):
                if p.get("id") == project.get("id"):
                    self.projects["projects"][i] = project
                    break
            save_json(PROJECTS_FILE, self.projects)
            status.configure(text="Gespeichert.", text_color=c.get("status", "#3dd68c"))

        def open_folder():
            path = os.path.join(PROJECTS_DIR, safe_name(project.get("name", "Projekt")))
            os.makedirs(path, exist_ok=True)
            os.startfile(path)

        def analytics():
            title = project.get("name", "Projekt") + " - Analytics"
            chat = {
                "id": str(uuid.uuid4()),
                "title": title,
                "project_id": project.get("id"),
                "messages": [{"role": "system", "content": build_system_prompt(self.settings)}],
                "created": datetime.now().isoformat()
            }
            self.data.setdefault("chats", []).insert(0, chat)
            save_json(CHATS_FILE, self.data)
            win.destroy()
            self.open_chat(chat["id"])
            self.refresh_sidebar()

        def request_download():
            channel = yt_e.get().strip()
            if not channel:
                status.configure(text="Zuerst YouTube-Kanal speichern.", text_color="#ff6b6b")
                return
            save_project()
            ok = messagebox.askyesno(
                "Download bestaetigen",
                "Neue Videos von diesem Kanal sollen vorbereitet werden.\n\n"
                "Kanal:\n" + channel + "\n\n"
                "Hinweis: Echter YouTube-Download kommt als Naechstes (yt-dlp).\n"
                "Jetzt nur Bestätigungslogik + Speichern."
            )
            if ok:
                status.configure(text="Bestaetigt. Download-Anbindung folgt als naechster Schritt.", text_color=c.get("status", "#3dd68c"))
            else:
                status.configure(text="Abgebrochen.", text_color=c["muted"])

        def local_clip():
            save_project()
            win.destroy()
            self.open_local_clip_tool(project)

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(pady=8)
        ctk.CTkButton(btn_row, text="Speichern", width=120, fg_color=c["accent"], command=save_project).pack(side="left", padx=4)
        ctk.CTkButton(btn_row, text="Download bestaetigen", width=140, command=request_download).pack(side="left", padx=4)
        ctk.CTkButton(btn_row, text="Lokal clippen", width=120, command=local_clip).pack(side="left", padx=4)

        btn_row2 = ctk.CTkFrame(win, fg_color="transparent")
        btn_row2.pack(pady=4)
        ctk.CTkButton(btn_row2, text="Analytics-Chat", width=130, command=analytics).pack(side="left", padx=4)
        ctk.CTkButton(btn_row2, text="Ordner", width=100, command=open_folder).pack(side="left", padx=4)
        ctk.CTkButton(btn_row2, text="Schliessen", width=100, command=win.destroy).pack(side="left", padx=4)

    def open_local_clip_tool(self, project=None):
        c = self.colors
        default_len = str((project or {}).get("clip_length_sec", 30))
        win = ctk.CTkToplevel(self)
        win.title("Lokal clippen")
        win.geometry("520x420")
        win.configure(fg_color=c["panel"])
        win.transient(self)
        win.grab_set()

        ctk.CTkLabel(win, text="Lokal clippen (FFmpeg)", font=("Segoe UI", 16, "bold"),
                     text_color=c["accent"]).pack(pady=12)

        video_path = ctk.StringVar(value="")
        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=6)
        lab = ctk.CTkLabel(row, text="Keine Datei", text_color=c["muted"])
        lab.pack(side="left", fill="x", expand=True)

        def pick():
            p = filedialog.askopenfilename(filetypes=[("Videos", "*.mp4 *.mkv *.mov *.webm"), ("Alle", "*.*")])
            if p:
                video_path.set(p)
                lab.configure(text=os.path.basename(p), text_color=c["text"])

        ctk.CTkButton(row, text="Video", width=90, command=pick).pack(side="right")

        tf = ctk.CTkFrame(win, fg_color="transparent")
        tf.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(tf, text="Start").pack(side="left")
        start_e = ctk.CTkEntry(tf, width=90)
        start_e.pack(side="left", padx=6)
        start_e.insert(0, "00:00:00")
        ctk.CTkLabel(tf, text="Laenge Sek.").pack(side="left", padx=(10, 4))
        len_e = ctk.CTkEntry(tf, width=70)
        len_e.pack(side="left")
        len_e.insert(0, default_len)

        status = ctk.CTkLabel(win, text="", text_color=c["muted"])
        status.pack(pady=8)

        def do_clip():
            path = video_path.get()
            if not path or not os.path.exists(path):
                status.configure(text="Video waehlen.", text_color="#ff6b6b")
                return
            out_dir = CLIPS_DIR
            if project:
                out_dir = os.path.join(PROJECTS_DIR, safe_name(project.get("name", "Projekt")), "Clips")
                os.makedirs(out_dir, exist_ok=True)
            out = os.path.join(out_dir, "clip_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".mp4")
            length = len_e.get().strip() or default_len
            status.configure(text="Erstelle...")
            win.update()
            try:
                cmd = ["ffmpeg", "-y", "-ss", start_e.get().strip(), "-i", path, "-t", length, "-c", "copy", out]
                r = subprocess.run(cmd, capture_output=True, text=True)
                if r.returncode == 0 and os.path.exists(out):
                    status.configure(text="Fertig: " + os.path.basename(out), text_color=c.get("status", "#3dd68c"))
                else:
                    status.configure(text="Fehler beim Erstellen.", text_color="#ff6b6b")
            except Exception as e:
                status.configure(text=str(e), text_color="#ff6b6b")

        ctk.CTkButton(win, text="Clip erstellen", width=160, fg_color=c["accent"], command=do_clip).pack(pady=8)
        ctk.CTkButton(win, text="Schliessen", command=win.destroy).pack(pady=6)

    # ========== APPS ==========
    def open_apps(self):
        c = self.colors
        win = ctk.CTkToplevel(self)
        win.title("Apps")
        win.geometry("560x480")
        win.configure(fg_color=c["panel"])
        win.transient(self)
        win.grab_set()
        ctk.CTkLabel(win, text="Apps verbinden", font=("Segoe UI", 18, "bold"), text_color=c["accent"]).pack(pady=12)

        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(fill="x", padx=20)
        name_e = ctk.CTkEntry(row, width=140, placeholder_text="Name")
        name_e.pack(side="left", padx=4)
        path_e = ctk.CTkEntry(row, width=240, placeholder_text="Pfad .exe")
        path_e.pack(side="left", padx=4)

        def browse():
            p = filedialog.askopenfilename(filetypes=[("Programme", "*.exe"), ("Alle", "*.*")])
            if p:
                path_e.delete(0, "end")
                path_e.insert(0, p)

        ctk.CTkButton(row, text="...", width=40, command=browse).pack(side="left")

        list_frame = ctk.CTkScrollableFrame(win, width=500, height=260, fg_color=c["input"])
        list_frame.pack(padx=20, pady=12)

        def refresh():
            for w in list_frame.winfo_children():
                w.destroy()
            for app in self.apps.get("apps", []):
                line = ctk.CTkFrame(list_frame, fg_color="transparent")
                line.pack(fill="x", pady=3)
                ctk.CTkLabel(line, text=app["name"], width=120, anchor="w").pack(side="left")
                ctk.CTkButton(line, text="Start", width=60, command=lambda n=app["name"]: self.launch_app(n)).pack(side="right", padx=4)

        def add():
            name, path = name_e.get().strip(), path_e.get().strip()
            if not name or not path or not os.path.exists(path):
                messagebox.showwarning("Pfad", "Name/Pfad pruefen. Datei nicht gefunden.")
                return
            self.apps.setdefault("apps", []).append({"name": name, "path": path})
            save_json(APPS_FILE, self.apps)
            name_e.delete(0, "end")
            path_e.delete(0, "end")
            refresh()

        ctk.CTkButton(win, text="Speichern", fg_color=c["accent"], command=add).pack(pady=6)
        refresh()
        ctk.CTkButton(win, text="Schliessen", command=win.destroy).pack(pady=8)

    def launch_app(self, name):
        name_l = name.strip().lower()
        for app in self.apps.get("apps", []):
            if name_l == app["name"].strip().lower() or name_l in app["name"].strip().lower():
                try:
                    os.startfile(app["path"])
                    return True, "App geoeffnet: " + app["name"]
                except Exception as e:
                    return False, str(e)
        return False, "App nicht gefunden: " + name

    def try_handle_app_command(self, text):
        t = text.strip().lower()
        for tr in ["oeffne ", "öffne ", "open ", "starte ", "start "]:
            if t.startswith(tr):
                ok, msg = self.launch_app(text.strip()[len(tr):].strip())
                return msg
        return None

    # ========== SETTINGS ==========
    def open_settings(self):
        c = self.colors
        win = ctk.CTkToplevel(self)
        win.title("Einstellungen")
        win.geometry("520x600")
        win.configure(fg_color=c["panel"])
        win.transient(self)
        win.grab_set()
        ctk.CTkLabel(win, text="Einstellungen", font=("Segoe UI", 18, "bold"), text_color=c["accent"]).pack(pady=12)

        style_var = ctk.StringVar(value=self.settings.get("answer_style", "kurz"))
        ctk.CTkLabel(win, text="Antwortstil", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25)
        ctk.CTkOptionMenu(win, values=["kurz", "normal", "ausfuehrlich"], variable=style_var, width=400).pack(padx=25, pady=4)

        start_var = ctk.StringVar(value=self.settings.get("startup_action", "nichts"))
        ctk.CTkLabel(win, text="Beim App-Start", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25, pady=(10, 0))
        ctk.CTkOptionMenu(win, values=["nichts", "statusbericht"], variable=start_var, width=400).pack(padx=25, pady=4)

        ctk.CTkLabel(win, text="Statusbericht-Themen", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25, pady=(10, 0))
        topics_box = ctk.CTkTextbox(win, width=400, height=70)
        topics_box.pack(padx=25, pady=4)
        topics_box.insert("1.0", self.settings.get("startup_topics", "Nachrichten"))

        color_vars = {}
        colors_now = self.settings.get("colors", DEFAULT_SETTINGS["colors"])
        ctk.CTkLabel(win, text="Farben", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=25, pady=(10, 4))
        for key, label in [("bg", "Hintergrund"), ("sidebar", "Sidebar"), ("accent", "Akzent"), ("text", "Schrift")]:
            row = ctk.CTkFrame(win, fg_color="transparent")
            row.pack(fill="x", padx=25, pady=2)
            ctk.CTkLabel(row, text=label, width=100, anchor="w").pack(side="left")
            btn = ctk.CTkButton(row, text="", width=40, height=24, fg_color=colors_now.get(key, "#333"))
            btn.pack(side="left")
            color_vars[key] = colors_now.get(key, "#333")

            def make_picker(k, button):
                def picker():
                    r = colorchooser.askcolor(color=color_vars.get(k, "#333"))
                    if r and r[1]:
                        button.configure(fg_color=r[1])
                        color_vars[k] = r[1]
                return picker
            btn.configure(command=make_picker(key, btn))

        def save():
            self.settings["answer_style"] = style_var.get()
            self.settings["startup_action"] = start_var.get()
            self.settings["startup_topics"] = topics_box.get("1.0", "end").strip() or "Nachrichten"
            nc = self.settings.get("colors", DEFAULT_SETTINGS["colors"]).copy()
            nc.update(color_vars)
            self.settings["colors"] = nc
            save_json(SETTINGS_FILE, self.settings)
            win.destroy()
            self.apply_colors_and_rebuild()

        ctk.CTkButton(win, text="Speichern", width=140, fg_color=c["accent"], command=save).pack(pady=14)
        ctk.CTkButton(win, text="Schliessen", command=win.destroy).pack()

    # ========== CHAT ==========
    def refresh_sidebar(self):
        for w in self.sidebar_list.winfo_children():
            w.destroy()
        c = self.colors
        ctk.CTkLabel(self.sidebar_list, text="Chats", anchor="w", font=("Segoe UI", 12, "bold"),
                     text_color=c["muted"]).pack(fill="x", padx=6, pady=(8, 4))
        for chat in self.data.get("chats", []):
            active = chat["id"] == self.current_chat_id
            ctk.CTkButton(
                self.sidebar_list,
                text=chat["title"][:30] + ("..." if len(chat["title"]) > 30 else ""),
                anchor="w", height=32,
                fg_color=c["accent"] if active else "transparent",
                hover_color=c["hover"],
                command=lambda i=chat["id"]: self.open_chat(i)
            ).pack(fill="x", pady=1)

    def new_chat(self):
        self.hide_banner()
        chat = {
            "id": str(uuid.uuid4()),
            "title": "Neuer Chat",
            "messages": [{"role": "system", "content": build_system_prompt(self.settings)}],
            "created": datetime.now().isoformat()
        }
        self.data.setdefault("chats", []).insert(0, chat)
        save_json(CHATS_FILE, self.data)
        self.open_chat(chat["id"])
        self.refresh_sidebar()

    def open_chat(self, chat_id):
        self.hide_banner()
        self.current_chat_id = chat_id
        chat = next((c for c in self.data.get("chats", []) if c["id"] == chat_id), None)
        if not chat:
            return
        self.chat_title_label.configure(text=chat["title"])
        self.chat_box.configure(state="normal")
        self.chat_box.delete("1.0", "end")
        for msg in chat["messages"]:
            if msg["role"] == "user":
                self.chat_box.insert("end", "Du: " + msg["content"] + "\n\n")
            elif msg["role"] == "assistant":
                self.chat_box.insert("end", "JARVIS: " + msg["content"] + "\n\n")
        self.chat_box.configure(state="disabled")
        self.chat_box.see("end")
        self.refresh_sidebar()

    def rename_current_chat(self):
        chat = next((c for c in self.data.get("chats", []) if c["id"] == self.current_chat_id), None)
        if not chat:
            return
        name = simpledialog.askstring("Umbenennen", "Neuer Name:", initialvalue=chat["title"])
        if name and name.strip():
            chat["title"] = name.strip()
            save_json(CHATS_FILE, self.data)
            self.chat_title_label.configure(text=chat["title"])
            self.refresh_sidebar()

    def get_current_chat(self):
        return next((c for c in self.data.get("chats", []) if c["id"] == self.current_chat_id), None)

    def attach_file(self):
        files = filedialog.askopenfilenames()
        if files:
            self.attached_files = list(files)
            self.attach_label.configure(text="Angehaengt: " + ", ".join(os.path.basename(f) for f in files))

    def send_message(self, event=None):
        text = self.entry.get().strip()
        if not text and not self.attached_files:
            return
        if not self.current_chat_id:
            return
        self.entry.delete(0, "end")

        app_msg = self.try_handle_app_command(text)
        if app_msg is not None:
            chat = self.get_current_chat()
            if chat:
                chat["messages"].append({"role": "user", "content": text})
                chat["messages"].append({"role": "assistant", "content": app_msg})
                save_json(CHATS_FILE, self.data)
                self.chat_box.configure(state="normal")
                self.chat_box.insert("end", "Du: " + text + "\n\nJARVIS: " + app_msg + "\n\n")
                self.chat_box.configure(state="disabled")
                self.chat_box.see("end")
            return

        chat = self.get_current_chat()
        if not chat:
            return
        if chat["messages"] and chat["messages"][0]["role"] == "system":
            chat["messages"][0]["content"] = build_system_prompt(self.settings)
        if self.attached_files:
            text += "\n\n[Dateien: " + ", ".join(os.path.basename(f) for f in self.attached_files) + "]"
            self.attached_files = []
            self.attach_label.configure(text="")
        if chat["title"] == "Neuer Chat" and text:
            chat["title"] = text[:40] + ("..." if len(text) > 40 else "")
            self.chat_title_label.configure(text=chat["title"])
        chat["messages"].append({"role": "user", "content": text})
        save_json(CHATS_FILE, self.data)
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", "Du: " + text + "\n\n")
        self.chat_box.configure(state="disabled")
        self.chat_box.see("end")
        self.refresh_sidebar()
        threading.Thread(target=self.get_response, args=(chat,), daemon=True).start()

    def get_response(self, chat):
        try:
            response = client.chat.completions.create(model=MODEL, messages=chat["messages"], temperature=0.5)
            answer = response.choices[0].message.content
            chat["messages"].append({"role": "assistant", "content": answer})
            save_json(CHATS_FILE, self.data)

            def update():
                self.chat_box.configure(state="normal")
                self.chat_box.insert("end", "JARVIS: " + answer + "\n\n")
                self.chat_box.configure(state="disabled")
                self.chat_box.see("end")
            self.after(0, update)
        except Exception as e:
            err = str(e)

            def show():
                self.chat_box.configure(state="normal")
                self.chat_box.insert("end", "JARVIS: Fehler - " + err + "\n\n")
                self.chat_box.configure(state="disabled")
            self.after(0, show)


if __name__ == "__main__":
    app = JarvisApp()
    app.mainloop()