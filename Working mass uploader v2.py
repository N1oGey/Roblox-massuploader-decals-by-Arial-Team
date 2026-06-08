import os
import json
import time
import threading
import mimetypes
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import requests

UPLOAD_URL = "https://apis.roblox.com/assets/v1/assets"
OPERATION_URL = "https://apis.roblox.com/assets/v1/operations/{}"

SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tga"}

ASSET_TYPE = "Decal"   # or "Image"


def guess_mime(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()
    mapping = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".bmp": "image/bmp",
        ".tga": "image/tga",
    }
    return mapping.get(ext) or mimetypes.guess_type(file_path)[0] or "application/octet-stream"


def safe_json(resp: requests.Response):
    try:
        return resp.json()
    except Exception:
        return None


def extract_operation_id(data):
    if not isinstance(data, dict):
        return None

    for key in ("path", "name", "operationId", "id"):
        value = data.get(key)
        if isinstance(value, str):
            if "operations/" in value:
                return value.split("operations/", 1)[1].strip("/")
            return value.strip("/")

    return None


def extract_asset_id(data):
    if not isinstance(data, dict):
        return None

    candidates = [
        data.get("assetId"),
        data.get("id"),
    ]

    response_block = data.get("response")
    if isinstance(response_block, dict):
        candidates.extend([
            response_block.get("assetId"),
            response_block.get("id"),
            response_block.get("path"),
        ])

    for value in candidates:
        if isinstance(value, int):
            return str(value)
        if isinstance(value, str):
            if value.isdigit():
                return value
            if "assets/" in value:
                return value.split("assets/", 1)[1].strip("/")

    return None


class RobloxUploaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Roblox Mass Uploader")
        self.root.geometry("900x720")
        self.root.minsize(820, 620)

        self.file_path = tk.StringVar(value="")
        self.folder_path = tk.StringVar(value="")
        self.api_key_var = tk.StringVar(value="")
        self.user_id_var = tk.StringVar(value="")
        self.repeat_var = tk.StringVar(value="1")
        self.source_mode = tk.StringVar(value="file")  # file | folder

        self.build_ui()
        self.build_menu()

    def build_menu(self):
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Choose file", command=self.choose_file)
        file_menu.add_command(label="Choose folder", command=self.choose_folder)
        file_menu.add_separator()
        file_menu.add_command(label="Upload", command=self.start_upload)
        file_menu.add_separator()
        file_menu.add_command(label="Copy logs", command=self.copy_logs)
        file_menu.add_command(label="Clear logs", command=self.clear_log)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.quit)

        menubar.add_cascade(label="Menu", menu=file_menu)
        self.root.config(menu=menubar)

    def build_ui(self):
        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)

        title = ttk.Label(
            outer,
            text="Roblox Mass Uploader",
            font=("Segoe UI", 16, "bold"),
        )
        title.pack(anchor="w", pady=(0, 10))

        form = ttk.Frame(outer)
        form.pack(fill="x")

        ttk.Label(form, text="API key:").grid(row=0, column=0, sticky="w", pady=4)
        self.api_entry = ttk.Entry(form, textvariable=self.api_key_var)
        self.api_entry.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=4)

        api_buttons = ttk.Frame(form)
        api_buttons.grid(row=0, column=2, padx=(8, 0), pady=4, sticky="e")
        ttk.Button(api_buttons, text="Paste API key", command=self.paste_api_key).pack(side="left")

        ttk.Label(form, text="User ID:").grid(row=1, column=0, sticky="w", pady=4)
        self.user_entry = ttk.Entry(form, textvariable=self.user_id_var)
        self.user_entry.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=4)

        user_buttons = ttk.Frame(form)
        user_buttons.grid(row=1, column=2, padx=(8, 0), pady=4, sticky="e")
        ttk.Button(user_buttons, text="Paste User ID", command=self.paste_user_id).pack(side="left")

        ttk.Label(form, text="Repeats:").grid(row=2, column=0, sticky="w", pady=4)
        repeat_entry = ttk.Entry(form, textvariable=self.repeat_var)
        repeat_entry.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=4)

        ttk.Label(form, text="Selected file:").grid(row=3, column=0, sticky="w", pady=4)
        file_entry = ttk.Entry(form, textvariable=self.file_path, state="readonly")
        file_entry.grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=4)

        ttk.Label(form, text="Selected folder:").grid(row=4, column=0, sticky="w", pady=4)
        folder_entry = ttk.Entry(form, textvariable=self.folder_path, state="readonly")
        folder_entry.grid(row=4, column=1, sticky="ew", padx=(8, 0), pady=4)

        form.columnconfigure(1, weight=1)

        self.progress = ttk.Progressbar(outer, mode="determinate")
        self.progress.pack(fill="x", pady=(10, 8))

        log_frame = ttk.LabelFrame(outer, text="Status")
        log_frame.pack(fill="both", expand=True)

        self.log_text = tk.Text(log_frame, wrap="word", height=25, state="disabled")
        self.log_text.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        scrollbar.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=scrollbar.set)

        hint = ttk.Label(
            outer,
            text="Supported files: PNG, JPG, JPEG, BMP, TGA. Repeats work for file mode and folder mode.",
        )
        hint.pack(anchor="w", pady=(8, 0))

    def log(self, message: str):
        def append():
            self.log_text.configure(state="normal")
            self.log_text.insert("end", message + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        self.root.after(0, append)

    def paste_api_key(self):
        try:
            text = self.root.clipboard_get().strip()
            if not text:
                messagebox.showwarning("Clipboard empty", "No text found in clipboard.")
                return
            self.api_key_var.set(text)
            self.log("API key pasted from clipboard.")
        except Exception as e:
            messagebox.showerror("Paste error", f"Could not paste API key:\n{e}")

    def paste_user_id(self):
        try:
            text = self.root.clipboard_get().strip()
            if not text:
                messagebox.showwarning("Clipboard empty", "No text found in clipboard.")
                return
            self.user_id_var.set(text)
            self.log("User ID pasted from clipboard.")
        except Exception as e:
            messagebox.showerror("Paste error", f"Could not paste User ID:\n{e}")

    def choose_file(self):
        file_path = filedialog.askopenfilename(
            title="Select image file",
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.bmp *.tga"),
                ("All files", "*.*"),
            ],
        )
        if file_path:
            self.file_path.set(file_path)
            self.source_mode.set("file")
            self.log(f"Selected file: {file_path}")

    def choose_folder(self):
        folder = filedialog.askdirectory(title="Select folder with images")
        if folder:
            self.folder_path.set(folder)
            self.source_mode.set("folder")
            self.log(f"Selected folder: {folder}")

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def copy_logs(self):
        try:
            logs = self.log_text.get("1.0", "end-1c")
            self.root.clipboard_clear()
            self.root.clipboard_append(logs)
            self.root.update()
            self.log("Logs copied to clipboard.")
        except Exception as e:
            messagebox.showerror("Copy error", f"Could not copy logs:\n{e}")

    def validate_user_id(self, user_id_text: str) -> int:
        text = user_id_text.strip()
        if not text.isdigit():
            raise ValueError("User ID must contain only digits.")

        user_id_int = int(text)
        if user_id_int <= 0:
            raise ValueError("User ID must be greater than 0.")
        if user_id_int > 9223372036854775807:
            raise ValueError("User ID is too large for Int64.")

        return user_id_int

    def validate_repeat_count(self, repeat_text: str) -> int:
        text = repeat_text.strip()
        if not text.isdigit():
            raise ValueError("Repeat count must be a positive integer.")

        repeat_count = int(text)
        if repeat_count <= 0:
            raise ValueError("Repeat count must be at least 1.")

        return repeat_count

    def start_upload(self):
        api_key = self.api_key_var.get().strip()
        user_id_text = self.user_id_var.get().strip()
        repeat_text = self.repeat_var.get().strip()
        mode = self.source_mode.get().strip()

        if not api_key:
            messagebox.showerror("Missing API key", "Paste your Roblox Open Cloud API key first.")
            return
        if not user_id_text:
            messagebox.showerror("Missing user ID", "Paste your numeric Roblox User ID first.")
            return

        try:
            user_id = self.validate_user_id(user_id_text)
            repeat_count = self.validate_repeat_count(repeat_text)
        except Exception as e:
            messagebox.showerror("Invalid input", str(e))
            return

        if mode == "file":
            file_path = self.file_path.get().strip()
            if not file_path or not os.path.isfile(file_path):
                messagebox.showerror("Missing file", "Choose a valid image file first.")
                return
            if os.path.splitext(file_path)[1].lower() not in SUPPORTED_EXTS:
                messagebox.showerror("Invalid file", "Choose a supported image file.")
                return

            threading.Thread(
                target=self.upload_single_file_repeated,
                args=(api_key, user_id, file_path, repeat_count),
                daemon=True,
            ).start()

        elif mode == "folder":
            folder = self.folder_path.get().strip()
            if not folder or not os.path.isdir(folder):
                messagebox.showerror("Missing folder", "Choose a valid folder first.")
                return

            threading.Thread(
                target=self.upload_folder_repeated,
                args=(api_key, user_id, folder, repeat_count),
                daemon=True,
            ).start()
        else:
            messagebox.showerror("Missing source", "Choose either a file or a folder first.")

    def upload_single_file_repeated(self, api_key: str, user_id: int, file_path: str, repeat_count: int):
        self.progress["maximum"] = repeat_count
        self.progress["value"] = 0

        file_name = os.path.basename(file_path)
        display_name = os.path.splitext(file_name)[0]

        self.log(f"Selected file: {file_name}")
        self.log(f"Repeat count: {repeat_count}")
        self.log(f"Using userId: {user_id}")
        self.log(f"Starting upload as {ASSET_TYPE}...")

        ok_count = 0
        fail_count = 0

        for i in range(1, repeat_count + 1):
            self.log(f"[{i}/{repeat_count}] Uploading: {file_name}")

            try:
                asset_id = self.upload_one(api_key, user_id, file_path, f"{display_name}_{i}")
                ok_count += 1
                if asset_id:
                    self.log(f"    OK  -> assetId: {asset_id}")
                else:
                    self.log("    OK  -> uploaded, assetId not returned in final response")
            except Exception as e:
                fail_count += 1
                self.log(f"    ERR -> {e}")

            self.progress["value"] = i

        self.log(f"Done. Success: {ok_count}, Failed: {fail_count}")

    def upload_folder_repeated(self, api_key: str, user_id: int, folder: str, repeat_count: int):
        files = []
        for root_dir, _, filenames in os.walk(folder):
            for filename in sorted(filenames):
                ext = os.path.splitext(filename)[1].lower()
                if ext in SUPPORTED_EXTS:
                    files.append(os.path.join(root_dir, filename))

        if not files:
            self.log("No supported image files found in the selected folder.")
            return

        total_uploads = len(files) * repeat_count
        self.progress["maximum"] = total_uploads
        self.progress["value"] = 0

        self.log(f"Found {len(files)} file(s) in folder.")
        self.log(f"Repeat count: {repeat_count}")
        self.log(f"Using userId: {user_id}")
        self.log(f"Starting upload as {ASSET_TYPE}...")

        ok_count = 0
        fail_count = 0
        progress_value = 0

        for repeat_index in range(1, repeat_count + 1):
            self.log(f"Starting pass {repeat_index}/{repeat_count}")

            for file_path in files:
                file_name = os.path.basename(file_path)
                display_name = os.path.splitext(file_name)[0]
                self.log(f"[pass {repeat_index}/{repeat_count}] Uploading: {file_name}")

                try:
                    asset_id = self.upload_one(
                        api_key,
                        user_id,
                        file_path,
                        f"{display_name}_r{repeat_index}",
                    )
                    ok_count += 1
                    if asset_id:
                        self.log(f"    OK  -> assetId: {asset_id}")
                    else:
                        self.log("    OK  -> uploaded, assetId not returned in final response")
                except Exception as e:
                    fail_count += 1
                    self.log(f"    ERR -> {e}")

                progress_value += 1
                self.progress["value"] = progress_value

        self.log(f"Done. Success: {ok_count}, Failed: {fail_count}")

    def upload_one(self, api_key: str, user_id: int, file_path: str, display_name: str):
        payload = {
            "assetType": ASSET_TYPE,
            "displayName": display_name[:100],
            "description": "",
            "creationContext": {
                "creator": {
                    "userId": user_id
                }
            }
        }

        headers = {"x-api-key": api_key}

        with open(file_path, "rb") as fh:
            files = {
                "fileContent": (
                    os.path.basename(file_path),
                    fh,
                    guess_mime(file_path),
                )
            }
            data = {"request": json.dumps(payload)}

            resp = requests.post(
                UPLOAD_URL,
                headers=headers,
                data=data,
                files=files,
                timeout=180,
            )

        if not resp.ok:
            text = resp.text[:1500].replace("\n", " ")
            raise RuntimeError(f"Upload failed ({resp.status_code}): {text}")

        data = safe_json(resp) or {}
        op_id = extract_operation_id(data)

        if not op_id:
            return extract_asset_id(data)

        final_data = self.poll_operation(api_key, op_id)
        return extract_asset_id(final_data) or op_id

    def poll_operation(self, api_key: str, op_id: str):
        headers = {"x-api-key": api_key}
        url = OPERATION_URL.format(op_id)

        for _ in range(180):
            resp = requests.get(url, headers=headers, timeout=60)

            if not resp.ok:
                text = resp.text[:1500].replace("\n", " ")
                raise RuntimeError(f"Operation check failed ({resp.status_code}): {text}")

            data = safe_json(resp) or {}
            status = str(data.get("status", "")).upper()
            done = bool(data.get("done"))

            if done or status in {"SUCCEEDED", "SUCCESS", "COMPLETED", "DONE"}:
                return data

            if status in {"FAILED", "ERROR", "CANCELLED"} or data.get("error"):
                err = data.get("error") or data.get("message") or data
                raise RuntimeError(f"Operation failed: {err}")

            self.log(f"    waiting for Roblox operation {op_id}...")
            time.sleep(2)

        raise RuntimeError(f"Timeout waiting for operation {op_id}")


if __name__ == "__main__":
    root = tk.Tk()
    try:
        ttk.Style().theme_use("clam")
    except Exception:
        pass
    app = RobloxUploaderApp(root)
    root.mainloop()