"""Launch an installed JARVIS desktop and retire its pending Tk callbacks on close."""

def cancel_window_jobs(root):
    """Cancel Python callbacks owned by this root before Tk removes their commands."""
    owned = set(getattr(root, "_tclCommands", None) or ())
    for token in root.tk.splitlist(root.tk.call("after", "info")):
        script, _ = root.tk.splitlist(root.tk.call("after", "info", token))
        if script in owned:
            root.after_cancel(token)


def new_window():
    import tkinter as tk

    class JarvisWindow(tk.Tk):
        def destroy(self):
            try:
                cancel_window_jobs(self)
            finally:
                super().destroy()

    return JarvisWindow()


def main():
    from ui_app import main as launch
    launch()


if __name__ == "__main__":
    main()
