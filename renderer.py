import os
import io
import random
import math
import time
import urllib.request
import pygame
from PIL import Image, ImageSequence
from config import (
    WIDTH, COLOR_DESK, COLOR_CAT, COLOR_OUTLINE, COLOR_PAW,
    COLOR_MOUSEPAD, COLOR_MOUSE, COLOR_MOUSE_HL,
    COLOR_KEY_BASE, COLOR_KEY, COLOR_KEY_HL, CFG
)
from expression_manager import ExpressionManager

exp_manager = ExpressionManager()

# ============================================================
# 【重构】猫咪视角倒置镜像布局，去掉多余按键，右侧完美对齐
# ============================================================
keys_data = []

def add_key(label, x, y, w):
    keys_data.append({
        "char": label,
        "rect": pygame.Rect(x, y, w, 24)
    })

# 第一排（离猫最近，物理底排）：去掉左侧修饰键，仅保留空格和右侧修饰键
add_key("", 200, 252, 320)  # 超大空格
add_key("ALT", 522, 252, 24)
add_key("WIN", 548, 252, 24)
add_key("CTRL", 574, 252, 24)

# 第二排：去掉左侧 SHIFT
add_key("SHIFT", 200, 278, 68)
add_key("/", 270, 278, 26)
add_key(".", 298, 278, 26)
add_key(",", 326, 278, 26)
add_key("M", 354, 278, 26)
add_key("N", 382, 278, 26)
add_key("B", 410, 278, 26)
add_key("V", 438, 278, 26)
add_key("C", 466, 278, 26)
add_key("X", 494, 278, 26)
add_key("Z", 522, 278, 26)

# 第三排：常规对齐
add_key("ENTER", 200, 304, 40)
add_key("'", 242, 304, 26)
add_key(";", 270, 304, 26)
add_key("L", 298, 304, 26)
add_key("K", 326, 304, 26)
add_key("J", 354, 304, 26)
add_key("H", 382, 304, 26)
add_key("G", 410, 304, 26)
add_key("F", 438, 304, 26)
add_key("D", 466, 304, 26)
add_key("S", 494, 304, 26)
add_key("A", 522, 304, 26)
add_key("CAPS", 550, 304, 48)

# 第四排：右侧对齐
add_key("\\", 200, 330, 26)
add_key("]", 228, 330, 26)
add_key("[", 256, 330, 26)
add_key("P", 284, 330, 26)
add_key("O", 312, 330, 26)
add_key("I", 340, 330, 26)
add_key("U", 368, 330, 26)
add_key("Y", 396, 330, 26)
add_key("T", 424, 330, 26)
add_key("R", 452, 330, 26)
add_key("E", 480, 330, 26)
add_key("W", 508, 330, 26)
add_key("Q", 536, 330, 26)
add_key("TAB", 564, 330, 34)

# 第五排（离猫最远，物理数字排）：右侧对齐
add_key("<-", 200, 356, 44)
add_key("=", 246, 356, 26)
add_key("-", 274, 356, 26)
add_key("0", 302, 356, 26)
add_key("9", 330, 356, 26)
add_key("8", 358, 356, 26)
add_key("7", 386, 356, 26)
add_key("6", 414, 356, 26)
add_key("5", 442, 356, 26)
add_key("4", 470, 356, 26)
add_key("3", 498, 356, 26)
add_key("2", 526, 356, 26)
add_key("1", 554, 356, 26)
add_key("`", 582, 356, 16)


class GifPlayer:
    def __init__(self, frames, durations):
        self.frames = frames
        self.durations = durations
        self.current_frame = 0
        self.last_update = time.time()

    def get_current_surface(self):
        now = time.time()
        if now - self.last_update > self.durations[self.current_frame]:
            self.current_frame = (self.current_frame + 1) % len(self.frames)
            self.last_update = now
        return self.frames[self.current_frame]

def load_image_by_path(path, width=180):
    if not path: return None
    try:
        if path.lower().endswith('.gif'):
            with Image.open(path) as img:
                frames = []
                durations = []
                for frame in ImageSequence.Iterator(img):
                    frame = frame.convert("RGBA")
                    bg_color = frame.getpixel((0, 0))
                    surf = pygame.image.fromstring(frame.tobytes(), frame.size, frame.mode).convert_alpha()
                    surf.set_colorkey(bg_color)
                    ratio = width / surf.get_width()
                    target_height = int(surf.get_height() * ratio)
                    surf = pygame.transform.smoothscale(surf, (width, target_height))
                    surf.set_colorkey(bg_color)
                    frames.append(surf)
                    durations.append(frame.info.get("duration", 100) / 1000.0)
                return GifPlayer(frames, durations)
        else:
            if path.startswith("http"):
                req = urllib.request.Request(path, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=3) as response:
                    image_data = response.read()
                image = pygame.image.load(io.BytesIO(image_data))
            else:
                if not os.path.exists(path): return None
                image = pygame.image.load(path)
            image = image.convert_alpha()
            if image.get_at((0, 0)).a == 255:  
                bg_color = image.get_at((0, 0))
                image.set_colorkey(bg_color)
            ratio = width / image.get_width()
            target_height = int(image.get_height() * ratio)
            image = pygame.transform.smoothscale(image, (width, target_height))
            return image
    except Exception as e:
        print(f"加载图片失败 ({path}): {e}")
        return None

def draw_music_notes(surface, cx, cy, now):
    for i in range(3):
        offset_x = math.sin(now * 5 + i) * 20
        offset_y = (now * 30 + i * 30) % 60 
        alpha = max(0, 255 - int(offset_y * 4))
        if alpha > 0:
            color = (255, 100, 150, alpha)
            temp = pygame.Surface((20, 20), pygame.SRCALPHA)
            pygame.draw.circle(temp, color, (5, 15), 5)
            pygame.draw.line(temp, color, (9, 12), (9, 0), 2)
            pygame.draw.arc(temp, color, (5, 0, 10, 10), 0, 3.14, 2)
            surface.blit(temp, (cx - 20 + offset_x + i*20, cy - 60 - offset_y))

def draw_background_and_cat(surface, is_blinking, is_talking, is_typing, is_singing, mouth_open, char_images, show_code_face, expression="normal", idle_state="normal", look_x=0, look_y=0):
    now = time.time()
    offset = CFG.get("global", {}).get("character_offset", [300, 140])
    base_x, base_y = offset[0], offset[1]
    
    if is_singing:
        idle_sway_x = math.sin(now * 8.0) * 10
        active_bounce_y = math.sin(now * 10) * 3
        angle = math.sin(now * 8.0) * 8
        idle_breath_y = 0
    elif idle_state == "sleep":
        idle_sway_x = math.sin(now * 0.5) * 2
        idle_breath_y = math.sin(now * 1.0) * 1.5
        active_bounce_y = 3 
        angle = 5 
    else:
        idle_sway_x = math.sin(now * 2.0) * 3
        idle_breath_y = math.sin(now * 1.5) * 1.5
        active_bounce_y = 0
        angle = math.sin(now * 2.0) * 1.5
        
    if is_talking and not is_singing:
        active_bounce_y = math.sin(now * 35) * 3.5 - 3 
        idle_sway_x = 0
        angle = 0
    elif is_typing:
        active_bounce_y = math.sin(now * 20) * 2 - 1.5
        
    draw_cx = base_x + idle_sway_x
    draw_cy = base_y + idle_breath_y + active_bounce_y

    char_layer = pygame.Surface((600, 400), pygame.SRCALPHA)
    base_cx, base_cy = 300, 140

    img = None
    if char_images:
        if not show_code_face and expression in char_images and char_images[expression]:
            img = char_images[expression]
        elif "normal" in char_images:
            img = char_images["normal"]
    
    if img:
        if isinstance(img, GifPlayer):
            current_surf = img.get_current_surface()
        else:
            current_surf = img
        rect = current_surf.get_rect(center=(base_cx, base_cy))
        char_layer.blit(current_surf, rect)
    else:
        def get_bezier(p0, p1, p2, num=20):
            pts = []
            for i in range(num + 1):
                t = i / num
                x = (1 - t)**2 * p0[0] + 2 * (1 - t) * t * p1[0] + t**2 * p2[0]
                y = (1 - t)**2 * p0[1] + 2 * (1 - t) * t * p1[1] + t**2 * p2[1]
                pts.append((x, y))
            return pts

        outline_pts = []
        outline_pts += get_bezier((180, 260), (120, 190), (160, 100))
        outline_pts += get_bezier((160, 100), (165, 50), (195, 30))
        outline_pts += get_bezier((195, 30), (215, 65), (240, 80))
        outline_pts += get_bezier((240, 80), (300, 70), (360, 80))
        outline_pts += get_bezier((360, 80), (385, 65), (405, 30))
        outline_pts += get_bezier((405, 30), (435, 50), (440, 100))
        outline_pts += get_bezier((440, 100), (480, 190), (420, 260))
        outline_pts.append((420, 270))
        outline_pts.append((180, 270))

        pygame.draw.polygon(char_layer, COLOR_CAT, outline_pts)
        pygame.draw.lines(char_layer, COLOR_OUTLINE, True, outline_pts, 4)
        show_code_face = True

    if show_code_face:
        if is_singing:
            singing_mouth_open = (int(now * 8) % 2 == 0)
            exp_manager.draw(char_layer, base_cx, base_cy, False, True, singing_mouth_open, expression, look_x, look_y)
        else:
            if idle_state == "sleep" and expression == "normal":
                exp_manager.draw(char_layer, base_cx, base_cy, is_blinking, is_talking, mouth_open, "sleep", look_x, look_y)
            else:
                exp_manager.draw(char_layer, base_cx, base_cy, is_blinking, is_talking, mouth_open, expression, look_x, look_y)

    if angle != 0:
        rotated_layer = pygame.transform.rotate(char_layer, angle)
        rect = rotated_layer.get_rect(center=(draw_cx, draw_cy + 70))
        surface.blit(rotated_layer, rect)
    else:
        rect = char_layer.get_rect(center=(draw_cx, draw_cy + 70))
        surface.blit(char_layer, rect)

    if is_singing and show_code_face:
        mic_cx = int(draw_cx + 40)
        mic_cy = int(draw_cy + 35)  
        pygame.draw.circle(surface, (40, 40, 40), (mic_cx, mic_cy), 12)
        pygame.draw.circle(surface, (100, 200, 255), (mic_cx, mic_cy), 8)
        pygame.draw.line(surface, (150, 150, 150), (mic_cx, mic_cy + 10), (mic_cx - 10, mic_cy + 25), 5)
        draw_music_notes(surface, int(draw_cx), int(draw_cy), now)

    pygame.draw.rect(surface, COLOR_DESK, (0, 250, 600, 150))
    pygame.draw.line(surface, COLOR_OUTLINE, (0, 250), (600, 250), 4)

def draw_paw(surface, cx, cy, w, h, is_pressed, show_paw_pad=True):
    r = w // 2
    pygame.draw.circle(surface, COLOR_CAT, (cx, cy - h + r), r)
    pygame.draw.rect(surface, COLOR_CAT, (cx - r, cy - h + r, w, h - r))
    pygame.draw.arc(surface, COLOR_OUTLINE, (cx - r, cy - h, w, w), 0, math.pi, 4)
    pygame.draw.line(surface, COLOR_OUTLINE, (cx - r, cy - h + r), (cx - r, cy), 4)
    pygame.draw.line(surface, COLOR_OUTLINE, (cx + r, cy - h + r), (cx + r, cy), 4)
    pygame.draw.line(surface, COLOR_OUTLINE, (cx - r, cy), (cx + r, cy), 4)

    if not is_pressed and show_paw_pad:
        pygame.draw.ellipse(surface, COLOR_PAW, (cx - 8, cy - 11, 16, 9))
        pygame.draw.circle(surface, COLOR_PAW, (cx - 7, cy - 16), 3.5)
        pygame.draw.circle(surface, COLOR_PAW, (cx + 7, cy - 16), 3.5)
        pygame.draw.circle(surface, COLOR_PAW, (cx, cy - 19), 3.5)

def draw_mouse_hand(surface, mx, my, is_pressed):
    pygame.draw.ellipse(surface, COLOR_MOUSEPAD, (20, 265, 180, 100))
    pygame.draw.ellipse(surface, COLOR_OUTLINE, (20, 265, 180, 100), 2)
    m_rect = pygame.Rect(mx - 18, my - 28, 36, 56)
    pygame.draw.rect(surface, COLOR_MOUSE, m_rect, border_radius=18)
    if is_pressed:
        hl_rect = pygame.Rect(mx, my, 18, 28)
        pygame.draw.rect(surface, COLOR_MOUSE_HL, hl_rect, border_bottom_right_radius=18)
    pygame.draw.rect(surface, COLOR_OUTLINE, m_rect, 3, border_radius=18)
    pygame.draw.line(surface, COLOR_OUTLINE, (mx, my), (mx, my + 28), 3)
    cy = my + 2
    if is_pressed: cy += 2
    draw_paw(surface, mx, cy, 28, 24, True, False)

def draw_keyboard_hand(surface, is_typing_all, active_chars_all, font):
    # 梯形底板，完全包住按键
    pygame.draw.polygon(surface, COLOR_KEY_BASE, [(190, 245), (590, 245), (600, 400), (180, 400)])
    
    kb_font = pygame.font.Font(None, 18)
    
    for k in keys_data:
        rect = k["rect"]
        char = k["char"]
        
        is_active = (char != "" and char in active_chars_all) or (char == "" and "SPACE" in active_chars_all)
        
        bg_color = COLOR_KEY_HL if is_active else COLOR_KEY
        pygame.draw.rect(surface, bg_color, rect, border_radius=3)
        pygame.draw.rect(surface, COLOR_OUTLINE, rect, 1, border_radius=3)
        
        if char == "":
            continue
            
        text_surf = kb_font.render(char, True, (255, 255, 255))
        text_surf = pygame.transform.rotate(text_surf, 180)
        text_rect = text_surf.get_rect(center=rect.center)
        surface.blit(text_surf, text_rect)

    # 【核心修改】默认待机时，手放在键盘前面的桌子边缘
    target_x, target_y = 350, 390 
    
    if is_typing_all and active_chars_all:
        target_char = list(active_chars_all)[0]
        for k in keys_data:
            match = (k["char"] == target_char) or (k["char"] == "" and target_char == "SPACE")
            if match:
                target_x = k["rect"].centerx
                target_y = k["rect"].centery - 5 
                break
                
    jitter = random.randint(-1, 1) if is_typing_all else 0
    cx, cy = target_x, target_y + jitter
    
    if is_typing_all: draw_paw(surface, cx, cy + 4, 28, 24, True, False)
    else: draw_paw(surface, cx, cy - 2, 28, 34, False, True)