import sys, os, time, threading, atexit, ctypes, socket, configparser, psutil, pystray, keyboard  # type: ignore
from PIL import Image, ImageDraw  # type: ignore
import win32api, win32gui  # type: ignore

# --------------------------
# Process Helpers
# --------------------------
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
PROCESS_TERMINATE = 0x0001
GA_ROOT = 2

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

def get_cursor_pos():
    pt = POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        return None, None
    return pt.x, pt.y

def get_top_level_window(hwnd):
    if not hwnd:
        return 0
    return user32.GetAncestor(hwnd, GA_ROOT) or hwnd

def get_process_id_from_point(x, y):
    pt = POINT(x, y)
    hwnd = user32.WindowFromPoint(pt)
    hwnd = get_top_level_window(hwnd)
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return hwnd, pid.value

def force_kill_process(pid):
    if pid == 0:
        return False
    handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
    if not handle:
        return False
    kernel32.TerminateProcess(handle, 0)
    kernel32.CloseHandle(handle)
    return True

# --------------------------
# Config
# --------------------------
APPDATA_DIR = os.path.join(os.environ.get("APPDATA", ""), "Windows_XKill")
CONFIG_PATH = os.path.join(APPDATA_DIR, "config.ini")
DEFAULT_HOTKEY = "alt+q"

def ensure_config_folder():
    os.makedirs(APPDATA_DIR, exist_ok=True)

def load_config():
    ensure_config_folder()
    cfg = {"hotkey": DEFAULT_HOTKEY, "notify_on_restore": True, "trayhidden": False}
    parser = configparser.ConfigParser()
    if os.path.exists(CONFIG_PATH):
        parser.read(CONFIG_PATH)
        if "settings" in parser:
            cfg["hotkey"] = parser["settings"].get("hotkey", DEFAULT_HOTKEY).strip()
            cfg["notify_on_restore"] = parser["settings"].getboolean("notify_on_restore", True)
            cfg["trayhidden"] = parser["settings"].getboolean("TrayHidden", False)
    return cfg

_config = load_config()
HOTKEY = _config["hotkey"]
NOTIFY_ON_RESTORE = _config["notify_on_restore"]
TRAY_HIDDEN = _config["trayhidden"]
last_config_time = os.path.getmtime(CONFIG_PATH) if os.path.exists(CONFIG_PATH) else None

# --------------------------
# Kill Mode & Fullscreen
# --------------------------
kill_mode_active = False
hotkey_enabled = True
fullscreen_warning_time = 0

def is_fullscreen_app_active():
    """Detect if the foreground window is fullscreen."""
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return False
        rect = win32gui.GetWindowRect(hwnd)
        width = rect[2] - rect[0]
        height = rect[3] - rect[1]
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
        return abs(width - screen_w) <= 2 and abs(height - screen_h) <= 2
    except Exception:
        return False

def reload_config_runtime(icon=None):
    """Reload config values at runtime (hotkey + trayhidden)."""
    global HOTKEY, NOTIFY_ON_RESTORE, TRAY_HIDDEN, _config, last_config_time
    try:
        new_cfg = load_config()
        HOTKEY = new_cfg["hotkey"]
        NOTIFY_ON_RESTORE = new_cfg["notify_on_restore"]
        TRAY_HIDDEN = new_cfg["trayhidden"]
        _config = new_cfg
        last_config_time = os.path.getmtime(CONFIG_PATH)
        if icon:
            icon.title = f"XKill - Hotkey: {HOTKEY}"
        ctypes.windll.user32.MessageBoxW(
            0, f"Config reloaded.\nHotkey is now: {HOTKEY}",
            "XKill", 0x40
        )
        return True
    except Exception as e:
        print(f"[!] Failed to reload config at runtime: {e}")
        return False

def kill_mode_loop(icon):
    global kill_mode_active, HOTKEY, last_config_time, fullscreen_warning_time
    current_pid = psutil.Process().pid
    AUTO_TIMEOUT = 10  # seconds before kill mode auto-deactivates

    while True:
        # If disabled, pause and skip waiting
        if not hotkey_enabled:
            time.sleep(0.3)
            continue

        # Reload config if changed
        if os.path.exists(CONFIG_PATH):
            new_time = os.path.getmtime(CONFIG_PATH)
            if last_config_time and new_time != last_config_time:
                reload_config_runtime(icon)

        # Wait for the active hotkey (with fullscreen check)
        try:
            while True:
                if not hotkey_enabled:
                    time.sleep(0.3)
                    continue

                # Detect fullscreen app
                if is_fullscreen_app_active():
                    if time.time() - fullscreen_warning_time > 5:
                        print("[!] Fullscreen detected — press the hotkey twice to confirm kill mode.")
                        fullscreen_warning_time = time.time()

                    if keyboard.is_pressed(HOTKEY):
                        time.sleep(0.25)
                        if keyboard.is_pressed(HOTKEY):
                            break  # confirmed double-press
                    time.sleep(0.1)
                    continue

                # Normal activation outside fullscreen
                if keyboard.is_pressed(HOTKEY):
                    break
                time.sleep(0.05)
        except KeyboardInterrupt:
            continue

        # Ignore activation if disabled mid-wait
        if not hotkey_enabled:
            continue

        # --- Enter Kill Mode ---
        kill_mode_active = True
        kill_start_time = time.time()
        print("[*] Kill mode activated.")

        while kill_mode_active:
            # Auto timeout
            if time.time() - kill_start_time > AUTO_TIMEOUT:
                print("[*] Kill mode timed out — returning to idle.")
                kill_mode_active = False
                break

            if keyboard.is_pressed("esc"):
                print("[*] Kill mode cancelled.")
                kill_mode_active = False
                break

            if user32.GetAsyncKeyState(0x01) & 0x8000:
                x, y = get_cursor_pos()
                hwnd, pid = get_process_id_from_point(x, y)
                if pid and pid != current_pid:
                    print(f"[*] Terminating PID {pid}")
                    force_kill_process(pid)
                kill_mode_active = False
                break

            time.sleep(0.01)

# --------------------------
# Single Instance & Restore
# --------------------------
HOST, PORT = "127.0.0.1", 56789

def listen_for_commands(icon):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((HOST, PORT))
    except OSError:
        return
    s.listen(1)
    while True:
        conn, _ = s.accept()
        data = conn.recv(1024).decode().strip()
        if data == "SHOW_TRAY":
            icon.visible = True
            if NOTIFY_ON_RESTORE:
                ctypes.windll.user32.MessageBoxW(
                    0, "XKill is already running.\nTray restored.",
                    "XKill", 0x40
                )
        conn.close()

def send_restore_command():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect((HOST, PORT))
        s.sendall(b"SHOW_TRAY")
        s.close()
        return True
    except:
        return False

# --------------------------
# Tray Menu
# --------------------------
def create_image():
    img = Image.new('RGBA', (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([(4, 16), (28, 16)], fill=(255, 0, 0), width=3)
    d.line([(16, 4), (16, 28)], fill=(255, 0, 0), width=3)
    d.ellipse([(13, 13), (19, 19)], fill=(255, 0, 0))
    return img

def on_disable(icon, item):
    global hotkey_enabled
    hotkey_enabled = not hotkey_enabled
    icon.update_menu()
    state = "disabled" if not hotkey_enabled else "enabled"
    print(f"[*] Hotkey {state}.")

def disable_checked(item):
    return not hotkey_enabled

def on_hide(icon, item):
    icon.visible = False

def on_configure(icon, item):
    ctypes.windll.user32.MessageBoxW(0, "Configure not implemented.", "XKill", 0x40)

def on_about(icon, item):
    ctypes.windll.user32.MessageBoxW(0, "XKill - Windows process killer", "About", 0x40)

def on_open_ini(icon, item):
    if os.path.exists(CONFIG_PATH):
        os.startfile(CONFIG_PATH)
    else:
        with open(CONFIG_PATH, "w") as f:
            f.write("[settings]\nhotkey=alt+q\nnotify_on_restore=true\nTrayHidden=False\n")
        os.startfile(CONFIG_PATH)

def on_restart(icon, item):
    if not reload_config_runtime(icon):
        icon.stop()
        python = sys.executable
        os.execl(python, python, *sys.argv)

def on_exit(icon, item):
    icon.stop()
    sys.exit(0)

def setup_tray():
    tooltip = f"XKill - Hotkey: {HOTKEY}"
    icon = pystray.Icon("XKill", create_image(), tooltip)

    icon.menu = pystray.Menu(
        pystray.MenuItem("Disable hotkey", on_disable, checked=disable_checked),
        pystray.MenuItem("Hide tray", on_hide),
        pystray.MenuItem("Configure...", on_configure),
        pystray.MenuItem("About", on_about),
        pystray.MenuItem("Open ini file", on_open_ini),
        pystray.MenuItem("Restart XKill", on_restart),
        pystray.MenuItem("Exit", on_exit)
    )

    threading.Thread(target=kill_mode_loop, args=(icon,), daemon=True).start()
    threading.Thread(target=listen_for_commands, args=(icon,), daemon=True).start()

    if not TRAY_HIDDEN:
        icon.run()
    else:
        threading.Thread(target=icon.run, daemon=True).start()

if __name__ == "__main__":
    if send_restore_command():
        sys.exit(0)
    setup_tray()
