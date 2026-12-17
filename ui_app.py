#!/usr/bin/env python3
"""
JARVIS UI - modern desktop shell.
"""

import ctypes
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox


class FocusOverlay:
    def __init__(self, root):
        self.root = root
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg="magenta")
        try:
            self.window.wm_attributes("-transparentcolor", "magenta")
        except Exception:
            pass
        width = root.winfo_screenwidth()
        height = root.winfo_screenheight()
        self.window.geometry(f"{width}x{height}+0+0")
        self.canvas = tk.Canvas(self.window, bg="magenta", highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self._make_click_through()

    def _make_click_through(self):
        try:
            self.window.update_idletasks()
            hwnd = self.window.winfo_id()
            gwl_exstyle = -20
            ws_ex_layered = 0x00080000
            ws_ex_transparent = 0x00000020
            style = ctypes.windll.user32.GetWindowLongW(hwnd, gwl_exstyle)
            ctypes.windll.user32.SetWindowLongW(
                hwnd,
                gwl_exstyle,
                style | ws_ex_layered | ws_ex_transparent,
            )
        except Exception:
            pass

    def show_box(self, box):
        if not box:
            self.hide()
            return
        x = int(box.get("x", 0))
        y = int(box.get("y", 0))
        width = max(1, int(box.get("width", 1)))
        height = max(1, int(box.get("height", 1)))
        label = str(box.get("label", "") or "").strip()
        self.canvas.delete("all")
        self.canvas.create_rectangle(x, y, x + width, y + height, outline="#7dd3fc", width=3)
        if label:
            self.canvas.create_text(
                x + 8,
                max(14, y - 10),
                text=label,
                anchor="w",
                fill="#7dd3fc",
                font=("Segoe UI", 10, "bold"),
            )
        self.window.deiconify()
        self.window.lift()

    def hide(self):
        self.canvas.delete("all")
        self.window.withdraw()


class JARVISUI:
    COLORS = {
        "bg": "#0f1117",
        "sidebar": "#151821",
        "panel": "#181c25",
        "panel_alt": "#1e2430",
        "composer": "#121722",
        "border": "#2a3140",
        "text": "#eef2f8",
        "muted": "#8d97a8",
        "faint": "#596273",
        "accent": "#7dd3fc",
        "accent_2": "#a7f3d0",
        "danger": "#fca5a5",
        "warn": "#fcd34d",
        "user_bg": "#1f2937",
        "assistant_bg": "#151b27",
        "step_bg": "#111827",
    }

    def __init__(self, root):
        self.root = root
        self.root.title("JARVIS")
        self.root.geometry("1080x720")
        self.root.minsize(900, 600)
        self.root.configure(bg=self.COLORS["bg"])
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.agent = None
        self.overlay = None
        self.messages = []
        self.attachments = []
        self.force_search = tk.BooleanVar(value=False)
        self.speech_on = tk.BooleanVar(value=True)
        self.live_ui = tk.BooleanVar(value=False)
        self.busy = False
        self.agent_ready = False
        self.response_queue = queue.Queue()
        self.typing_queue = []
        self.typing_active = False
        self.current_stream = None
        self.request_started_at = 0.0
        self.activity_tick = 0
        self.activity_job = None

        self._stream_widget_open = False
        self.setup_ui()
        self.check_queue()
        self.refresh_overlay()
        self.start_agent_loader()

    def setup_ui(self):
        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

        self.sidebar = tk.Frame(self.root, bg=self.COLORS["sidebar"], width=260)
        self.sidebar.grid(row=0, column=0, sticky="ns")
        self.sidebar.grid_propagate(False)

        self.main = tk.Frame(self.root, bg=self.COLORS["bg"])
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(1, weight=1)

        self.build_sidebar()
        self.build_topbar()
        self.build_chat()
        self.build_composer()

        self.overlay = FocusOverlay(self.root)
        self.add_message("JARVIS", "Starting the local Jarvis engine.", stream=True)
        self.add_message("JARVIS", "Normal mode uses direct actions first. Turn on Live UI only for mouse-driven screen navigation.", stream=True)

    def build_sidebar(self):
        tk.Label(
            self.sidebar,
            text="JARVIS",
            bg=self.COLORS["sidebar"],
            fg=self.COLORS["text"],
            font=("Segoe UI", 21, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=22, pady=(24, 0))
        tk.Label(
            self.sidebar,
            text="desktop automation agent",
            bg=self.COLORS["sidebar"],
            fg=self.COLORS["muted"],
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill=tk.X, padx=22, pady=(0, 22))

        status_card = tk.Frame(self.sidebar, bg=self.COLORS["panel"], highlightthickness=1, highlightbackground=self.COLORS["border"])
        status_card.pack(fill=tk.X, padx=16, pady=(0, 16))
        self.status_dot = tk.Label(status_card, text="●", bg=self.COLORS["panel"], fg=self.COLORS["warn"], font=("Segoe UI", 12))
        self.status_dot.grid(row=0, column=0, padx=(12, 6), pady=(12, 2), sticky="w")
        self.status_label = tk.Label(
            status_card,
            text="Booting",
            bg=self.COLORS["panel"],
            fg=self.COLORS["text"],
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self.status_label.grid(row=0, column=1, padx=(0, 12), pady=(12, 2), sticky="ew")
        self.model_label = tk.Label(
            status_card,
            text="Loading Python engine...",
            bg=self.COLORS["panel"],
            fg=self.COLORS["muted"],
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            anchor="w",
            wraplength=205,
        )
        self.model_label.grid(row=1, column=0, columnspan=2, padx=12, pady=(0, 12), sticky="ew")
        status_card.grid_columnconfigure(1, weight=1)

        self.new_button = self.make_button(self.sidebar, "New Chat", self.clear_chat, "primary")
        self.new_button.pack(fill=tk.X, padx=16, pady=(0, 8))
        self.voice_button = self.make_button(self.sidebar, "Voice", self.start_voice_input)
        self.voice_button.pack(fill=tk.X, padx=16, pady=4)
        self.stop_button = self.make_button(self.sidebar, "Stop", self.stop_task, "danger")
        self.stop_button.pack(fill=tk.X, padx=16, pady=4)

        tk.Frame(self.sidebar, bg=self.COLORS["border"], height=1).pack(fill=tk.X, padx=16, pady=18)

        self.force_search_check = self.make_check(self.sidebar, "Force web search", self.force_search)
        self.force_search_check.pack(fill=tk.X, padx=18, pady=5)
        self.speech_check = self.make_check(self.sidebar, "Speak replies", self.speech_on)
        self.speech_check.pack(fill=tk.X, padx=18, pady=5)
        self.live_check = self.make_check(self.sidebar, "Live UI mouse mode", self.live_ui, self.apply_live_ui_toggle)
        self.live_check.pack(fill=tk.X, padx=18, pady=5)

        tk.Frame(self.sidebar, bg=self.COLORS["border"], height=1).pack(fill=tk.X, padx=16, pady=18)

        self.memory_button = self.make_button(self.sidebar, "Show Memory", self.show_memory)
        self.memory_button.pack(fill=tk.X, padx=16, pady=4)

        self.sidebar_hint = tk.Label(
            self.sidebar,
            text="Enter sends. Shift+Enter adds a new line.",
            bg=self.COLORS["sidebar"],
            fg=self.COLORS["faint"],
            font=("Segoe UI", 8),
            wraplength=210,
            justify=tk.LEFT,
            anchor="sw",
        )
        self.sidebar_hint.pack(side=tk.BOTTOM, fill=tk.X, padx=18, pady=18)

    def build_topbar(self):
        topbar = tk.Frame(self.main, bg=self.COLORS["bg"])
        topbar.grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 10))
        topbar.grid_columnconfigure(0, weight=1)

        tk.Label(
            topbar,
            text="Workspace",
            bg=self.COLORS["bg"],
            fg=self.COLORS["text"],
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self.indicator = tk.Label(
            topbar,
            text="Starting...",
            bg=self.COLORS["bg"],
            fg=self.COLORS["muted"],
            font=("Segoe UI", 9),
            anchor="e",
        )
        self.indicator.grid(row=0, column=1, sticky="e")

    def build_chat(self):
        chat_shell = tk.Frame(self.main, bg=self.COLORS["panel"], highlightthickness=1, highlightbackground=self.COLORS["border"])
        chat_shell.grid(row=1, column=0, sticky="nsew", padx=22, pady=(0, 14))
        chat_shell.grid_columnconfigure(0, weight=1)
        chat_shell.grid_rowconfigure(0, weight=1)

        self.chat_display = tk.Text(
            chat_shell,
            wrap=tk.WORD,
            bg=self.COLORS["panel"],
            fg=self.COLORS["text"],
            insertbackground=self.COLORS["text"],
            selectbackground="#334155",
            relief=tk.FLAT,
            bd=0,
            padx=22,
            pady=20,
            font=("Segoe UI", 10),
            undo=False,
        )
        self.chat_display.grid(row=0, column=0, sticky="nsew")
        scrollbar = tk.Scrollbar(chat_shell, command=self.chat_display.yview, bg=self.COLORS["panel"], troughcolor=self.COLORS["panel"])
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.chat_display.configure(yscrollcommand=scrollbar.set, state=tk.DISABLED)
        self.configure_chat_tags()

    def build_composer(self):
        composer = tk.Frame(self.main, bg=self.COLORS["composer"], highlightthickness=1, highlightbackground=self.COLORS["border"])
        composer.grid(row=2, column=0, sticky="ew", padx=22, pady=(0, 20))
        composer.grid_columnconfigure(0, weight=1)

        self.input_entry = tk.Text(
            composer,
            height=3,
            wrap=tk.WORD,
            bg=self.COLORS["composer"],
            fg=self.COLORS["text"],
            insertbackground=self.COLORS["text"],
            selectbackground="#334155",
            relief=tk.FLAT,
            bd=0,
            padx=14,
            pady=12,
            font=("Segoe UI", 10),
        )
        self.input_entry.grid(row=0, column=0, sticky="ew", padx=(10, 8), pady=10)
        self.input_entry.bind("<Return>", self.on_enter)
        self.input_entry.focus_set()

        actions = tk.Frame(composer, bg=self.COLORS["composer"])
        actions.grid(row=0, column=1, sticky="e", padx=(0, 10), pady=10)
        self.attach_button = self.make_button(actions, "Attach", self.attach_files)
        self.attach_button.pack(side=tk.LEFT, padx=(0, 8))
        self.send_button = self.make_button(actions, "Send", self.send_command, "primary")
        self.send_button.pack(side=tk.LEFT)

    def configure_chat_tags(self):
        base = ("Segoe UI", 10)
        mono = ("Consolas", 9)
        self.chat_display.tag_configure("sender_user", foreground=self.COLORS["accent"], font=("Segoe UI", 9, "bold"), spacing1=12)
        self.chat_display.tag_configure("sender_assistant", foreground=self.COLORS["accent_2"], font=("Segoe UI", 9, "bold"), spacing1=12)
        self.chat_display.tag_configure("sender_warn", foreground=self.COLORS["warn"], font=("Segoe UI", 9, "bold"), spacing1=12)
        self.chat_display.tag_configure("sender_error", foreground=self.COLORS["danger"], font=("Segoe UI", 9, "bold"), spacing1=12)
        self.chat_display.tag_configure("body_user", foreground=self.COLORS["text"], background=self.COLORS["user_bg"], font=base, lmargin1=16, lmargin2=16, rmargin=90, spacing1=5, spacing3=10)
        self.chat_display.tag_configure("body_assistant", foreground=self.COLORS["text"], background=self.COLORS["assistant_bg"], font=base, lmargin1=16, lmargin2=16, rmargin=90, spacing1=5, spacing3=10)
        self.chat_display.tag_configure("body_step", foreground="#d1d5db", background=self.COLORS["step_bg"], font=mono, lmargin1=16, lmargin2=16, rmargin=90, spacing1=5, spacing3=10)
        self.chat_display.tag_configure("body_warn", foreground=self.COLORS["text"], background="#2a2111", font=base, lmargin1=16, lmargin2=16, rmargin=90, spacing1=5, spacing3=10)
        self.chat_display.tag_configure("body_error", foreground=self.COLORS["text"], background="#2b1518", font=base, lmargin1=16, lmargin2=16, rmargin=90, spacing1=5, spacing3=10)

    def make_button(self, parent, text, command, variant="secondary"):
        if variant == "primary":
            bg = "#2563eb"
            hover = "#1d4ed8"
            fg = "#ffffff"
        elif variant == "danger":
            bg = "#3b1f25"
            hover = "#5b2730"
            fg = "#fecdd3"
        else:
            bg = self.COLORS["panel_alt"]
            hover = "#273244"
            fg = self.COLORS["text"]
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground=fg,
            relief=tk.FLAT,
            bd=0,
            padx=14,
            pady=9,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        button.bind("<Enter>", lambda _e: button.configure(bg=hover) if str(button["state"]) != "disabled" else None)
        button.bind("<Leave>", lambda _e: button.configure(bg=bg) if str(button["state"]) != "disabled" else None)
        return button

    def make_check(self, parent, text, variable, command=None):
        return tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            command=command,
            bg=self.COLORS["sidebar"],
            fg=self.COLORS["text"],
            activebackground=self.COLORS["sidebar"],
            activeforeground=self.COLORS["text"],
            selectcolor=self.COLORS["panel"],
            relief=tk.FLAT,
            bd=0,
            anchor="w",
            font=("Segoe UI", 9),
        )

    def start_agent_loader(self):
        self.set_controls_enabled(False)
        thread = threading.Thread(target=self.init_agent_background, daemon=True)
        thread.start()

    def init_agent_background(self):
        try:
            from jarvis import JarvisAgent

            agent = JarvisAgent("config.json")
            self.response_queue.put({"_event": "agent_ready", "agent": agent})
        except Exception as exc:
            self.response_queue.put({"_event": "agent_error", "message": str(exc)})

    def status_text(self, state="Ready"):
        if not self.agent:
            return state
        live = "on" if self.live_ui.get() else "off"
        return f"{state} | {self.agent.ai_provider}/{self.agent.ai_model} | Live UI {live}"

    def set_controls_enabled(self, enabled):
        state = tk.NORMAL if enabled else tk.DISABLED
        for widget in (
            self.send_button,
            self.attach_button,
            self.voice_button,
            self.stop_button,
            self.memory_button,
            self.force_search_check,
            self.speech_check,
            self.live_check,
        ):
            try:
                widget.configure(state=state)
            except Exception:
                pass
        if not enabled:
            self.input_entry.configure(state=tk.DISABLED)
        else:
            self.input_entry.configure(state=tk.NORMAL)

    def set_status(self, label, detail="", color=None):
        self.status_label.configure(text=label)
        self.status_dot.configure(fg=color or self.COLORS["accent_2"])
        if detail:
            self.model_label.configure(text=detail)
        self.indicator.configure(text=label)

    def set_indicator(self, text):
        self.indicator.configure(text=text)

    def add_message(self, sender, message, stream=False):
        rendered = str(message or "")
        if sender in {"You", "Voice"} and self.agent:
            try:
                rendered = self.agent.sanitize_user_display(rendered)
            except Exception:
                pass
        if stream:
            self.root.after(0, lambda: self.enqueue_stream_message(sender, rendered))
        else:
            self.root.after(0, lambda: self.insert_message(sender, rendered))

    def tag_names_for_sender(self, sender):
        key = (sender or "").lower()
        if key in {"you", "voice"}:
            return "sender_user", "body_user"
        if key in {"warn", "warning"}:
            return "sender_warn", "body_warn"
        if key in {"error"}:
            return "sender_error", "body_error"
        if key in {"step", "trace", "plan"}:
            return "sender_assistant", "body_step"
        if key in {"ok"}:
            return "sender_assistant", "body_assistant"
        return "sender_assistant", "body_assistant"

    def text_write(self, callback, keep_open=False):
        self.chat_display.configure(state=tk.NORMAL)
        callback()
        if keep_open:
            self._stream_widget_open = True
        else:
            self.chat_display.configure(state=tk.DISABLED)
            self._stream_widget_open = False
        self.chat_display.see(tk.END)

    def _stream_close(self):
        if self._stream_widget_open:
            self.chat_display.configure(state=tk.DISABLED)
            self._stream_widget_open = False
            self.chat_display.see(tk.END)

    def insert_message(self, sender, message):
        sender_tag, body_tag = self.tag_names_for_sender(sender)

        def _write():
            self.chat_display.insert(tk.END, f"\n{sender}\n", sender_tag)
            self.chat_display.insert(tk.END, f"{message}\n", body_tag)

        self.text_write(_write)

    def enqueue_stream_message(self, sender, message):
        self.typing_queue.append((sender, message))
        if not self.typing_active:
            self.start_next_stream()

    def start_next_stream(self):
        if not self.typing_queue:
            self.typing_active = False
            if not self.busy:
                self.set_indicator("Ready")
            return
        self.typing_active = True
        sender, message = self.typing_queue.pop(0)
        sender_tag, body_tag = self.tag_names_for_sender(sender)

        def _write_header():
            self.chat_display.insert(tk.END, f"\n{sender}\n", sender_tag)

        self.text_write(_write_header, keep_open=True)
        self.current_stream = {
            "text": message,
            "offset": 0,
            "body_tag": body_tag,
        }
        self.set_indicator("Typing...")
        self.type_next_chunk()

    def type_next_chunk(self):
        stream = self.current_stream
        if not stream:
            self._stream_close()
            self.start_next_stream()
            return
        text = stream["text"]
        offset = int(stream["offset"])
        if offset >= len(text):
            self.chat_display.configure(state=tk.NORMAL)
            self.chat_display.insert(tk.END, "\n", stream["body_tag"])
            self._stream_close()
            self.current_stream = None
            self.root.after(20, self.start_next_stream)
            return
        remaining = len(text) - offset
        # B79: per-chunk Tk layout cost grows with total widget
        # content, so long messages inserted 120 chars at a time
        # effectively never finish rendering (~0.5 s per chunk at
        # ~14 KB of chat). Very long texts stream in big chunks.
        if len(text) >= 20000:
            chunk_size = 4000
        elif len(text) >= 400:
            chunk_size = 120
        else:
            chunk_size = 60
        chunk = text[offset:offset + min(chunk_size, remaining)]
        self.chat_display.configure(state=tk.NORMAL)
        self.chat_display.insert(tk.END, chunk, stream["body_tag"])
        self.chat_display.see(tk.END)
        stream["offset"] = offset + len(chunk)
        self.root.after(1, self.type_next_chunk)

    def on_enter(self, event):
        if event.state & 0x0001:
            return None
        self.send_command()
        return "break"

    def apply_live_ui_toggle(self):
        enabled = bool(self.live_ui.get())
        if self.agent:
            self.agent.set_live_navigation_mode(enabled)
            self.agent.set_live_navigation_voice(self.speech_on.get())
        state = "Live UI mouse mode is on." if enabled else "Live UI mouse mode is off."
        self.add_message("JARVIS", state, stream=True)
        self.set_status("Ready", self.status_text("Ready"))

    def refresh_overlay(self):
        delay_ms = 1000
        try:
            live_active = bool(self.agent and self.live_ui.get())
            if live_active and self.overlay:
                delay_ms = 200
                box = self.agent.get_live_focus_box()
                if box:
                    self.overlay.show_box(box)
                else:
                    self.overlay.hide()
            elif self.overlay:
                self.overlay.hide()
        except Exception:
            pass
        self.root.after(delay_ms, self.refresh_overlay)

    def send_command(self):
        if not self.agent_ready or not self.agent:
            self.add_message("Warn", "Jarvis is still starting. Try again in a moment.", stream=True)
            return
        command = self.input_entry.get("1.0", tk.END).strip()
        if not command or self.busy:
            return

        self.input_entry.delete("1.0", tk.END)
        # Set agent properties safely - if these fail, we still want to try processing the command
        try:
            self.agent.set_live_navigation_mode(self.live_ui.get())
            self.agent.set_live_navigation_voice(self.speech_on.get())
        except Exception as e:
            self.add_message("Warn", f"Failed to set navigation properties: {e}", stream=True)
        if self.force_search.get():
            command = f"Please use web research for this task.\n{command}"
        if self.attachments:
            command += "\nAttachments:\n" + "\n".join(self.attachments)
            self.attachments.clear()
        self.add_message("You", command)
        self.start_activity("Working")
        thread = threading.Thread(target=self.process_background, args=(command,), daemon=True)
        thread.start()

    def start_voice_input(self):
        if not self.agent_ready or not self.agent:
            self.add_message("Warn", "Jarvis is still starting. Try again in a moment.", stream=True)
            return
        if self.busy:
            return
        # Set agent properties safely - if these fail, we still want to try processing the voice input
        try:
            self.agent.set_live_navigation_mode(self.live_ui.get())
            self.agent.set_live_navigation_voice(self.speech_on.get())
        except Exception as e:
            self.add_message("Warn", f"Failed to set navigation properties: {e}", stream=True)
        self.start_activity("Listening")
        thread = threading.Thread(target=self.voice_background, daemon=True)
        thread.start()

    def start_activity(self, label):
        self.busy = True
        self.request_started_at = time.time()
        self.activity_tick = 0
        self.set_controls_enabled(False)
        self.stop_button.configure(state=tk.NORMAL)
        self.set_status(label, self.status_text(label), self.COLORS["warn"])
        self.pulse_activity()

    def pulse_activity(self):
        if not self.busy:
            return
        elapsed = int(time.time() - self.request_started_at)
        phases = [
            "Understanding request",
            "Checking direct actions",
            "Planning safe steps",
            "Running task",
            "Waiting for result",
        ]
        phase = phases[self.activity_tick % len(phases)]
        self.activity_tick += 1
        self.set_indicator(f"{phase} ({elapsed}s)")
        self.activity_job = self.root.after(1200, self.pulse_activity)

    def finish_activity(self):
        self.busy = False
        if self.activity_job:
            try:
                self.root.after_cancel(self.activity_job)
            except Exception:
                pass
            self.activity_job = None
        self.set_controls_enabled(self.agent_ready)
        self.set_status("Ready", self.status_text("Ready"), self.COLORS["accent_2"])
        self.input_entry.focus_set()

    def voice_background(self):
        try:
            result = self.agent.handle_voice_input(timeout=8)
            self.response_queue.put(result)
        except Exception as exc:
            self.response_queue.put({
                "type": "error",
                "success": False,
                "message": f"Voice error: {exc}",
            })

    def process_background(self, command):
        try:
            result = self.agent.process_input(command)
            self.response_queue.put(result)
        except Exception as exc:
            self.response_queue.put({
                "type": "error",
                "success": False,
                "message": f"Error: {exc}",
            })

    def check_queue(self):
        try:
            while True:
                item = self.response_queue.get_nowait()
                if isinstance(item, dict) and item.get("_event"):
                    self.handle_event(item)
                else:
                    self.display_result(item)
        except queue.Empty:
            pass
        except Exception as e:
            # Log the error but keep the queue checking alive
            print(f"Error in check_queue: {e}")
        self.root.after(40 if self.busy else 120, self.check_queue)

    def handle_event(self, event):
        name = event.get("_event")
        if name == "agent_ready":
            self.agent = event.get("agent")
            # Only set agent_ready to True if we actually got an agent
            if self.agent is not None:
                self.agent_ready = True
                try:
                    self.live_ui.set(bool(getattr(self.agent, "live_navigation_only", False)))
                except Exception:
                    # If we can't get the live_navigation_only attribute, default to False
                    self.live_ui.set(False)
            else:
                self.agent_ready = False
                self.live_ui.set(False)
            detail = self.status_text("Ready")
            self.set_status("Ready", detail, self.COLORS["accent_2"])
            self.set_controls_enabled(self.agent is not None)
            self.add_message("JARVIS", "Engine ready. I will use deterministic actions first and model planning only when needed.", stream=True)
        elif name == "agent_error":
            agent_message = event.get("message", "Startup failed")
            self.agent_ready = False
            self.set_status("Error", agent_message, self.COLORS["danger"])
            self.add_message("Error", agent_message, stream=True)
            # The modal dialog must NOT run synchronously inside this branch:
            # tk.messagebox.showerror spins up a Tk sub-event-loop via
            # wait_window, which would let check_queue's after()-callback
            # fire and eat a queued agent_ready event from the loader
            # thread — flipping agent_ready back to True after we just set
            # it to False. Schedule it through after() so handle_event
            # returns with the agent_ready flag authoritative.
            try:
                self.root.after(
                    0,
                    lambda msg=agent_message: messagebox.showerror(
                        "JARVIS startup failed", msg
                    ),
                )
            except Exception:
                pass

    def display_result(self, result):
        self.finish_activity()
        if not isinstance(result, dict):
            return
        if result.get("_voice_input"):
            self.add_message("Voice", result.get("_voice_input"))
        if result.get("reply"):
            self.add_message("Reply", result.get("reply"), stream=True)

        if result.get("type") == "question":
            self.add_message("JARVIS", result.get("answer", "No answer."), stream=True)
        elif result.get("type") == "command":
            msg = result.get("message") or result.get("error") or ("Command completed." if result.get("success") else "Command failed.")
            self.add_message("OK" if result.get("success") else "Warn", msg, stream=True)
            if result.get("thought"):
                self.add_message("Plan", result.get("thought"), stream=True)
            detail_text = self.format_details(result.get("details", []))
            if detail_text:
                self.add_message("Trace", detail_text, stream=True)
        else:
            self.add_message("Error", result.get("message", "Error"), stream=True)

        if self.speech_on.get() and self.agent:
            try:
                line = self.agent.get_speech_line(result)
            except Exception:
                line = ""
            if line:
                threading.Thread(target=self.agent.speak, args=(line,), daemon=True).start()

    def format_details(self, details):
        if not details or not isinstance(details, (list, tuple)):
            return ""
        lines = []
        for detail in details[:8]:
            if not isinstance(detail, dict):
                continue
            status = "ok" if detail.get("success") else "fail"
            action = detail.get("action", "?")
            lines.append(f"- {action} [{status}]")
            if detail.get("error"):
                lines.append(f"  error: {detail['error']}")
            output = detail.get("output") or detail.get("message") or detail.get("found")
            if output:
                clean = str(output).strip()
                if len(clean) > 900:
                    clean = clean[:900].rstrip() + "..."
                for line in clean.splitlines()[:20]:
                    lines.append(f"  {line}")
        if len(details) > 8:
            lines.append(f"- {len(details) - 8} more step(s) hidden")
        return "\n".join(lines)

    def attach_files(self):
        files = filedialog.askopenfilenames(title="Select files")
        if files:
            self.attachments = list(files)
            self.add_message("Files", f"Attached {len(self.attachments)} file(s).", stream=True)

    def stop_task(self):
        try:
            if self.agent:
                self.agent.cancel()
            if self.overlay:
                self.overlay.hide()
            # B83 (Block 21): Stop cancelled the agent but never
            # halted the stream already rendering — a long result
            # kept typing to completion (~35 s for 100 KB) and the
            # "Stop requested." notice queued behind it. Drop the
            # pending stream so the halt is immediate; the
            # in-flight type_next_chunk callback tolerates a None
            # current_stream and moves on to the notice.
            self.typing_queue.clear()
            self.current_stream = None
            self._stream_close()
            self.add_message("Warn", "Stop requested.", stream=True)
            self.set_indicator("Stopping...")
            self.root.after(300, self._finish_cancel_if_still_busy)
        except Exception:
            pass

    def _finish_cancel_if_still_busy(self):
        if not self.busy:
            return
        if self.agent and self.agent._cancel_event.is_set():
            self.finish_activity()
            self.set_indicator("Cancelled")

    def save_memory(self):
        if not self.agent:
            return
        try:
            self.agent.save_memory()
        except Exception as e:
            self.add_message("Error", f"Memory save failed: {e}", stream=True)
            return
        self.add_message("Memory", "Memory saved.", stream=True)

    def load_memory(self):
        if not self.agent:
            return
        try:
            self.agent.load_memory()
        except Exception as e:
            self.add_message("Error", f"Memory load failed: {e}", stream=True)
            return
        self.add_message("Memory", "Memory loaded.", stream=True)

    def show_memory(self):
        if not self.agent:
            return
        try:
            memory_summary = self.agent._summarize_memory()
        except Exception as e:
            self.add_message("Error", f"Memory summary failed: {e}", stream=True)
            return
        self.add_message("Memory", memory_summary or "No memory summary yet.", stream=True)

    def clear_chat(self):
        self._stream_close()
        self.chat_display.configure(state=tk.NORMAL)
        self.chat_display.delete("1.0", tk.END)
        self.chat_display.configure(state=tk.DISABLED)
        self.typing_queue.clear()
        self.current_stream = None
        self.typing_active = False
        self.add_message("JARVIS", "Chat cleared. Jarvis is ready.", stream=True)

    def on_close(self):
        try:
            if self.overlay:
                self.overlay.hide()
            if self.agent:
                self.agent.shutdown()
        except Exception:
            pass
        self.root.destroy()


def _prepare_runtime():
    """Use one persistent settings directory, even when launched by a shortcut."""
    from pathlib import Path
    import sys
    from modules.settings import prepare_settings, SettingsError

    if getattr(sys, "frozen", False):
        directory = Path(sys.executable).absolute().parent
        bundle = Path(getattr(sys, "_MEIPASS", directory))
    else:
        directory = bundle = Path(__file__).resolve().parent
    try:
        os.chdir(directory)
        return prepare_settings(directory, bundle)
    except OSError as exc:
        raise SettingsError("Cannot open the JARVIS folder. Use a writable folder.") from exc


def _self_test():
    """Verify package imports, file controls and Tk without desktop automation."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from jarvis import JarvisAgent
    from jarvis_desktop import new_window
    from modules.kill_switch import open_kill_switch
    from modules.safety_gate import gate_plan
    import jarvis_task_runner

    with TemporaryDirectory() as scratch:
        switch = open_kill_switch({"kill_switch_file": "KILL"}, base_dir=scratch)
        switch.trigger_kill()
        if not switch.should_stop() or not (Path(scratch) / "KILL").is_file():
            raise RuntimeError("Stop file check failed")
        switch.clear_kill()
        switch.close()
        if not gate_plan([{"action": "launch_app"}]).needs_approval_for_step[0]:
            raise RuntimeError("Approval check failed")
    root = new_window()
    root.withdraw()
    root.update_idletasks()
    root.destroy()


def main():
    import sys
    from modules.settings import SettingsError

    testing = "--self-test" in sys.argv
    scheduled = "--task-runner" in sys.argv
    try:
        _prepare_runtime()
        if testing:
            _self_test()
            return
    except Exception as exc:
        if testing or scheduled:
            if sys.stderr is not None:
                print(f"JARVIS startup failed ({type(exc).__name__})", file=sys.stderr)
            raise SystemExit(1) from exc
        reason = str(exc) if isinstance(exc, SettingsError) else "Check the application folder."
        messagebox.showerror("JARVIS setup failed", reason)
        raise SystemExit(1) from exc
    if scheduled:
        sys.argv.remove("--task-runner")
        import jarvis_task_runner
        return jarvis_task_runner.main()

    from jarvis_desktop import new_window
    root = new_window()
    JARVISUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
