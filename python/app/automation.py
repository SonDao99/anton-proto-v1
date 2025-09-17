from pywinauto import mouse, keyboard
from pywinauto import Desktop, Application

def click_at(x: int, y: int) -> bool:
    mouse.click(button='left', coords=(x, y))
    return True

def type_text(text: str) -> bool:
    keyboard.send_keys(text, with_spaces=True)
    return True

def focus_by_title(title_substring: str) -> bool:
    desktop = Desktop(backend="uia")
    win = desktop.window(title_re=title_substring, found_index=0)
    if win.exists(timeout=2):
        win.set_focus()
        return True
    return False
