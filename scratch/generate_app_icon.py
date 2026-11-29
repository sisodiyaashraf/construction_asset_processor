import os
from pathlib import Path
from PIL import Image, ImageDraw

def create_icon():
    root = Path(__file__).resolve().parent.parent
    assets_dir = root / "app" / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 1. Background Rounded Squircle with Dark Industrial Slate and Amber Glow
    margin = 20
    radius = 90
    # Outer Amber Glow
    draw.rounded_rectangle(
        [margin - 4, margin - 4, size - margin + 4, size - margin + 4],
        radius=radius + 4,
        fill=(245, 158, 11, 80) # #F59E0B subtle glow
    )
    # Dark Slate Background (#0F172A)
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=radius,
        fill=(15, 23, 42, 255),
        outline=(245, 158, 11, 255), # Amber accent border
        width=8
    )

    # 2. Grid / Sprite Cutting Guides (Subtle Cyan & Gray Blueprint Grid)
    grid_color = (30, 41, 59, 200) # Slate grid
    for x in range(60, size - 60, 64):
        draw.line([(x, 60), (x, size - 60)], fill=grid_color, width=2)
    for y in range(60, size - 60, 64):
        draw.line([(60, y), (size - 60, y)], fill=grid_color, width=2)

    # Blueprint corner brackets
    bracket_color = (56, 189, 248, 220) # Sky cyan
    b_len = 36
    # Top-Left
    draw.line([(60, 60), (60 + b_len, 60)], fill=bracket_color, width=4)
    draw.line([(60, 60), (60, 60 + b_len)], fill=bracket_color, width=4)
    # Top-Right
    draw.line([(size - 60, 60), (size - 60 - b_len, 60)], fill=bracket_color, width=4)
    draw.line([(size - 60, 60), (size - 60, 60 + b_len)], fill=bracket_color, width=4)
    # Bottom-Left
    draw.line([(60, size - 60), (60 + b_len, size - 60)], fill=bracket_color, width=4)
    draw.line([(60, size - 60), (60, size - 60 - b_len)], fill=bracket_color, width=4)
    # Bottom-Right
    draw.line([(size - 60, size - 60), (size - 60 - b_len, size - 60)], fill=bracket_color, width=4)
    draw.line([(size - 60, size - 60), (size - 60, size - 60 - b_len)], fill=bracket_color, width=4)

    # 3. Excavator Caterpillar Tracks (Base)
    track_y = 370
    # Track Body
    draw.rounded_rectangle([110, track_y, 390, track_y + 60], radius=24, fill=(30, 41, 59, 255), outline=(100, 116, 139, 255), width=5)
    # Track Wheels
    for wx in [145, 200, 255, 310, 355]:
        draw.ellipse([wx - 16, track_y + 14, wx + 16, track_y + 46], fill=(51, 65, 85, 255), outline=(148, 163, 184, 255), width=3)
        draw.ellipse([wx - 6, track_y + 24, wx + 6, track_y + 36], fill=(245, 158, 11, 255))

    # 4. Excavator Cab & Main Body
    # Sleek Construction Yellow/Amber Body
    draw.rounded_rectangle([150, 260, 310, track_y], radius=16, fill=(245, 158, 11, 255), outline=(217, 119, 6, 255), width=4)
    # Cabin Window (Dark Tint Cyan)
    draw.rounded_rectangle([220, 275, 295, 335], radius=10, fill=(14, 165, 233, 230), outline=(255, 255, 255, 200), width=3)
    # Cab Reflection highlight
    draw.polygon([(230, 280), (255, 280), (235, 330), (225, 330)], fill=(255, 255, 255, 120))

    # 5. Boom & Arm (Heavy Construction Industrial Geometry)
    boom_color = (251, 191, 36, 255) # Bright Yellow
    outline_color = (180, 83, 9, 255) # Deep Amber
    joint_color = (51, 65, 85, 255)

    # Main Boom: (200, 280) -> (280, 150)
    draw.polygon([
        (190, 290),
        (205, 275),
        (290, 140),
        (265, 130),
    ], fill=boom_color, outline=outline_color)
    draw.line([(190, 290), (205, 275), (290, 140), (265, 130), (190, 290)], fill=outline_color, width=4)

    # Arm Stick: (275, 135) -> (390, 210)
    draw.polygon([
        (265, 130),
        (290, 140),
        (400, 205),
        (380, 225),
    ], fill=boom_color)
    draw.line([(265, 130), (290, 140), (400, 205), (380, 225), (265, 130)], fill=outline_color, width=4)

    # Hydraulic Cylinder (Silver / Gray)
    draw.line([(215, 270), (270, 170)], fill=(148, 163, 184, 255), width=7)
    draw.line([(220, 272), (250, 210)], fill=(71, 85, 105, 255), width=11)

    # Pivot Joints
    for pt in [(198, 282), (278, 135), (390, 215)]:
        draw.ellipse([pt[0] - 10, pt[1] - 10, pt[0] + 10, pt[1] + 10], fill=joint_color, outline=(248, 250, 252, 255), width=3)

    # 6. Excavator Bucket & Teeth (Digging downward to right)
    draw.polygon([
        (390, 215),
        (435, 240),
        (425, 295),
        (375, 290),
        (370, 245),
    ], fill=(71, 85, 105, 255))
    draw.line([(390, 215), (435, 240), (425, 295), (375, 290), (370, 245), (390, 215)], fill=(15, 23, 42, 255), width=4)

    # Bucket Teeth (Cutting Edge in bright Amber)
    teeth = [(375, 290), (390, 305), (405, 305), (425, 295)]
    for i in range(len(teeth) - 1):
        p1 = teeth[i]
        p2 = teeth[i+1]
        mid_x = (p1[0] + p2[0]) / 2 + 5
        mid_y = (p1[1] + p2[1]) / 2 + 10
        draw.polygon([p1, p2, (mid_x, mid_y)], fill=(245, 158, 11, 255), outline=(180, 83, 9, 255))

    # 7. Asset Selection Box Motif (Dashed Cyan selection bounding box around the bucket)
    # Symbolizing 2D asset extraction
    box_x1, box_y1, box_x2, box_y2 = 350, 195, 455, 320
    cyan = (56, 189, 248, 255)
    # Bounding Box corners
    for cx, cy in [(box_x1, box_y1), (box_x2, box_y1), (box_x1, box_y2), (box_x2, box_y2)]:
        draw.rectangle([cx - 4, cy - 4, cx + 4, cy + 4], fill=cyan, outline=(255, 255, 255, 255), width=2)
    # Dashed line
    def draw_dashed_rect(b):
        x1, y1, x2, y2 = b
        dash = 8
        gap = 6
        # Top & Bottom
        x = x1
        while x < x2:
            draw.line([(x, y1), (min(x + dash, x2), y1)], fill=cyan, width=2)
            draw.line([(x, y2), (min(x + dash, x2), y2)], fill=cyan, width=2)
            x += dash + gap
        # Left & Right
        y = y1
        while y < y2:
            draw.line([(x1, y), (x1, min(y + dash, y2))], fill=cyan, width=2)
            draw.line([(x2, y), (x2, min(y + dash, y2))], fill=cyan, width=2)
            y += dash + gap

    draw_dashed_rect((box_x1, box_y1, box_x2, box_y2))

    # Save PNG
    png_path = assets_dir / "app_icon.png"
    img.save(png_path, format="PNG")
    print(f"Saved PNG icon to: {png_path}")

    # Also save to root for easy shortcut binding
    root_png = root / "app_icon.png"
    img.save(root_png, format="PNG")

    # Generate Multi-resolution ICO
    ico_path = assets_dir / "app_icon.ico"
    root_ico = root / "app_icon.ico"
    icon_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(ico_path, format="ICO", sizes=icon_sizes)
    img.save(root_ico, format="ICO", sizes=icon_sizes)
    print(f"Saved Multi-resolution Windows ICO to: {ico_path} and {root_ico}")

if __name__ == "__main__":
    create_icon()
