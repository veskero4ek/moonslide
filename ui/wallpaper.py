from ui.localized import tk


def load_wallpaper(path):
    from PIL import Image, ImageOps

    try:
        with Image.open(path, formats=("JPEG", "PNG", "WEBP", "BMP")) as source:
            if source.width * source.height > 50_000_000:
                raise ValueError("Image is too large")
            source.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
            return ImageOps.exif_transpose(source).convert("RGB")
    except Image.DecompressionBombError as error:
        raise ValueError("Image is too large") from error


class Wallpaper(tk.Canvas):
    def __init__(self, parent, height):
        super().__init__(parent, height=height, width=1, highlightthickness=0, borderwidth=0)
        self.picture = None
        self.photo = None
        self.shade = 25
        self.resize_job = None
        self.item = self.create_image(0, 0, anchor="nw")
        self.bind("<Configure>", self.schedule_draw)

    def set_image(self, image, shade, background):
        self.configure(bg=background)
        self.picture, self.shade = image, shade
        self.schedule_draw()

    def schedule_draw(self, event=None):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
        self.resize_job = self.after(55, self.draw)

    def render_now(self):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
        self.draw()

    def draw(self):
        self.resize_job = None
        size = self.winfo_width(), self.winfo_height()
        if self.picture is None or min(size) < 2:
            self.itemconfigure(self.item, image="")
            self.photo = None
            return
        from PIL import Image, ImageOps, ImageTk

        frame = ImageOps.fit(self.picture, size, Image.Resampling.BILINEAR)
        if self.shade:
            frame = Image.blend(frame, Image.new("RGB", size, "#000000"), self.shade / 100)
        self.photo = ImageTk.PhotoImage(frame, master=self)
        self.itemconfigure(self.item, image=self.photo)

    def destroy(self):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
        super().destroy()
