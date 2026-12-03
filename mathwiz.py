import os
import sys
import shutil
import zipfile
import urllib.request
import subprocess
import threading
import re
from pathlib import Path
import importlib.util
import queue
import webbrowser


APP_NAME = "Manim Studio"
VERSION = "2.34"
WEBSITE = "https://peterdeceuster.uk"
REQUIRED_PACKAGES = (("manim", "manim"), ("customtkinter", "customtkinter"))


def missing_dependencies():
    return [
        package for package, import_name in REQUIRED_PACKAGES
        if importlib.util.find_spec(import_name) is None
    ]


def confirm_and_install_dependencies(packages):
    if not packages:
        return True

    package_list = "\n".join(f"  - {package}" for package in packages)
    prompt = (
        "Manim Studio needs these Python packages:\n\n"
        f"{package_list}\n\n"
        "Install them now with pip? This requires an internet connection."
    )
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        approved = messagebox.askyesno("Install required packages?", prompt, parent=root)
        root.destroy()
    except Exception:
        print(prompt)
        try:
            approved = input("Install now? [y/N] ").strip().lower() in ("y", "yes")
        except (EOFError, OSError):
            approved = False

    if not approved:
        print("Installation cancelled. Install the listed packages manually to continue.")
        return False

    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", *packages])
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Package installation failed: {exc}")
        return False
    return True


def get_app_data_dir():
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA")
        base = Path(root) if root else Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        root = os.environ.get("XDG_DATA_HOME")
        base = Path(root) if root else Path.home() / ".local" / "share"
    return base / "SIGLABS" / "ManimStudio"


dependencies = missing_dependencies()
if dependencies and not confirm_and_install_dependencies(dependencies):
    raise SystemExit(1)

import customtkinter as ctk

WORKSPACE = get_app_data_dir() / "workspace"
WORKSPACE.mkdir(parents=True, exist_ok=True)
SCRIPT_PATH = WORKSPACE / "current_scene.py"
TINYTEX_DIR = WORKSPACE / "TinyTeX"


def configure_latex_path():
    """Adds a detected local TeX installation to PATH."""
    platform_bins = {
        "win32": ("windows", "win32"),
        "darwin": ("universal-darwin",),
        "linux": ("x86_64-linux", "aarch64-linux"),
    }
    candidates = [TINYTEX_DIR / "bin" / name for name in platform_bins.get(sys.platform, ())]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if sys.platform == "win32" and local_app_data:
        candidates.append(
            Path(local_app_data) / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64"
        )
    if sys.platform == "win32":
        program_files = os.environ.get("ProgramFiles", "C:/Program Files")
        candidates.append(Path(program_files) / "MiKTeX" / "miktex" / "bin" / "x64")
    for path_dir in candidates:
        if path_dir.exists() and str(path_dir) not in os.environ.get("PATH", ""):
            os.environ["PATH"] = str(path_dir) + os.pathsep + os.environ.get("PATH", "")
    return bool(shutil.which("latex") and shutil.which("dvisvgm"))


ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class ManimStudio(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} {VERSION}")
        self.geometry("1200x760")
        self.minsize(900, 600)
        self.active_process = None
        self.ui_events = queue.Queue()
        self.closing = False

        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        banner = ctk.CTkFrame(self, corner_radius=0, fg_color="#111827")
        banner.grid(row=0, column=0, columnspan=2, sticky="ew")
        banner.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            banner, text=f"{APP_NAME}  {VERSION}",
            font=("Segoe UI", 22, "bold"), text_color="#f8fafc",
        ).grid(row=0, column=0, padx=18, pady=(10, 0), sticky="w")
        ctk.CTkLabel(
            banner, text="Create, render, and preview mathematical animations",
            font=("Segoe UI", 12), text_color="#aab4c3",
        ).grid(row=1, column=0, padx=20, pady=(0, 10), sticky="w")
        ctk.CTkButton(
            banner, text="Help & example", width=120, command=self.show_help,
        ).grid(row=0, column=1, rowspan=2, padx=(8, 8), pady=12)
        ctk.CTkButton(
            banner, text="About", width=80, command=self.show_about,
        ).grid(row=0, column=2, rowspan=2, padx=(0, 16), pady=12)

        # =====================================================================
        # LEFT PANEL: CODE EDITOR
        # =====================================================================
        self.editor_frame = ctk.CTkFrame(self)
        self.editor_frame.grid(row=1, column=0, padx=10, pady=10, sticky="nsew")
        self.editor_frame.grid_rowconfigure(1, weight=1)
        self.editor_frame.grid_columnconfigure(0, weight=1)

        header_row = ctk.CTkFrame(self.editor_frame, fg_color="transparent")
        header_row.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="ew")
        header_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(header_row, text="Manim Script", font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, sticky="w"
        )

        self.lbl_latex = ctk.CTkLabel(header_row, text="", font=("Segoe UI", 12))
        self.lbl_latex.grid(row=0, column=1, padx=(0, 8), sticky="e")

        self.btn_install_latex = ctk.CTkButton(
            header_row,
            text="Install TinyTeX (Windows)",
            width=130,
            height=26,
            fg_color="#8e44ad",
            hover_color="#732d91",
            command=self.start_latex_install,
        )
        self.btn_install_latex.grid(row=0, column=2, sticky="e")
        self.update_latex_badge()

        self.textbox = ctk.CTkTextbox(self.editor_frame, font=("Consolas", 13), wrap="none")
        self.textbox.grid(row=1, column=0, padx=10, pady=10, sticky="nsew")
        self.textbox.insert(
            "1.0",
            "from manim import *\n\n\n"
            "class ExampleScene(Scene):\n"
            "    def construct(self):\n"
            "        title = MathTex(r\"E = mc^2\")\n"
            "        self.play(Write(title))\n"
            "        self.wait(1)\n",
        )

        # =====================================================================
        # RIGHT PANEL: SPEED PRESETS, RENDERER, VIDEO LIST & CONSOLE
        # =====================================================================
        self.control_frame = ctk.CTkFrame(self)
        self.control_frame.grid(row=1, column=1, padx=10, pady=10, sticky="nsew")
        self.control_frame.grid_rowconfigure(5, weight=2)
        self.control_frame.grid_rowconfigure(7, weight=1)
        self.control_frame.grid_columnconfigure(0, weight=1)

        # Row 0: Fast Draft Button (15 fps, 480p - renders in ~20s)
        self.btn_draft = ctk.CTkButton(
            self.control_frame,
            text="1. Fast Draft Preview (480p 15fps — ~20s)",
            command=lambda: self.start_render(["-ql", "--fps", "15"]),
            fg_color="#2b7b4b",
            hover_color="#1e5c36",
            height=34,
        )
        self.btn_draft.grid(row=0, column=0, padx=10, pady=(12, 5), sticky="ew")

        # Row 1: Balanced HD Button (720p 30fps - 4x faster than 1080p60)
        self.btn_hd = ctk.CTkButton(
            self.control_frame,
            text="2. Balanced HD Render (720p 30fps — Fast)",
            command=lambda: self.start_render(["-qm", "--fps", "30"]),
            fg_color="#1f6aa5",
            hover_color="#144870",
            height=34,
        )
        self.btn_hd.grid(row=1, column=0, padx=10, pady=5, sticky="ew")

        # Row 2: Production 1080p 60fps + Stop Button
        prod_row = ctk.CTkFrame(self.control_frame, fg_color="transparent")
        prod_row.grid(row=2, column=0, padx=10, pady=5, sticky="ew")
        prod_row.grid_columnconfigure(0, weight=3)
        prod_row.grid_columnconfigure(1, weight=1)

        self.btn_final = ctk.CTkButton(
            prod_row,
            text="3. Ultra 1080p 60fps (-qh)",
            command=lambda: self.start_render(["-qh"]),
            fg_color="#34495e",
            hover_color="#2c3e50",
            height=34,
        )
        self.btn_final.grid(row=0, column=0, padx=(0, 6), sticky="ew")

        self.btn_stop = ctk.CTkButton(
            prod_row,
            text="Stop",
            command=self.stop_render,
            fg_color="#c0392b",
            hover_color="#962d22",
            state="disabled",
            height=34,
        )
        self.btn_stop.grid(row=0, column=1, sticky="ew")

        # Row 3: GPU OpenGL Accelerator Toggle
        self.use_opengl_var = ctk.BooleanVar(value=False)
        self.chk_opengl = ctk.CTkCheckBox(
            self.control_frame,
            text="Use GPU OpenGL Renderer (Experimental Fast 3D)",
            variable=self.use_opengl_var,
            font=("Segoe UI", 12),
        )
        self.chk_opengl.grid(row=3, column=0, padx=12, pady=(4, 2), sticky="w")

        # Row 4: Status Label
        self.lbl_status = ctk.CTkLabel(self.control_frame, text="Status: Ready", text_color="gray")
        self.lbl_status.grid(row=4, column=0, padx=10, pady=2, sticky="w")

        # Row 5: Rendered Videos List
        self.video_list_frame = ctk.CTkScrollableFrame(self.control_frame, label_text="Rendered Videos (Click Play)")
        self.video_list_frame.grid(row=5, column=0, padx=10, pady=6, sticky="nsew")
        self.video_list_frame.grid_columnconfigure(0, weight=1)

        # Row 6-7: Live Console
        ctk.CTkLabel(self.control_frame, text="Render & Installer Console", font=("Segoe UI", 12, "bold")).grid(
            row=6, column=0, padx=10, pady=(2, 0), sticky="w"
        )
        self.log_box = ctk.CTkTextbox(self.control_frame, font=("Consolas", 11), height=140)
        self.log_box.grid(row=7, column=0, padx=10, pady=(4, 10), sticky="nsew")

        if sys.platform != "win32" and self.lbl_latex.cget("text") != "LaTeX: Ready":
            self.btn_install_latex.configure(
                state="disabled", text="TinyTeX installer: Windows only"
            )
        self.refresh_video_list()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(75, self.process_ui_events)

    def update_latex_badge(self):
        has_latex = configure_latex_path()
        if has_latex:
            self.lbl_latex.configure(text="LaTeX: Ready", text_color="#2ecc71")
            self.btn_install_latex.configure(state="disabled", text="LaTeX Installed")
        else:
            self.lbl_latex.configure(text="LaTeX: Not Found", text_color="#f39c12")
            if sys.platform == "win32":
                self.btn_install_latex.configure(
                    state="normal", text="Install TinyTeX (Windows)"
                )

    def show_help(self):
        help_window = ctk.CTkToplevel(self)
        help_window.title(f"{APP_NAME} Help")
        help_window.geometry("760x700")
        help_window.minsize(620, 520)
        help_window.transient(self)
        help_window.grid_columnconfigure(0, weight=1)
        help_window.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            help_window, text="Help & starter example",
            font=("Segoe UI", 22, "bold"),
        ).grid(row=0, column=0, padx=20, pady=(18, 8), sticky="w")
        help_text = ctk.CTkTextbox(help_window, font=("Segoe UI", 13), wrap="word")
        help_text.grid(row=1, column=0, padx=20, pady=(0, 16), sticky="nsew")
        help_text.insert(
            "1.0",
            "How it works\n"
            "1. Write a Python scene in the editor. Each animation is a class derived "
            "from Scene (or another Manim scene class) and its construct() method "
            "describes what appears and how it changes.\n"
            "2. The app saves the editor contents as current_scene.py in its "
            "per-user workspace.\n"
            "3. It runs Manim using the same Python interpreter as this app. "
            "The quality buttons select render quality/frame rate; Manim and its "
            "media tools produce the video under the workspace media folder.\n"
            "4. Render output is shown in the console. Completed MP4 videos appear "
            "in the list and can be opened with your system's default video player.\n\n"
            "Example scene\n"
            "Paste this in the editor and choose Fast Draft Preview:\n\n"
            "from manim import *\n\n"
            "class ExampleScene(Scene):\n"
            "    def construct(self):\n"
            "        title = MathTex(r\"E = mc^2\")\n"
            "        self.play(Write(title))\n"
            "        self.wait(1)\n\n"
            "The class name may be changed, but keep the Scene base class and "
            "construct method. MathTex uses LaTeX; plain text can use Text(\"Hello\"). "
            "A TeX distribution is needed for MathTex and related LaTeX features. "
            "Manim rendering also needs FFmpeg and other Manim runtime requirements; "
            "see the official Manim Community documentation for platform-specific "
            "setup. The optional OpenGL renderer may need compatible graphics drivers.\n\n"
            "Dependencies and privacy\n"
            "The app requires Python, Manim Community Edition, and CustomTkinter. "
            "If Python packages are missing, the app asks before invoking pip; "
            "declining does not install anything. Rendering runs locally. "
            "Installing packages, downloading TinyTeX, and opening the website "
            "require an internet connection.\n\n"
            f"Workspace: {WORKSPACE}\n"
            "This is an editor/launcher, not a sandbox: only run scene code you trust.\n",
        )
        help_text.configure(state="disabled")
        ctk.CTkButton(
            help_window, text="Close", command=help_window.destroy, width=100
        ).grid(row=2, column=0, padx=20, pady=(0, 16), sticky="e")

    def show_about(self):
        about_window = ctk.CTkToplevel(self)
        about_window.title(f"About {APP_NAME}")
        about_window.geometry("440x280")
        about_window.resizable(False, False)
        about_window.transient(self)
        ctk.CTkLabel(
            about_window, text=f"{APP_NAME} {VERSION}",
            font=("Segoe UI", 23, "bold"),
        ).pack(pady=(26, 8))
        ctk.CTkLabel(
            about_window,
            text="A desktop editor and launcher for Manim animations.\n"
                 "Copyright (c) 2026 SIGLABS\n"
                 "Released under the MIT License.",
            font=("Segoe UI", 13), justify="center",
        ).pack(padx=24, pady=8)
        ctk.CTkButton(
            about_window, text=WEBSITE, command=lambda: webbrowser.open(WEBSITE),
        ).pack(pady=(8, 18))
        ctk.CTkButton(
            about_window, text="Close", command=about_window.destroy, width=100,
        ).pack()

    def append_log(self, text):
        self.log_box.insert("end", text)
        self.log_box.see("end")

    def process_ui_events(self):
        while True:
            try:
                event, value = self.ui_events.get_nowait()
            except queue.Empty:
                break
            if event == "log":
                self.append_log(value)
            elif event == "status":
                self.lbl_status.configure(text=value[0], text_color=value[1])
            elif event == "latex":
                self.update_latex_badge()
            elif event == "render_done":
                self.on_render_finished(value)
            elif event == "install_done":
                self.update_latex_badge()
                if value is False:
                    self.btn_install_latex.configure(state="normal", text="Retry TinyTeX")
                elif self.lbl_latex.cget("text") != "LaTeX: Ready":
                    self.btn_install_latex.configure(
                        state="normal", text="Install TinyTeX (Windows)"
                    )
        if not self.closing:
            self.after(75, self.process_ui_events)

    def log_from_worker(self, text):
        self.ui_events.put(("log", text))

    def set_buttons_state(self, state):
        self.btn_draft.configure(state=state)
        self.btn_hd.configure(state=state)
        self.btn_final.configure(state=state)
        self.btn_stop.configure(state="normal" if state == "disabled" else "disabled")

    # =========================================================================
    # PORTABLE TINYTEX AUTO-INSTALLER (NO ADMIN REQUIRED)
    # =========================================================================
    def start_latex_install(self):
        if sys.platform != "win32":
            return
        from tkinter import messagebox

        approved = messagebox.askyesno(
            "Install TinyTeX?",
            "Download and extract the TinyTeX distribution into this user's "
            "Manim Studio workspace, then use tlmgr to install the TeX support "
            "packages required by Manim? This may download a large amount of data.",
            parent=self,
        )
        if not approved:
            return
        self.btn_install_latex.configure(state="disabled", text="Installing...")
        self.lbl_status.configure(text="Status: Installing Portable TinyTeX...", text_color="#9b59b6")
        self.log_box.delete("0.0", "end")
        threading.Thread(target=self.install_tinytex_worker, daemon=True).start()

    def install_tinytex_worker(self):
        zip_path = WORKSPACE / "TinyTeX-1.zip"
        url = "https://github.com/rstudio/tinytex-releases/releases/download/daily/TinyTeX-1-windows.zip"
        try:
            self.log_from_worker(f"Downloading portable TinyTeX from:\n{url}\n")
            urllib.request.urlretrieve(url, zip_path)
            self.log_from_worker("Download complete. Extracting into workspace...\n")

            if TINYTEX_DIR.exists():
                self.log_from_worker(
                    "Existing TinyTeX folder found; preserving it rather than replacing it.\n"
                )
                zip_path.unlink(missing_ok=True)
                self.ui_events.put(("install_done", True))
                return

            with zipfile.ZipFile(zip_path, "r") as zf:
                workspace_root = WORKSPACE.resolve()
                for member in zf.infolist():
                    destination = (WORKSPACE / member.filename).resolve()
                    try:
                        destination.relative_to(workspace_root)
                    except ValueError as exc:
                        raise ValueError(
                            f"Unsafe path in TinyTeX archive: {member.filename}"
                        ) from exc
                zf.extractall(WORKSPACE)

            if zip_path.exists():
                zip_path.unlink()

            configure_latex_path()
            tlmgr = shutil.which("tlmgr")
            if tlmgr:
                self.log_from_worker("Installing dvisvgm and standalone LaTeX packages...\n")
                result = subprocess.run(
                    [tlmgr, "install", "dvisvgm", "standalone", "preview", "amsmath", "amsfonts", "amssymb"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                if result.returncode:
                    self.log_from_worker(
                        f"TeX package setup returned code {result.returncode}.\n{result.stdout or ''}"
                    )

            self.ui_events.put(("latex", None))
            self.ui_events.put(("status", ("Status: TinyTeX setup finished", "#2ecc71")))
            self.ui_events.put(("install_done", True))
            self.log_from_worker("Portable TinyTeX installation finished.\n")
        except Exception as exc:
            self.log_from_worker(f"TinyTeX installation failed: {exc}\n")
            self.ui_events.put(("status", ("Status: TinyTeX installation failed", "#e74c3c")))
            self.ui_events.put(("install_done", False))
            if zip_path.exists():
                zip_path.unlink()

    # =========================================================================
    # MANIM RENDER PIPELINE
    # =========================================================================
    def start_render(self, quality_args):
        if self.active_process and self.active_process.poll() is None:
            return
        self.set_buttons_state("disabled")
        self.lbl_status.configure(text="Status: Rendering...", text_color="#f39c12")
        self.log_box.delete("0.0", "end")

        code = self.textbox.get("0.0", "end")
        try:
            SCRIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
            SCRIPT_PATH.write_text(code, encoding="utf-8")
        except OSError as exc:
            self.append_log(f"Could not save scene script: {exc}\n")
            self.lbl_status.configure(text="Status: Could not save scene", text_color="#e74c3c")
            self.set_buttons_state("normal")
            return

        match = re.search(r"class\s+([A-Za-z0-9_]+)\s*\([\w\s,]*Scene[\w\s,]*\):", code)
        scene_name = match.group(1) if match else ""
        use_opengl = self.use_opengl_var.get()

        threading.Thread(
            target=self.run_manim,
            args=(quality_args, scene_name, use_opengl),
            daemon=True,
        ).start()

    def stop_render(self):
        if self.active_process and self.active_process.poll() is None:
            self.active_process.terminate()
            self.append_log("\n[Render cancelled by user]\n")

    def run_manim(self, quality_args, scene_name, use_opengl):
        cmd = [sys.executable, "-m", "manim", str(SCRIPT_PATH)]
        if scene_name:
            cmd.append(scene_name)
        cmd.extend(quality_args)
        if use_opengl:
            cmd.extend(["--renderer=opengl", "--write_to_movie"])
        cmd.extend(["--media_dir", str(WORKSPACE / "media")])

        try:
            process = subprocess.Popen(
                cmd,
                cwd=WORKSPACE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            self.active_process = process
            if process.stdout is not None:
                for line in process.stdout:
                    self.log_from_worker(line)
            return_code = process.wait()
        except OSError as exc:
            self.log_from_worker(f"Could not start Manim: {exc}\n")
            return_code = 1
        finally:
            self.active_process = None
        self.ui_events.put(("render_done", return_code == 0))

    def on_render_finished(self, success):
        if success:
            self.lbl_status.configure(text="Status: Render Complete", text_color="#2ecc71")
        else:
            self.lbl_status.configure(text="Status: Render Stopped / Failed", text_color="#e74c3c")

        self.set_buttons_state("normal")
        self.refresh_video_list()

    def open_video(self, video_path):
        try:
            if sys.platform == "win32":
                os.startfile(str(video_path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(video_path)])
            else:
                subprocess.Popen(["xdg-open", str(video_path)])
        except OSError as exc:
            self.append_log(f"Could not open video: {exc}\n")

    def close(self):
        self.closing = True
        if self.active_process and self.active_process.poll() is None:
            self.active_process.terminate()
        self.destroy()

    def refresh_video_list(self):
        for widget in self.video_list_frame.winfo_children():
            widget.destroy()

        media_dir = WORKSPACE / "media" / "videos"
        if not media_dir.exists():
            return

        videos = []
        for video in media_dir.rglob("*.mp4"):
            if "partial_movie_files" in video.parts:
                continue
            try:
                videos.append((video.stat().st_mtime, video))
            except OSError:
                continue
        videos.sort(key=lambda item: item[0], reverse=True)

        for idx, (_, video_path) in enumerate(videos):
            row_frame = ctk.CTkFrame(self.video_list_frame, fg_color="transparent")
            row_frame.grid(row=idx, column=0, sticky="ew", pady=2)
            row_frame.grid_columnconfigure(0, weight=1)

            quality_tag = video_path.parent.name
            size_mb = video_path.stat().st_size / (1024 * 1024)
            lbl_name = ctk.CTkLabel(
                row_frame,
                text=f"{video_path.name} [{quality_tag} • {size_mb:.1f} MB]",
                anchor="w",
            )
            lbl_name.grid(row=0, column=0, sticky="w", padx=5)

            btn_play = ctk.CTkButton(
                row_frame,
                text="Play",
                width=55,
                height=24,
                command=lambda p=video_path: self.open_video(p),
            )
            btn_play.grid(row=0, column=1, sticky="e", padx=5)


if __name__ == "__main__":
    app = ManimStudio()
    app.mainloop()