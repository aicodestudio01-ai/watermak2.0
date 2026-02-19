"""
Image Watermark API — Vercel Serverless (Flask WSGI)
=====================================================
All routes in a single file. Vercel auto-discovers the `app` variable.
"""

import os
import io
from flask import Flask, request, jsonify, Response
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

app = Flask(__name__)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "bmp", "webp", "tiff"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def get_font(size=40):
    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in font_paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def parse_color(color_str, default=(255, 255, 255)):
    if not color_str:
        return default
    color_str = color_str.strip().lstrip("#")
    try:
        if len(color_str) == 6:
            return tuple(int(color_str[i : i + 2], 16) for i in (0, 2, 4))
        elif len(color_str) == 8:
            return tuple(int(color_str[i : i + 2], 16) for i in (0, 2, 4, 6))
    except ValueError:
        pass
    return default


def image_to_bytes(image, output_format="png"):
    buf = io.BytesIO()
    if output_format.lower() in ("jpg", "jpeg"):
        if image.mode == "RGBA":
            bg = Image.new("RGB", image.size, (255, 255, 255))
            bg.paste(image, mask=image.split()[3])
            image = bg
        image.save(buf, "JPEG", quality=95)
        content_type = "image/jpeg"
    else:
        image.save(buf, "PNG")
        content_type = "image/png"
    buf.seek(0)
    return buf.getvalue(), content_type


def get_position(pos_name, img_w, img_h, obj_w, obj_h, margin=20):
    positions = {
        "top-left": (margin, margin),
        "top-right": (img_w - obj_w - margin, margin),
        "top-center": ((img_w - obj_w) // 2, margin),
        "center": ((img_w - obj_w) // 2, (img_h - obj_h) // 2),
        "bottom-left": (margin, img_h - obj_h - margin),
        "bottom-right": (img_w - obj_w - margin, img_h - obj_h - margin),
        "bottom-center": ((img_w - obj_w) // 2, img_h - obj_h - margin),
    }
    return positions.get(pos_name, positions["bottom-right"])


# ── Watermark functions ──────────────────────────────────────────────────────

def apply_text_watermark(image, text, position="bottom-right", font_size=40,
                         color="#FFFFFF80", rotation=0, margin=20):
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    txt_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(txt_layer)
    font = get_font(font_size)
    rgba = parse_color(color, (255, 255, 255, 128))
    if len(rgba) == 3:
        rgba = (*rgba, 128)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pos = get_position(position, image.width, image.height, text_w, text_h, margin)
    if rotation != 0:
        padding = max(text_w, text_h)
        rot_layer = Image.new("RGBA", (text_w + padding * 2, text_h + padding * 2), (0, 0, 0, 0))
        ImageDraw.Draw(rot_layer).text((padding, padding), text, font=font, fill=rgba)
        rot_layer = rot_layer.rotate(rotation, expand=True, resample=Image.BICUBIC)
        paste_x = pos[0] - (rot_layer.width - text_w) // 2
        paste_y = pos[1] - (rot_layer.height - text_h) // 2
        txt_layer.paste(rot_layer, (paste_x, paste_y), rot_layer)
    else:
        draw.text(pos, text, font=font, fill=rgba)
    return Image.alpha_composite(image, txt_layer)


def apply_tiled_watermark(image, text, font_size=30, color="#FFFFFF40",
                          rotation=-30, spacing_x=200, spacing_y=150):
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    txt_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    font = get_font(font_size)
    rgba = parse_color(color, (255, 255, 255, 64))
    if len(rgba) == 3:
        rgba = (*rgba, 64)
    bbox = ImageDraw.Draw(txt_layer).textbbox((0, 0), text, font=font)
    tile_w, tile_h = bbox[2] - bbox[0] + spacing_x, bbox[3] - bbox[1] + spacing_y
    tile = Image.new("RGBA", (tile_w, tile_h), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((0, 0), text, font=font, fill=rgba)
    if rotation != 0:
        tile = tile.rotate(rotation, expand=True, resample=Image.BICUBIC)
    tw, th = tile.size
    for y in range(-th, image.height + th, th):
        for x in range(-tw, image.width + tw, tw):
            txt_layer.paste(tile, (x, y), tile)
    return Image.alpha_composite(image, txt_layer)


def apply_image_watermark(image, watermark_img, position="bottom-right",
                          opacity=0.5, scale=0.2, margin=20):
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    if watermark_img.mode != "RGBA":
        watermark_img = watermark_img.convert("RGBA")
    wm_w = int(image.width * scale)
    wm_h = int(watermark_img.height * (wm_w / watermark_img.width))
    watermark_img = watermark_img.resize((wm_w, wm_h), Image.LANCZOS)
    if opacity < 1.0:
        alpha = watermark_img.split()[3]
        alpha = ImageEnhance.Brightness(alpha).enhance(opacity)
        watermark_img.putalpha(alpha)
    pos = get_position(position, image.width, image.height, wm_w, wm_h, margin)
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    layer.paste(watermark_img, pos, watermark_img)
    return Image.alpha_composite(image, layer)


# ── Flask Routes ─────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return jsonify({
        "service": "Image Watermark API",
        "version": "1.0.0",
        "endpoints": {
            "GET  /": "This info page",
            "GET  /health": "Health check",
            "POST /watermark/text": "Add text watermark",
            "POST /watermark/tiled": "Add tiled/repeating text watermark",
            "POST /watermark/image": "Overlay watermark image (logo)",
        },
        "supported_formats": list(ALLOWED_EXTENSIONS),
    })


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/watermark/text", methods=["POST"])
def watermark_text():
    if "image" not in request.files:
        return jsonify({"error": "No 'image' file. Use multipart/form-data."}), 400
    file = request.files["image"]
    if not file or not allowed_file(file.filename or ""):
        return jsonify({"error": "Invalid file type."}), 400
    text = request.form.get("text", "")
    if not text:
        return jsonify({"error": "'text' is required."}), 400
    try:
        image = Image.open(file.stream)
        result = apply_text_watermark(
            image, text,
            position=request.form.get("position", "bottom-right"),
            font_size=int(request.form.get("font_size", 40)),
            color=request.form.get("color", "#FFFFFF80"),
            rotation=int(request.form.get("rotation", 0)),
            margin=int(request.form.get("margin", 20)),
        )
        fmt = request.form.get("output_format", "png")
        img_bytes, ct = image_to_bytes(result, fmt)
        return Response(img_bytes, mimetype=ct, headers={
            "Content-Disposition": f'attachment; filename="watermarked.{fmt}"'
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/watermark/tiled", methods=["POST"])
def watermark_tiled():
    if "image" not in request.files:
        return jsonify({"error": "No 'image' file. Use multipart/form-data."}), 400
    file = request.files["image"]
    if not file or not allowed_file(file.filename or ""):
        return jsonify({"error": "Invalid file type."}), 400
    text = request.form.get("text", "")
    if not text:
        return jsonify({"error": "'text' is required."}), 400
    try:
        image = Image.open(file.stream)
        result = apply_tiled_watermark(
            image, text,
            font_size=int(request.form.get("font_size", 30)),
            color=request.form.get("color", "#FFFFFF40"),
            rotation=int(request.form.get("rotation", -30)),
            spacing_x=int(request.form.get("spacing_x", 200)),
            spacing_y=int(request.form.get("spacing_y", 150)),
        )
        fmt = request.form.get("output_format", "png")
        img_bytes, ct = image_to_bytes(result, fmt)
        return Response(img_bytes, mimetype=ct, headers={
            "Content-Disposition": f'attachment; filename="watermarked_tiled.{fmt}"'
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/watermark/image", methods=["POST"])
def watermark_image():
    if "image" not in request.files:
        return jsonify({"error": "No 'image' file."}), 400
    if "watermark" not in request.files:
        return jsonify({"error": "No 'watermark' file."}), 400
    file = request.files["image"]
    wm_file = request.files["watermark"]
    if not allowed_file(file.filename or ""):
        return jsonify({"error": "Invalid source image type."}), 400
    if not allowed_file(wm_file.filename or ""):
        return jsonify({"error": "Invalid watermark image type."}), 400
    try:
        image = Image.open(file.stream)
        watermark = Image.open(wm_file.stream)
        result = apply_image_watermark(
            image, watermark,
            position=request.form.get("position", "bottom-right"),
            opacity=float(request.form.get("opacity", 0.5)),
            scale=float(request.form.get("scale", 0.2)),
            margin=int(request.form.get("margin", 20)),
        )
        fmt = request.form.get("output_format", "png")
        img_bytes, ct = image_to_bytes(result, fmt)
        return Response(img_bytes, mimetype=ct, headers={
            "Content-Disposition": f'attachment; filename="watermarked_logo.{fmt}"'
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
