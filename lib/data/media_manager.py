import os
import json
import time
import logging
from lib.data.sophia_db import load_json_document, save_json_document

# Add Intermediarium cache
try:
    from Intermediarium import Cache
    _cache_available = True
except ImportError:
    _cache_available = False


class MediaManager:
    def __init__(self, base_path):
        self.base_path = base_path
        self.upload_dir = os.path.join(base_path, "data", "uploads")
        self.usage_file = os.path.join(base_path, "data", "media_usage.json")

        if not os.path.exists(self.upload_dir):
            os.makedirs(self.upload_dir)

        if not os.path.exists(os.path.dirname(self.usage_file)):
            os.makedirs(os.path.dirname(self.usage_file))

        if load_json_document(self.usage_file, None) is None:
            save_json_document(self.usage_file, {})
        
        # Initialize cache for media usage (10 minute TTL)
        if _cache_available:
            self._media_cache = Cache(maxsize=100, policy='lru', ttl=600)
        else:
            self._media_cache = None

    # ---------------------------------------------------------
    # INTERN
    # ---------------------------------------------------------

    def _load_usage(self):
        try:
            return load_json_document(self.usage_file, {})
        except json.JSONDecodeError:
            logging.getLogger(__name__).exception("Invalid media usage JSON document")
            return {}

    def _save_usage(self, data):
        save_json_document(self.usage_file, data)

    # ---------------------------------------------------------
    # DATEILISTE + USAGE
    # ---------------------------------------------------------

    def get_usage_summary(self):
        """Get media usage summary (cached)"""
        # Check cache first
        if self._media_cache is not None:
            cached_summary = self._media_cache.get('usage_summary')
            if cached_summary is not None:
                return cached_summary
        
        usage = self._load_usage()
        files = []

        for filename in os.listdir(self.upload_dir):
            path = os.path.join(self.upload_dir, filename)

            if not os.path.isfile(path):
                continue

            size = os.path.getsize(path)
            ext = filename.split(".")[-1].lower() if "." in filename else ""

            files.append({
                "filename": filename,
                "path": path,
                "size": size,
                "usage_count": usage.get(filename, {}).get("count", 0),
                "is_image": ext in ["png", "jpg", "jpeg", "gif", "webp"],
                "is_video": ext in ["mp4", "mov", "webm", "avi", "wmv"],
                "is_audio": ext in ["mp3", "wav", "ogg", "m4a"],
                "is_document": ext in ["pdf", "docx", "txt"]
            })

        # Cache the result
        if self._media_cache is not None:
            self._media_cache.set('usage_summary', files)
        
        return files
    
    def clear_cache(self):
        """Clear media cache manually"""
        if self._media_cache is not None:
            self._media_cache.clear()

    # ---------------------------------------------------------
    # EINZELDATEI
    # ---------------------------------------------------------

    def get_file_info(self, filename):
        path = os.path.join(self.upload_dir, filename)

        if not os.path.exists(path):
            return None

        usage = self._load_usage()
        size = os.path.getsize(path)
        ext = filename.split(".")[-1].lower() if "." in filename else ""

        return {
            "filename": filename,
            "path": path,
            "size": size,
            "usage_count": usage.get(filename, {}).get("count", 0),
            "usage": usage.get(filename, {}).get("items", []),
            "is_image": ext in ["png", "jpg", "jpeg", "gif", "webp"],
            "is_video": ext in ["mp4", "mov", "webm", "avi", "wmv"],
            "is_audio": ext in ["mp3", "wav", "ogg", "m4a"],
            "is_document": ext in ["pdf", "docx", "txt"]
        }

    # ---------------------------------------------------------
    # DELETE
    # ---------------------------------------------------------

    def delete_file(self, filename):
        path = os.path.join(self.upload_dir, filename)

        if not os.path.exists(path):
            return False, "Datei existiert nicht"

        try:
            os.remove(path)
        except Exception as e:
            return False, f"Fehler beim Löschen: {e}"

        usage = self._load_usage()
        if filename in usage:
            usage.pop(filename)
            self._save_usage(usage)

        return True, "Datei gelöscht"

    # ---------------------------------------------------------
    # RENAME
    # ---------------------------------------------------------

    def rename_file(self, old_name, new_name):
        old_path = os.path.join(self.upload_dir, old_name)

        # Dateiendungen extrahieren
        old_ext = os.path.splitext(old_name)[1]  # z.B. ".png"
        new_ext = os.path.splitext(new_name)[1]  # z.B. ""

        # Wenn neue Endung fehlt oder anders ist → alte Endung anhängen
        if new_ext.lower() != old_ext.lower():
            new_name = new_name + old_ext

        new_path = os.path.join(self.upload_dir, new_name)

        if not os.path.exists(old_path):
            return False, "Datei existiert nicht"

        if os.path.exists(new_path):
            return False, "Eine Datei mit diesem Namen existiert bereits"

        try:
            os.rename(old_path, new_path)
        except Exception as e:
            return False, f"Fehler beim Umbenennen: {e}"

        self._update_usage_after_rename(old_name, new_name)

        return True, "Datei erfolgreich umbenannt"

    def _update_usage_after_rename(self, old, new):
        usage = self._load_usage()

        if old in usage:
            usage[new] = usage.pop(old)

        self._save_usage(usage)
