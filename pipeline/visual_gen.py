from pipeline.llm_client import llm_json
from pipeline.retry import with_retry
from pipeline.constants import VIDEO_WIDTH, VIDEO_HEIGHT
from pathlib import Path
import asyncio, logging

logger = logging.getLogger(__name__)

VISUAL_SYSTEM = """You are an SVG chemistry diagram expert.
Return ONLY valid JSON: {"svg":"complete SVG, viewBox='0 0 800 450', white background"}
SVG: educational style, bold labels, 14px+ font, no external fonts, no JS."""

@with_retry(max_attempts=3, base_delay=2.0)
async def generate_slide_visual(slide_index, visual_description, visual_type, job_temp_dir) -> Path:
    output_path = job_temp_dir / f"slide_{slide_index:02d}.png"
    
    # Dung matplotlib cho tat ca visual_type — khong can LLM
    if visual_type == "scale":
        png = await _generic_scale(visual_description, output_path)
        if png: return png
    if visual_type == "comparison":
        png = await _generic_comparison(visual_description, output_path)
        if png: return png
    
    # diagram/molecules/graph/reaction → dung matplotlib generic
    png = await _generic_diagram(visual_description, visual_type, output_path)
    if png: return png

    # Chi goi LLM neu tat ca fallback fail
    data = await llm_json(VISUAL_SYSTEM,
        f"Type: {visual_type}\nDescription: {visual_description}", timeout=90)
    svg = data.get("svg","")
    if not svg or len(svg)<100 or svg.lower().count("<svg") != 1:
        raise ValueError(f"Invalid SVG from LLM: {svg[:100]}...")
    return await _svg_to_png(svg, output_path)

async def generate_all_visuals(slides, job_temp_dir, cost_info=None) -> list[Path]:
    paths = []
    for slide in slides:
        path = await generate_slide_visual(slide["index"],
            slide["visual_description"], slide.get("visual_type","diagram"), job_temp_dir)
        paths.append(path)
        await asyncio.sleep(1)
    return paths

async def _svg_to_png(svg_code, output_path) -> Path:
    import cairosvg
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, lambda: cairosvg.svg2png(
        bytestring=svg_code.encode(), write_to=str(output_path),
        output_width=VIDEO_WIDTH, output_height=VIDEO_HEIGHT))
    return output_path

async def _generic_scale(description, output_path) -> Path | None:
    """Generic scale — LLM extracts labels, not hardcoded."""
    try:
        meta = await llm_json(
            system='Extract scale info. Return ONLY JSON: {"title":"","left_label":"","right_label":"","mid_label":"","left_color":"#hex","right_color":"#hex","example_points":[{"value":0.0,"label":""}]}',
            user=f"Scale: {description}", timeout=30)
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt, numpy as np
        from matplotlib.colors import LinearSegmentedColormap
        fig, ax = plt.subplots(figsize=(16,9), facecolor="white")
        cmap = LinearSegmentedColormap.from_list("s",
            [meta.get("left_color","#DC2626"), "#FBBF24", meta.get("right_color","#16A34A")])
        ax.imshow(np.linspace(0,1,256).reshape(1,-1), aspect="auto",
                  extent=[0,1,0.3,0.7], cmap=cmap, alpha=0.85)
        for pt in meta.get("example_points",[]):
            ax.text(float(pt.get("value",0)), 0.82, pt.get("label",""),
                    ha="center", fontsize=10, fontweight="bold", color="#1e293b")
        ax.text(-0.02,0.5, meta.get("left_label",""), ha="right", fontsize=13,
                color=meta.get("left_color","#DC2626"), fontweight="bold")
        ax.text(1.02,0.5, meta.get("right_label",""), ha="left", fontsize=13,
                color=meta.get("right_color","#16A34A"), fontweight="bold")
        ax.set_xlim(-0.15,1.15); ax.set_ylim(0,1.2)
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(meta.get("title","Scale"), fontsize=22, fontweight="bold", pad=20)
        for sp in ax.spines.values(): sp.set_visible(False)
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, lambda: fig.savefig(
            str(output_path), dpi=150, bbox_inches="tight", facecolor="white"))
        plt.close(fig); return output_path
    except Exception as e:
        logger.warning(f"Generic scale failed: {e}"); return None

async def _generic_comparison(description, output_path) -> Path | None:
    """Generic comparison — LLM extracts panel content, not hardcoded."""
    try:
        meta = await llm_json(
            system='Extract comparison. Return ONLY JSON: {"title":"","left":{"title":"","color":"#hex","item_a":"","item_b":"","description":""},"right":{"title":"","color":"#hex","item_a":"","item_b":"","description":""}}',
            user=f"Comparison: {description}", timeout=30)
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, (ax1, ax2) = plt.subplots(1,2, figsize=(16,9), facecolor="white")
        def draw(ax, info):
            ax.set_facecolor(info.get("color","#3B82F6")+"22")
            ax.set_title(info.get("title",""), fontsize=18, fontweight="bold",
                         color=info.get("color","#374151"), pad=12)
            c = info.get("color","#2563EB")
            ca = plt.Circle((0.3,0.5),0.14, color=c+"44", ec=c, linewidth=2)
            cb = plt.Circle((0.7,0.5),0.14, color=c+"44", ec=c, linewidth=2)
            ax.add_patch(ca); ax.add_patch(cb)
            ax.text(0.3,0.5, info.get("item_a","A"), ha="center", va="center",
                    fontsize=16, fontweight="bold", color=c)
            ax.text(0.7,0.5, info.get("item_b","B"), ha="center", va="center",
                    fontsize=16, fontweight="bold", color=c)
            ax.text(0.5,0.2, info.get("description",""), ha="center", fontsize=11, color="#374151")
            ax.set_xlim(0,1); ax.set_ylim(0,1); ax.axis("off")
        draw(ax1, meta.get("left",{})); draw(ax2, meta.get("right",{}))
        fig.suptitle(meta.get("title","Comparison"), fontsize=24, fontweight="bold")
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, lambda: fig.savefig(
            str(output_path), dpi=150, bbox_inches="tight", facecolor="white"))
        plt.close(fig); return output_path
    except Exception as e:
        logger.warning(f"Generic comparison failed: {e}"); return None
async def _generic_diagram(description, visual_type, output_path) -> Path | None:
    """Matplotlib fallback cho diagram/molecules/graph/reaction."""
    try:
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(16, 9), facecolor="white")
        ax.set_facecolor("#f8fafc")
        ax.text(0.5, 0.6, visual_type.upper(), ha="center", va="center",
                fontsize=36, fontweight="bold", color="#1e40af",
                transform=ax.transAxes)
        # Wrap text dai
        words = description.split()
        lines, line = [], []
        for w in words:
            line.append(w)
            if len(" ".join(line)) > 60:
                lines.append(" ".join(line[:-1]))
                line = [w]
        if line: lines.append(" ".join(line))
        ax.text(0.5, 0.35, "\n".join(lines[:4]), ha="center", va="center",
                fontsize=14, color="#374151", transform=ax.transAxes,
                wrap=True, linespacing=1.6)
        ax.axis("off")
        for sp in ax.spines.values(): sp.set_visible(False)
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, lambda: fig.savefig(
            str(output_path), dpi=150, bbox_inches="tight", facecolor="white"))
        plt.close(fig)
        return output_path
    except Exception as e:
        logger.warning(f"Generic diagram failed: {e}")
        return None
def get_manim_mp4(slide_index, job_temp_dir):
    """Project khong dung Manim — luon return None de runner.py fallback sang PNG."""
    return None