import os
from lib.data.sophia_db import load_text_document, save_text_document

THEME_FILE = "data/settings/active_theme.txt"

def get_theme():
    return load_text_document(THEME_FILE, "theme.css")

def set_theme(theme_name):
    save_text_document(THEME_FILE, theme_name)
