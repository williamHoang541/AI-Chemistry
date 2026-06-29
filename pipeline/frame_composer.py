from PIL import Image, ImageDraw
from pipeline.constants import VIDEO_WIDTH as W, VIDEO_HEIGHT as H
from pathlib import Path
import asyncio

async def compose_frame(png_path, slide_index, total_slides, narration_text, output_path) -> Path:
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _compose,
        png_path, slide_index, total_slides, narration_text, output_path)
    return output_path

def _compose(png_path, idx, total, text, out):
    img = Image.open(png_path).convert("RGB")
    img = _letterbox(img)
    draw = ImageDraw.Draw(img)
    prog_w = int((idx/total)*W)
    draw.rectangle([0,H-6,W,H], fill="#1e293b")
    draw.rectangle([0,H-6,prog_w,H], fill="#2563EB")
    draw.rectangle([W-70,12,W-12,34], fill=(0,0,0,120))
    draw.text((W-41,18), f"{idx}/{total}", fill="white", anchor="mt")
    img.save(str(out), "PNG", optimize=True)

def _letterbox(img):
    r = img.width/img.height; tr = W/H
    nw,nh = (W,int(W/r)) if r>tr else (int(H*r),H)
    img = img.resize((nw,nh), Image.LANCZOS)
    canvas = Image.new("RGB",(W,H),(255,255,255))
    canvas.paste(img,((W-nw)//2,(H-nh)//2))
    return canvas