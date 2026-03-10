import pygame
import math
import random
import sys
import asyncio
from collections import deque

pygame.init()
WIDTH, HEIGHT = 1920, 1080
screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.SCALED | pygame.RESIZABLE)
pygame.display.set_caption("Neon Archers: Elite Edition")
clock = pygame.time.Clock()

# --- RENKLER ---
BLACK       = (8, 8, 14)
NEON_BLUE   = (0, 200, 255)
NEON_RED    = (255, 60, 60)
NEON_YELLOW = (255, 220, 0)
NEON_GREEN  = (50, 255, 120)
NEON_ORANGE = (255, 140, 0)
GRAY        = (120, 120, 130)
DIM_GROUND  = (40, 40, 55)
WHITE       = (240, 240, 255)

# --- FIZIK ---
GRAVITY   = 900
GROUND_Y  = 900
MAX_POWER = 1700
JUMP_VEL  = -700


# =========================================================
#  YARDIMCI FONKSIYONLAR
# =========================================================
# Glow önbelleği - her frame yeni surface yaratmayı önler
_glow_cache = {}

def draw_glow(surface, color, pos, radius, alpha=18):
    r = int(radius)
    if r <= 0: return
    key = (r, color, alpha)
    if key not in _glow_cache:
        surf = pygame.Surface((r*2, r*2), pygame.SRCALPHA)
        pygame.draw.circle(surf, (*color, alpha),   (r, r), r)
        pygame.draw.circle(surf, (*color, alpha*3), (r, r), int(r*0.55))
        pygame.draw.circle(surf, (*color, 255),     (r, r), max(2, int(r*0.18)))
        _glow_cache[key] = surf
        if len(_glow_cache) > 120:   # cache patlamasını önle
            _glow_cache.pop(next(iter(_glow_cache)))
    surface.blit(_glow_cache[key], (pos[0]-r, pos[1]-r), special_flags=pygame.BLEND_RGB_ADD)


def draw_text_centered(surface, text, font, color, cx, cy, glow=False):
    surf = font.render(text, True, color)
    rect = surf.get_rect(center=(cx, cy))
    if glow:
        for ddx, ddy in [(-2,0),(2,0),(0,-2),(0,2)]:
            gs = font.render(text, True, color)
            surface.blit(gs, (rect.x+ddx*2, rect.y+ddy*2))
    surface.blit(surf, rect)


def predict_trajectory(sx, sy, vx, vy, column_rect, wind=0.0, steps=80, dt=0.018):
    x, y = sx, sy
    for _ in range(steps):
        vx += wind * dt
        x  += vx * dt
        y  += vy * dt
        vy += GRAVITY * dt
        if column_rect.collidepoint(x, y):
            return x, y, "column"
        if y >= GROUND_Y:
            return x, GROUND_Y, "ground"
        if x < -50 or x > WIDTH + 50:
            return x, y, "out"
    return x, y, "timeout"


def solve_ballistic(sx, sy, tx, ty, speed, column_rect, wind=0.0):
    dx = tx - sx
    best_vx, best_vy, best_score = None, None, float('inf')
    # Açı aralığını daralttık: 87 → 37 iterasyon, adım 2 derece
    for angle_deg in range(-76, 5, 2):
        angle = math.radians(angle_deg)
        vx = math.cos(angle) * speed
        vy = math.sin(angle) * speed
        if (dx > 0 and vx < 0) or (dx < 0 and vx > 0):
            continue
        lx, ly, _ = predict_trajectory(sx, sy, vx, vy, column_rect, wind, steps=80)
        dist = math.hypot(lx - tx, ly - ty)
        if dist < best_score:
            best_score = dist
            best_vx, best_vy = vx, vy
    return best_vx, best_vy, best_score


# =========================================================
#  PARTIKUL
# =========================================================
class Particle:
    __slots__ = ('x','y','vx','vy','color','life','max_life','size','grav')
    def __init__(self, x, y, color, vx, vy, life, size):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.color = color
        self.life = self.max_life = life
        self.size = size
        self.grav = GRAVITY * 0.35

    def update(self, dt):
        self.x  += self.vx * dt
        self.y  += self.vy * dt
        self.vy += self.grav * dt
        self.life -= dt
        return self.life > 0

    def draw(self, surface):
        t = self.life / self.max_life
        r = max(1, int(self.size * t))
        # Direkt çiz - her frame yeni surface yaratmak yerine rengi karartarak simüle et
        cr = int(self.color[0] * t)
        cg = int(self.color[1] * t)
        cb = int(self.color[2] * t)
        pygame.draw.circle(surface, (cr, cg, cb), (int(self.x), int(self.y)), r)


def spawn_hit(particles, x, y, color, n=8):
    for _ in range(n):
        particles.append(Particle(x, y, color,
            random.uniform(-340,340), random.uniform(-480,-40),
            random.uniform(0.3, 0.75), random.randint(3,6)))


def spawn_big_hit(particles, x, y, color):
    for _ in range(18):
        particles.append(Particle(x, y, color,
            random.uniform(-520,520), random.uniform(-680,-30),
            random.uniform(0.5, 1.1), random.randint(4,9)))


# =========================================================
#  FLOATING TEXT
# =========================================================
class FloatingText:
    def __init__(self, x, y, text, color):
        self.x, self.y = float(x), float(y)
        self.text = text
        self.color = color
        self.life = 1.7
        self.max_life = 1.7
        self.vy = -85.0

    def update(self, dt):
        self.y  += self.vy * dt
        self.vy *= 0.93
        self.life -= dt
        return self.life > 0

    def draw(self, surface, font):
        t = self.life / self.max_life
        alpha = int(255 * min(t * 2.5, 1.0))
        s = font.render(self.text, True, self.color)
        s.set_alpha(alpha)
        surface.blit(s, s.get_rect(center=(int(self.x), int(self.y))))


# =========================================================
#  SUTUN
# =========================================================
class Column:
    def __init__(self):
        self.w, self.h = 36, 360
        self.x = WIDTH//2 - self.w//2
        self.base_y = GROUND_Y - self.h
        self.rect = pygame.Rect(self.x, self.base_y, self.w, self.h)
        self.time = random.uniform(0, math.pi*2)
        self.dy = 0

    def update(self, dt):
        self.time += dt
        new_y = int(self.base_y + math.sin(self.time * 1.8) * 140)
        self.dy = new_y - self.rect.y
        self.rect.y = new_y

    def draw(self, surface):
        pygame.draw.rect(surface, (50,50,68), self.rect)
        pygame.draw.rect(surface, (150,150,195), self.rect, 2)
        draw_glow(surface, (140,140,215), (self.rect.centerx, self.rect.top),    14, alpha=32)
        draw_glow(surface, (140,140,215), (self.rect.centerx, self.rect.bottom), 11, alpha=20)


# =========================================================
#  OK (Sadece Normal)
# =========================================================
class Arrow:
    def __init__(self, x, y, vx, vy, color, is_player):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.color = color
        self.is_player = is_player
        self.is_stuck  = False
        self.active    = True
        self.angle     = math.atan2(vy, vx)
        self.trail     = deque(maxlen=10)
        self.stuck_col = None
        self.rel_y     = 0.0

    def damage(self):
        return 20

    def update(self, dt, col, p_rect, e_rect, particles, wind=0.0):
        if not self.active:
            return None
        if not self.is_stuck:
            self.trail.append((self.x, self.y))
            self.vx += wind * dt
            self.x  += self.vx * dt
            self.y  += self.vy * dt
            self.vy += GRAVITY * dt
            self.angle = math.atan2(self.vy, self.vx)

            if col.rect.collidepoint(self.x, self.y):
                self.is_stuck = True
                self.stuck_col = col
                self.rel_y = self.y - col.rect.y
                spawn_hit(particles, self.x, self.y, GRAY, 8)

            if self.is_player and e_rect.collidepoint(self.x, self.y):
                self.active = False
                headshot = self.y < e_rect.y + e_rect.height * 0.33
                return "headshot" if headshot else "hit_enemy"

            if not self.is_player and p_rect.collidepoint(self.x, self.y):
                self.active = False
                headshot = self.y < p_rect.y + p_rect.height * 0.33
                return "headshot_player" if headshot else "hit_player"

            if self.x < -160 or self.x > WIDTH+160 or self.y > HEIGHT+160:
                self.active = False
        else:
            if self.stuck_col:
                self.y = self.stuck_col.rect.y + self.rel_y
            if self.y > HEIGHT + 60:
                self.active = False
        return None

    def draw(self, surface):
        if not self.active: return
        tr = list(self.trail)
        for i, (tx, ty) in enumerate(tr):
            t = i / max(len(tr), 1)
            r = max(1, int(2.5*t))
            cr = int(self.color[0]*t); cg = int(self.color[1]*t); cb = int(self.color[2]*t)
            pygame.draw.circle(surface, (cr,cg,cb), (int(tx), int(ty)), r)

        length = 28
        ex = self.x - math.cos(self.angle)*length
        ey = self.y - math.sin(self.angle)*length
        pygame.draw.line(surface, self.color, (int(self.x),int(self.y)), (int(ex),int(ey)), 3)
        draw_glow(surface, self.color, (int(self.x),int(self.y)), 11)


# =========================================================
#  OYUNCU VE DUSMAN
# =========================================================
class Player:
    def __init__(self, x, color, speed, is_right=False):
        self.x = float(x)
        self.y = float(GROUND_Y - 56)
        self.vy = 0.0
        self.color  = color
        self.speed  = speed
        self.is_right  = is_right
        self.on_ground = True
        self.hp    = 100
        self.width = 64
        self.height = 136
        self.hit_flash = 0.0

    @property
    def rect(self):
        return pygame.Rect(int(self.x-32), int(self.y-84), self.width, self.height)

    def jump(self):
        if self.on_ground:
            self.vy = JUMP_VEL
            self.on_ground = False

    def update(self, dt, col_left, col_right):
        self.hit_flash = max(0, self.hit_flash - dt)

        if not self.on_ground:
            fall_mult = 2.3 if self.vy > 0 else 1.0
            self.vy += GRAVITY * fall_mult * dt
            self.y  += self.vy * dt
            if self.y >= GROUND_Y - 56:
                self.y = GROUND_Y - 56
                self.vy = 0
                self.on_ground = True

        self.x = max(30.0, min(self.x, float(WIDTH-30)))
        if not self.is_right and self.x > col_left - 30:
            self.x = col_left - 30
        if self.is_right and self.x < col_right + 30:
            self.x = col_right + 30

    def take_damage(self, dmg):
        self.hp = max(0, self.hp - dmg)
        self.hit_flash = 0.3

    def draw(self, surface, aim_angle, is_aiming):
        x, y = int(self.x), int(self.y)
        c = WHITE if self.hit_flash > 0 else self.color

        # Gövde (torso)
        pygame.draw.line(surface, c, (x, y),       (x, y-64),    6)
        # Bacaklar
        pygame.draw.line(surface, c, (x, y),       (x-32, y+56), 6)
        pygame.draw.line(surface, c, (x, y),       (x+32, y+56), 6)
        # Kafa parıltısı
        draw_glow(surface, self.color, (x, y-76), 26)

        # Kol / ok
        arm_len = 44
        hx = x + math.cos(aim_angle)*arm_len
        hy = (y-44) + math.sin(aim_angle)*arm_len
        pygame.draw.line(surface, c, (x, y-44), (int(hx), int(hy)), 6)

        if is_aiming:
            arc_rect = pygame.Rect(0, 0, 88, 88)
            arc_rect.center = (int(hx), int(hy))
            pygame.draw.arc(surface, c, arc_rect,
                            -aim_angle-math.pi/2, -aim_angle+math.pi/2, 4)


# =========================================================
#  OYUNCU PROFILI — Gelismis Makine Ogrenimi (v2)
# =========================================================
class PlayerProfile:
    """
    Oyuncunun davranisini cok boyutlu analiz eder:
      • Pozisyon isi-haritasi  (hangi x-bolgelerinde durmayi sever)
      • Atis acisi histogrami   (en sik kullandigi acilari hatirlar)
      • Ritim tutarlilik skoru  (ne kadar tahmin edilebilir)
      • Momentum takibi         (atis sirasinda hareket ediyor mu?)
      • Kazanma orani analizi   (son turlardaki trend)
      • Panik atis tespiti      (hasar alinca hemen mi atiyor?)
    """
    def __init__(self):
        self.rounds        = []
        self.rounds_played = 0
        self._cur          = self._blank()

        # Turlararasi kalici birikim
        self.angle_hist  = {}   # { derece_dilimi -> toplam_sayi }
        self.pos_hist    = {}   # { x_bolgesi(0-9) -> toplam_sayi }
        self._prev_pos   = None # Son kaydedilen x (hiz tahmini icin)

    # ---------------------------------------------------------
    def _blank(self):
        return {
            "positions":    [],
            "velocities":   [],   # Atis anindaki x-hizlari
            "shot_times":   [],
            "shot_angles":  [],
            "shot_powers":  [],
            "jumps":        0,
            "shots":        0,
            "avg_x":        200.0,
            "aggression":   0.5,
            "rhythm":       1.5,
            "time":         0.0,
            "player_won":   False,
            "panic_shots":  0,    # Hasar aldiktan hemen sonraki atis sayisi
            "last_dmg_t":  -999,  # Son hasar alinan zaman
            "momentum_shots": 0,  # Hareket ederken atilanlar
        }

    # ---------------------------------------------------------
    # Ana loop tarafindan cagrilan metodlar (imza degismedi)
    def tick(self, dt):
        self._cur["time"] += dt

    def record_pos(self, x):
        c = self._cur
        # Hiz tahmini: art arda iki pozisyon arasindaki fark (dt=0.25s)
        if self._prev_pos is not None:
            c["velocities"].append((x - self._prev_pos) / 0.25)
        self._prev_pos = x
        c["positions"].append(x)
        # Kumulatif pozisyon isi-haritasi
        zone = min(9, max(0, int(x / (WIDTH / 10))))
        self.pos_hist[zone] = self.pos_hist.get(zone, 0) + 1

    def record_jump(self):
        self._cur["jumps"] += 1

    def record_shot(self, angle, power):
        c = self._cur
        c["shots"] += 1
        c["shot_times"].append(c["time"])
        c["shot_angles"].append(angle)
        c["shot_powers"].append(power)
        # Panik atisi: hasar alindiktan 0.45s icinde
        if c["time"] - c["last_dmg_t"] < 0.45:
            c["panic_shots"] += 1
        # Momentum atisi: hareket ederken mi?
        if c["velocities"] and abs(c["velocities"][-1]) > 40:
            c["momentum_shots"] += 1
        # Atis acisi histogrami
        bucket = int(math.degrees(angle) / 8) * 8
        self.angle_hist[bucket] = self.angle_hist.get(bucket, 0) + 1

    def notify_player_hit(self):
        """Oyuncu hasar aldiginda AI.update() tarafindan cagrilir."""
        self._cur["last_dmg_t"] = self._cur["time"]

    def finalize_round(self, player_won):
        c = self._cur
        self.rounds_played += 1
        if c["positions"]:
            c["avg_x"]      = sum(c["positions"]) / len(c["positions"])
            c["aggression"] = min(1.0, max(0.0, (c["avg_x"] - 80) / (WIDTH // 2 - 100)))
        times = c["shot_times"]
        if len(times) >= 2:
            gaps = [times[i+1] - times[i] for i in range(len(times)-1)]
            c["rhythm"] = sum(gaps) / len(gaps)
        else:
            c["rhythm"] = 2.5
        c["player_won"] = player_won
        self.rounds.append(c)
        self._cur      = self._blank()
        self._prev_pos = None

    # ---------------------------------------------------------
    @property
    def n(self): return len(self.rounds)

    def wavg(self, key, default=0.5):
        """Son turlara daha fazla agirlik veren agirlikli ortalama."""
        if not self.rounds: return default
        vals = []
        for i, r in enumerate(self.rounds):
            if key in r:
                # Son tur agirlik=3, onceki=2, daha oncekiler=1
                w = 3 if i == len(self.rounds)-1 else (2 if i == len(self.rounds)-2 else 1)
                vals.append((r[key], w))
        if not vals: return default
        total_w = sum(w for _, w in vals)
        return sum(v*w for v, w in vals) / total_w

    # ---------------------------------------------------------
    # Temel kararlar
    def is_aggressive(self):   return self.wavg("aggression") > 0.52
    def jumps_a_lot(self):     return self.wavg("jumps", 0) > 3.5
    def shoots_fast(self):     return self.wavg("rhythm", 2.0) < 1.1

    def rhythm_consistency(self):
        rhythms = [r["rhythm"] for r in self.rounds]
        if len(rhythms) < 2: return 0.5
        mean = sum(rhythms) / len(rhythms)
        var  = sum((r - mean)**2 for r in rhythms) / len(rhythms)
        return max(0.0, 1.0 - var * 0.8)

    def adaptation_level(self):
        return min(5, self.n)

    # ---------------------------------------------------------
    # Yeni gelismis analizler
    def win_rate(self):
        if not self.rounds: return 0.5
        return sum(1 for r in self.rounds if r.get("player_won")) / len(self.rounds)

    def recent_win_rate(self, last_n=3):
        recent = self.rounds[-last_n:]
        if not recent: return 0.5
        return sum(1 for r in recent if r.get("player_won")) / len(recent)

    def is_panic_shooter(self):
        """Hasar alinca hemen atis yapiyor mu?"""
        total  = sum(r.get("shots", 0) for r in self.rounds)
        panics = sum(r.get("panic_shots", 0) for r in self.rounds)
        return total > 0 and (panics / total) > 0.22

    def moves_while_shooting(self):
        """Atis yaparken genellikle hareket ediyor mu?"""
        total    = sum(r.get("shots", 0) for r in self.rounds)
        momentum = sum(r.get("momentum_shots", 0) for r in self.rounds)
        return total > 0 and (momentum / total) > 0.40

    def typical_shot_power(self):
        """Son turlardaki ortalama atis gucu."""
        powers = []
        for r in self.rounds[-4:]:
            powers.extend(r.get("shot_powers", []))
        return sum(powers) / len(powers) if powers else MAX_POWER * 0.6

    def shot_angle_variance(self):
        """Dusuk = tahmin edilebilir, Yuksek = unpredictable."""
        angles = []
        for r in self.rounds:
            angles.extend(r.get("shot_angles", []))
        if len(angles) < 4: return 1.0
        mean = sum(angles) / len(angles)
        var  = sum((a - mean)**2 for a in angles) / len(angles)
        return min(1.0, var)

    def most_common_angle(self):
        """En sik kullanilan atis acisi (radyan)."""
        if not self.angle_hist: return None
        bucket = max(self.angle_hist, key=self.angle_hist.get)
        return math.radians(bucket + 4)

    def preferred_x_zone(self):
        """Oyuncunun en cok tercih ettigi x bolgesi."""
        if not self.pos_hist: return WIDTH // 4
        zone = max(self.pos_hist, key=self.pos_hist.get)
        return zone * (WIDTH // 10) + (WIDTH // 20)

    def avg_velocity_at_shot(self):
        """Atis sirasindaki ortalama x hizi."""
        all_v = []
        for r in self.rounds:
            all_v.extend(r.get("velocities", []))
        return sum(all_v) / len(all_v) if all_v else 0.0

    # ---------------------------------------------------------
    def summary(self):
        if self.n == 0: return "Kesif turu"
        parts = []
        wr = self.recent_win_rate()
        if wr > 0.65:
            parts.append(f"Son {min(self.n,3)} turda Mavi KAZANIYOR")
        if self.is_aggressive():
            parts.append("Saldirgan->Mesafe Koru")
        else:
            parts.append("Savunmaci->Baski Kur")
        if self.jumps_a_lot():   parts.append("Zipliyor->Inise Ates")
        if self.shoots_fast():   parts.append("Hizli Atici->Temkinli")
        if self.is_panic_shooter(): parts.append("Panik Atici->Hasar Ver")
        if self.moves_while_shooting(): parts.append("Mobil->Nisan Tahmin")
        return "  |  ".join(parts[:3]) if parts else "Standart"


# =========================================================
#  GELISMIS DUSMAN AI — Cok Katmanli Makine Ogrenimi (v2)
# =========================================================
#
#  Strateji Modlari:
#    scout    — Ilk tur: kesfet, veri topla
#    sniper   — Tahmin edilebilir oyunculara uzaktan kelle vurur
#    pressure — Kazanan oyuncuya baskı uygular, hizli atisla bunaltirir
#    counter  — Ritim oyuncusuna kendi ritimiyle karsilik verir
#    hunter   — Oyuncunun favori pozisyonunu hedef alir
#
#  Gelismis Ozellikler:
#    • Lead targeting: oyuncunun nereye gidecegini tahmin ederek atislar
#    • Feint (aldatma): ileri seviyede sahte nisan gostererek yaniltir
#    • HP-aware agresyon: canı azaldıkça/çokken davranış değişir
#    • Burst mod: panik atici oyuncuya arka arkaya atış yapar
#    • Proaktif dodge: tarihsel atis acilarından kaçinma pozisyonu alir
#    • Velocity prediction: hareket eden hedefe doğru konum tahmini
# =========================================================
class EnemyAI:
    def __init__(self, profile: PlayerProfile):
        self.profile   = profile
        self.aim_angle = math.pi

        self.shoot_timer  = 0.0
        self.state_timer  = 0.0
        self.dodge_cd     = 0.0
        self.rhythm_timer = 0.0

        # Strateji motoru
        self.strategy        = "scout"
        self.strategy_timer  = 0.0
        self.prev_strategy   = "scout"

        # Lead targeting
        self._last_px        = -1.0
        self._last_pt        = 0.0
        self._px_vel_est     = 0.0   # Tahmin edilen oyuncu x-hizi
        self._internal_time  = 0.0

        # Feint (aldatma)
        self.feint_active    = False
        self.feint_angle     = 0.0
        self.feint_timer     = 0.0

        # Burst modu
        self.burst_count     = 0
        self.burst_timer     = 0.0

        # Dodge yonu hafizasi
        self.dodge_dir       = 1     # +1: saga, -1: sola
        self.dodge_jump_cd   = 0.0

        # Oyuncu HP takibi (hasar tespiti icin)
        self._last_player_hp = 100
        self._player_hit_t   = -999.0

        # Strateji parametreleri
        self.desired_dist     = 480.0
        self.move_mult        = 1.0
        self.shoot_base       = 1.5
        self.predict_jumps    = False
        self.punish_rhythm    = False
        self.speed_bias       = 0.0
        self.accuracy_boost   = 0.0

        self._build_strategy()

    # ---------------------------------------------------------
    def _build_strategy(self):
        p = self.profile
        if p.n == 0:
            return

        # Pozisyon tercihi
        if p.is_aggressive():
            self.desired_dist = min(660, 560 + p.n * 15)
            self.move_mult    = 0.85
        else:
            self.desired_dist = max(300, 480 - p.n * 22)
            self.move_mult    = 1.45

        self.shoot_base       = max(0.50, 1.5 - p.n * 0.15)
        if p.shoots_fast():
            self.shoot_base   = max(0.38, self.shoot_base - 0.25)

        self.predict_jumps    = p.jumps_a_lot()
        self.punish_rhythm    = p.rhythm_consistency() > 0.50 and p.n >= 1
        self.speed_bias       = 75.0 * min(p.n, 4)
        self.accuracy_boost   = min(0.90, p.n * 0.20)

        if self.punish_rhythm:
            self.rhythm_timer = p.wavg("rhythm", 1.5) * 0.82

        self._pick_macro_strategy()

    def _pick_macro_strategy(self):
        """Veriye dayali strateji secimi."""
        p = self.profile
        if p.n == 0:
            self.strategy = "scout"
            return

        wr = p.recent_win_rate()

        # Oyuncu son turlarda kazaniyorsa baskı
        if wr > 0.60 and p.n >= 2:
            self.strategy = "pressure"
        # Tahmin edilebilir aci varsa sniper
        elif p.shot_angle_variance() < 0.35 and not p.is_aggressive() and p.n >= 2:
            self.strategy = "sniper"
        # Panik atici ise counter
        elif p.is_panic_shooter() and p.n >= 1:
            self.strategy = "counter"
        # Belirli konumu varsa hunter
        elif p.n >= 3 and not p.moves_while_shooting():
            self.strategy = "hunter"
        elif p.is_aggressive():
            self.strategy = "pressure"
        else:
            self.strategy = "sniper"

    # ---------------------------------------------------------
    def _estimate_player_velocity(self, player_x, dt):
        """Her frame oyuncunun x-hizini tahmin eder."""
        if self._last_px >= 0 and dt > 0.001:
            raw = (player_x - self._last_px) / dt
            # Exponential moving average (smooth)
            self._px_vel_est = self._px_vel_est * 0.72 + raw * 0.28
        self._last_px = player_x

    def _lead_target(self, enemy_x, enemy_y, player, speed, wind=0.0):
        """
        Hareket eden oyuncuya lead targeting.
        Okun varis suresini tahmin ederek hedefi ileriye kaydirır.
        3 iterasyon ile yakinsar.
        """
        tx, ty = player.x, player.y - 55
        dist   = math.hypot(tx - enemy_x, ty - (enemy_y - 22))
        if dist < 5 or abs(self._px_vel_est) < 30:
            return tx, ty  # Duran oyuncu icin lead gereksiz

        for _ in range(3):
            travel_t = dist / max(speed * 0.65, 150)
            lead_x   = player.x + self._px_vel_est * travel_t
            # Oyuncunun kendi tarafinda kalacak sekilde sinirla
            lead_x   = max(30.0, min(lead_x, float(WIDTH // 2 - 50)))
            new_dist = math.hypot(lead_x - enemy_x, ty - (enemy_y - 22))
            if abs(new_dist - dist) < 6:
                break
            dist = new_dist
            tx   = lead_x

        return tx, ty

    def _predict_player_landing(self, player):
        """Ziplayan oyuncunun yere inecegi noktayi ve suresini tahmin et."""
        if player.on_ground:
            return player.x, player.y - 44, 0.3
        vy  = player.vy
        dy  = (GROUND_Y - 56) - player.y
        a, b, c = 0.5 * GRAVITY * 2.3, vy, -dy
        disc = b*b - 4*a*c
        if disc < 0:
            return player.x, player.y - 44, 0.3
        t = (-b + math.sqrt(disc)) / (2*a)
        return player.x, float(GROUND_Y - 56) - 44, max(0.05, t)

    def _check_incoming_trajectory(self, arrows, enemy, wind):
        """
        Gelen her ok icin matematiksel carpisma tahmini.
        En yakin tehdidi ve tahmini y-pozisyonunu dondurur.
        """
        best_threat = False
        best_pred_y = 0
        min_t       = 999.0
        for arr in arrows:
            if not (arr.is_player and arr.active and arr.vx > 0):
                continue
            dx = enemy.x - arr.x
            if not (0 < dx < 650):
                continue
            t = dx / max(1.0, arr.vx)
            if t >= 1.1:
                continue
            pred_y = arr.y + arr.vy * t + 0.5 * GRAVITY * t**2
            # Hitbox: bas 20px yukari, beden 68px
            if (enemy.y - 78) <= pred_y <= (enemy.y + 12):
                if t < min_t:
                    min_t       = t
                    best_threat = True
                    best_pred_y = pred_y
        return best_threat, best_pred_y

    def _proactive_angle_dodge(self, enemy, player):
        """
        Oyuncunun en sik kullandigi atis acisindan uzaklas.
        Seviye 3+ aktif.
        """
        if self.profile.n < 3:
            return False
        if self.profile.shot_angle_variance() > 0.38:
            return False  # Cok degisken, tahmin yapilamaz
        common = self.profile.most_common_angle()
        if common is None:
            return False
        # O acinin bizi vuracagi tahmini x noktasi
        proj_x = player.x + math.cos(common) * 380
        if abs(enemy.x - proj_x) < 70:
            return True
        return False

    # ---------------------------------------------------------
    def update(self, dt, enemy, player, column, arrows, particles, wind, difficulty):
        self._internal_time += dt
        self.dodge_cd        = max(0, self.dodge_cd - dt)
        self.shoot_timer    += dt
        self.state_timer    -= dt
        self.rhythm_timer   -= dt
        self.strategy_timer -= dt
        self.burst_timer     = max(0, self.burst_timer - dt)
        self.feint_timer     = max(0, self.feint_timer - dt)
        self.dodge_jump_cd   = max(0, self.dodge_jump_cd - dt)

        col_rect = column.rect

        # === Oyuncu hiz tahmini ===
        self._estimate_player_velocity(player.x, dt)

        # === Oyuncu HP degisimi tespiti ===
        if player.hp < self._last_player_hp:
            self._player_hit_t = self._internal_time
            self.profile.notify_player_hit()
            # Panik mod: oyuncu hasar alinca burst atisi tetikle
            if self.profile.n >= 2 and self.profile.is_panic_shooter():
                if self.burst_count == 0:
                    self.burst_count = random.randint(2, 3)
                    self.burst_timer = 0.20
        self._last_player_hp = player.hp

        # === Mid-round strateji yenileme ===
        if self.strategy_timer <= 0 and self.profile.n >= 2:
            self.strategy_timer = random.uniform(5.0, 10.0)
            old = self.strategy
            self._pick_macro_strategy()
            # Strateji degistiyse hafif bir yavas-yeniden-konumlan
            if self.strategy != old:
                self.state_timer = 0.0  # Aninda yeniden hesapla

        # === Matematiksel Evasion (Dodge) ===
        is_threat, pred_y = self._check_incoming_trajectory(arrows, enemy, wind)
        if is_threat and self.dodge_cd <= 0:
            self.dodge_cd = max(0.28, 0.85 - self.profile.n * 0.09)

            # Ok beden ortasina geliyorsa zipla
            if pred_y > enemy.y - 32 and enemy.on_ground and self.dodge_jump_cd <= 0:
                enemy.jump()
                self.dodge_jump_cd = 0.6
            # Ok yukari geliyorsa (zipliyken) yana kac
            elif pred_y < enemy.y - 50:
                self.dodge_dir = 1 if enemy.x < WIDTH - 160 else -1
                self.state = "retreat" if self.dodge_dir > 0 else "advance"
                self.state_timer = 0.40
            else:
                self.dodge_dir = 1 if enemy.x < WIDTH - 160 else -1
                self.state = "retreat" if self.dodge_dir > 0 else "advance"
                self.state_timer = 0.45

        # === Proaktif aci-tabanli dodge (seviye 3+) ===
        if self._proactive_angle_dodge(enemy, player) and self.dodge_cd <= 0:
            if random.random() < 0.018:  # Cok sik olmasin
                self.state = "retreat" if enemy.x < WIDTH - 150 else "advance"
                self.state_timer = 0.30

        # === Strateji bazli pozisyon yonetimi ===
        if self.state_timer <= 0:
            dist = enemy.x - player.x

            if self.strategy == "sniper":
                # Kesin mesafede dur, az hareket et
                target_dist = self.desired_dist + random.uniform(-25, 25)
                diff = dist - target_dist
                if diff < -35:
                    self.state = "retreat"
                    self.state_timer = random.uniform(0.5, 1.0)
                elif diff > 35:
                    self.state = "advance"
                    self.state_timer = random.uniform(0.5, 1.0)
                else:
                    self.state = "idle"
                    self.state_timer = random.uniform(0.6, 1.4)

            elif self.strategy == "pressure":
                # Yaklasarak hizli atislar
                target_dist = max(260, self.desired_dist - 90)
                diff = dist - target_dist
                if diff < -25:
                    self.state = "retreat"
                    self.state_timer = random.uniform(0.18, 0.45)
                elif diff > 25:
                    self.state = "advance"
                    self.state_timer = random.uniform(0.18, 0.45)
                else:
                    self.state = "strafe_fast" if difficulty > 1.1 else "strafe"
                    self.state_timer = random.uniform(0.22, 0.55)

            elif self.strategy == "counter":
                # Ritim oyuncusuna sakin yanit; kolon yakininda korunma
                diff = dist - self.desired_dist
                if diff < -50:
                    self.state = "retreat"
                    self.state_timer = random.uniform(0.3, 0.7)
                elif diff > 50:
                    self.state = "advance"
                    self.state_timer = random.uniform(0.3, 0.7)
                else:
                    self.state = "strafe"
                    self.state_timer = random.uniform(0.4, 0.8)

            elif self.strategy == "hunter":
                # Oyuncunun tercih ettigi konuma dog. gec; orada bekle
                pref_x  = self.profile.preferred_x_zone()
                target_enemy_x = WIDTH - pref_x + random.uniform(-40, 40)
                target_enemy_x = max(float(col_rect.right + 40), min(target_enemy_x, float(WIDTH - 40)))
                diff = enemy.x - target_enemy_x
                if abs(diff) > 35:
                    self.state = "advance" if diff > 0 else "retreat"
                    self.state_timer = random.uniform(0.25, 0.55)
                else:
                    self.state = "strafe"
                    self.state_timer = random.uniform(0.35, 0.70)

            else:  # scout veya varsayilan
                diff = dist - self.desired_dist
                if diff < -55:
                    self.state = "retreat"
                    self.state_timer = random.uniform(0.3, 0.85)
                elif diff > 55:
                    self.state = "advance"
                    self.state_timer = random.uniform(0.3, 0.70)
                else:
                    self.state = "strafe_fast" if difficulty > 1.25 else "strafe"
                    self.state_timer = random.uniform(0.28, 0.65)

        # HP bazli agresyon carpani
        hp_factor = 1.0
        if enemy.hp < 30:
            hp_factor = 1.55   # Can azaldı, çılgın koşu
        elif enemy.hp < 55 and player.hp < 45:
            hp_factor = 1.25   # Baskı fırsatı

        spd = enemy.speed * self.move_mult * difficulty * hp_factor
        if   self.state == "retreat":     enemy.x += spd * dt
        elif self.state == "advance":     enemy.x -= spd * dt
        elif self.state == "strafe":      enemy.x += math.sin(self.shoot_timer * 3.2) * spd * dt * 1.8
        elif self.state == "strafe_fast": enemy.x += math.sin(self.shoot_timer * 6.5) * spd * dt * 2.6
        # "idle" state: hareket etme

        enemy.x = max(float(col_rect.right + 32), min(enemy.x, float(WIDTH - 32)))

        # === Feint / Aldatma (seviye 4+) ===
        if self.profile.n >= 4 and self.feint_timer <= 0:
            if random.random() < 0.0045:
                self.feint_active = True
                self.feint_angle  = self.aim_angle + random.uniform(-0.9, 0.9)
                self.feint_timer  = random.uniform(0.25, 0.65)
        if self.feint_timer <= 0:
            self.feint_active = False

        # === Atis Karari ===
        fire_now = False

        # Ritim somirusu
        if self.punish_rhythm and self.rhythm_timer <= 0:
            fire_now = True
            self.rhythm_timer = self.profile.wavg("rhythm", 1.5) * 0.88

        # Counter strateji: oyuncunun atis zamanlamasinin hemen ARDINDAN ates et
        if self.strategy == "counter" and self.profile.n >= 2:
            rhy = max(0.35, self.profile.wavg("rhythm", 2.0))
            phase = self.shoot_timer % rhy
            if phase > rhy * 0.58:
                fire_now = True

        # Burst modu: panik atıcıya fırsat vuruşları
        if self.burst_count > 0 and self.burst_timer <= 0:
            fire_now = True
            self.burst_count -= 1
            self.burst_timer  = 0.22

        # Normal interval
        shoot_interval = self.shoot_base / difficulty
        if self.strategy == "sniper":
            shoot_interval = max(shoot_interval, 0.95)   # Sniper daha sakin atar
        elif self.strategy == "pressure":
            shoot_interval *= 0.75                        # Pressure daha hizli

        if self.shoot_timer >= shoot_interval or fire_now:
            self.shoot_timer = 0.0
            speed = 890 + self.speed_bias + random.uniform(-20, 20) / max(difficulty, 0.5)

            # === Hedef belirleme ===
            if self.predict_jumps and not player.on_ground:
                # Yere inis noktas. tahmini
                tx, ty, eta = self._predict_player_landing(player)
                dist_to     = math.hypot(tx - enemy.x, ty - (enemy.y - 44))
                if eta > 0.08:
                    speed = min(MAX_POWER * 0.88, dist_to / eta)
            elif self.profile.n >= 2 and abs(self._px_vel_est) > 60:
                # Lead targeting: hareket eden oyuncuya
                tx, ty = self._lead_target(enemy.x, enemy.y, player, speed, wind)
            elif self.strategy == "hunter" and self.profile.n >= 3:
                # Hunter: oyuncunun tercih ettigi konumu hedef al
                pref_x = self.profile.preferred_x_zone()
                tx     = pref_x + random.uniform(-25, 25)
                ty     = float(GROUND_Y - 50)  # Zemin seviyesi
            else:
                tx, ty = player.x, player.y - 55

            # Sniper: kafa bolgesi hedef (seviye 3+)
            if self.strategy == "sniper" and self.profile.n >= 3:
                ty = player.y - 52

            vx, vy, score = solve_ballistic(
                enemy.x, enemy.y - 44, tx, ty, speed, col_rect, wind)

            if vx is not None and score < 260:
                base_noise = max(0, (1.0 - difficulty * 0.68)) * 40
                noise      = base_noise * (1.0 - self.accuracy_boost)
                if self.strategy == "sniper" and self.profile.n >= 3:
                    noise *= 0.35   # Sniper cok daha isabetli
                elif self.strategy == "pressure":
                    noise *= 0.80   # Pressure biraz daha agresif hata
                vx += random.uniform(-noise, noise)
                vy += random.uniform(-noise, noise)
            else:
                # Fallback: basit dogrusal hedefleme
                dx  = tx - enemy.x
                dy2 = ty - (enemy.y - 44)
                d   = math.hypot(dx, dy2)
                t_e = d / speed if d > 0 else 0.5
                vx  = dx / t_e if t_e > 0 else -speed
                vy  = (dy2 - 0.5 * GRAVITY * t_e**2) / t_e if t_e > 0 else -speed * 0.6

            # Feint aktifse sahte nisan goster
            if self.feint_active and self.feint_timer > 0:
                self.aim_angle = self.feint_angle
            else:
                self.aim_angle = math.atan2(vy, vx)

            arrows.append(Arrow(enemy.x, enemy.y - 44, vx, vy, NEON_RED, is_player=False))

        return arrows


# =========================================================
#  EKRAN SARSINTISI
# =========================================================
class ScreenShake:
    def __init__(self):
        self.trauma = 0.0
    def add(self, v):
        self.trauma = min(1.0, self.trauma + v)
    def update(self, dt):
        self.trauma = max(0, self.trauma - dt*1.9)
    def offset(self):
        if self.trauma <= 0: return (0, 0)
        m = self.trauma**2 * 18
        return (random.uniform(-m, m), random.uniform(-m, m))


# =========================================================
#  ARKA PLAN
# =========================================================
class Background:
    def __init__(self):
        self.stars = []
        self.grid     = self._make_grid()
        self.wind_pts = []
        self._star_timer = 0.0

    def _make_grid(self):
        s = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for x in range(0, WIDTH, 120):   # 80 -> 120, daha az çizgi
            pygame.draw.line(s, (30,30,50,38), (x,0), (x,GROUND_Y))
        for y in range(0, GROUND_Y, 120):
            pygame.draw.line(s, (30,30,50,38), (0,y), (WIDTH,y))
        return s

    def update(self, dt, wind=0.0):
        self._star_timer += dt
        if abs(wind) > 40 and random.random() < 0.15:   # 0.28 -> 0.15
            wx = 0 if wind > 0 else WIDTH
            wy = random.randint(20, GROUND_Y-20)
            self.wind_pts.append([float(wx), float(wy), random.uniform(0.6,1.5)])
        new_wp = []
        for p in self.wind_pts:
            p[0] += wind * dt * 0.42
            p[2] -= dt
            if p[2] > 0 and -25 <= p[0] <= WIDTH+25:
                new_wp.append(p)
        self.wind_pts = new_wp[:20]   # max 20 rüzgar parçacığı

    def draw(self, surface):
        surface.fill(BLACK)
        surface.blit(self.grid, (0,0))
        for p in self.wind_pts:
            pygame.draw.line(surface, (30,42,55),
                (int(p[0]),int(p[1])), (int(p[0])-5, int(p[1])), 1)
        pygame.draw.line(surface, DIM_GROUND, (0,GROUND_Y), (WIDTH,GROUND_Y), 4)


# =========================================================
#  UI YARDIMCI
# =========================================================
def draw_health_bar(surface, x, y, hp, max_hp, color):
    bw, bh = 360, 36
    fill = int((hp/max_hp)*bw)
    pygame.draw.rect(surface, (20,20,28), (x,y,bw,bh), border_radius=6)
    if fill > 0:
        fc = color if hp>40 else NEON_ORANGE if hp>20 else NEON_RED
        pygame.draw.rect(surface, fc, (x,y,fill,bh), border_radius=6)
    pygame.draw.rect(surface, GRAY, (x,y,bw,bh), 2, border_radius=6)


def draw_charge_bar(surface, cx, y, frac, color):
    w, h = 200, 16
    x = cx - w//2
    pygame.draw.rect(surface, (40,40,50), (x,y,w,h), border_radius=6)
    if frac > 0:
        fw  = int(w*frac)
        col = NEON_GREEN if frac<0.7 else (NEON_YELLOW if frac<0.9 else NEON_RED)
        pygame.draw.rect(surface, col, (x,y,fw,h), border_radius=6)
    pygame.draw.rect(surface, GRAY, (x,y,w,h), 2, border_radius=6)


def draw_wind(surface, cx, y, wind, font):
    arr  = ">>" if wind > 0 else "<<"
    bars = "|" * min(5, int(abs(wind)/50)+1)
    col  = NEON_YELLOW if abs(wind)<100 else (NEON_ORANGE if abs(wind)<180 else NEON_RED)
    surf = font.render(f"RUZGAR  {arr}  {bars}", True, col)
    surface.blit(surf, surf.get_rect(center=(cx,y)))


def draw_ai_bar(surface, x, y, profile, font):
    level = profile.adaptation_level()
    bw, bh = 92, 8
    pygame.draw.rect(surface, (20,20,30), (x,y,bw,bh), border_radius=3)
    fill = int((level/5)*bw)
    if fill > 0:
        col = NEON_GREEN if level <= 2 else (NEON_YELLOW if level <= 3 else NEON_RED)
        pygame.draw.rect(surface, col, (x,y,fill,bh), border_radius=3)
    pygame.draw.rect(surface, GRAY, (x,y,bw,bh), 1, border_radius=3)
    label = font.render(f"AI Uyum: {level}/5", True, NEON_RED)
    surface.blit(label, (x, y - 16))


# =========================================================
#  MAIN
# =========================================================
async def main():
    font_big   = pygame.font.SysFont("Arial", 92, bold=True)
    font_med   = pygame.font.SysFont("Arial", 56, bold=True)
    font_small = pygame.font.SysFont("Arial", 36, bold=True)
    font_tiny  = pygame.font.SysFont("Arial", 26)
    font_float = pygame.font.SysFont("Arial", 42, bold=True)

    bg    = Background()
    shake = ScreenShake()
    parts = []
    floats = []

    blue_wins = 0
    red_wins  = 0

    wind       = 0.0
    wind_timer = 0.0
    wind_next  = random.uniform(6, 13)

    profile       = PlayerProfile()
    ai_strat_text = "Kesif turu"
    strat_show    = 0.0
    ai_flash      = 0.0

    def new_round():
        nonlocal wind, wind_timer, wind_next, ai_strat_text, strat_show
        pl     = Player(280, NEON_BLUE, 560)
        en     = Player(WIDTH-280, NEON_RED, 450, is_right=True)
        ai_obj = EnemyAI(profile)
        ai_strat_text = profile.summary()
        strat_show = 4.5
        col    = Column()
        parts.clear()
        floats.clear()
        wind       = random.uniform(-160, 160)
        wind_timer = 0.0
        wind_next  = random.uniform(6, 13)
        return pl, en, ai_obj, col, []

    player, enemy, ai, column, arrows = new_round()

    hold_start  = 0.0
    max_hold    = 1.5

    # ===== DOKUNMATIK / JOYSTICK KONTROLLER =====
    HALF_WIDTH = WIDTH // 2

    # Sol yari: sanal joystick (hareket + zipla)
    joystick_active  = False
    joystick_start_x = 0.0
    joystick_start_y = 0.0
    joystick_curr_x  = 0.0
    joystick_curr_y  = 0.0
    joystick_fid     = None

    # Sag yari: nisan al + sarjla + birakinca ates
    aim_active  = False
    aim_curr_x  = float(HALF_WIDTH + 200)
    aim_curr_y  = float(HEIGHT // 2)
    aim_fid     = None

    def finger_to_screen(fx, fy):
        return fx * WIDTH, fy * HEIGHT

    prev_ground = True
    pos_timer   = 0.0

    game_over  = False
    round_over = False
    win_text   = ""
    difficulty = 1.0

    combo_count = 0
    combo_timer = 0.0

    # Sabit surface'lar - her frame yeniden yaratmak yerine tek seferlik
    ds = pygame.Surface((WIDTH, HEIGHT))
    ov = pygame.Surface((WIDTH, HEIGHT))
    ov.set_alpha(155)
    ov.fill((0,0,0))

    running = True
    while running:
        dt = min(clock.tick(60)/1000.0, 0.05)

        mx, my = pygame.mouse.get_pos()
        # Aim açısı: dokunma varsa aim_curr, yoksa mouse
        if aim_active:
            px_aim = math.atan2(aim_curr_y-(player.y-44), aim_curr_x-player.x)
        else:
            px_aim = math.atan2(my-(player.y-44), mx-player.x)

        strat_show  = max(0, strat_show - dt)
        ai_flash    = max(0, ai_flash   - dt)
        combo_timer = max(0, combo_timer - dt)
        if combo_timer <= 0:
            combo_count = 0

        wind_timer += dt
        if wind_timer > wind_next:
            wind_timer = 0.0
            wind_next  = random.uniform(6, 13)
            wind       = random.uniform(-230, 230)

        if not game_over and not round_over:
            profile.tick(dt)
            pos_timer += dt
            if pos_timer >= 0.25:
                pos_timer = 0.0
                profile.record_pos(player.x)
            if prev_ground and not player.on_ground:
                profile.record_jump()
            prev_ground = player.on_ground

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False; sys.exit()

            if not game_over and not round_over:
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_SPACE:
                        player.jump()

                # ===== FARE KONTROLLERI (PC test) =====
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    mx_c, my_c = event.pos
                    if mx_c < HALF_WIDTH:
                        joystick_active  = True
                        joystick_start_x = float(mx_c)
                        joystick_start_y = float(my_c)
                        joystick_curr_x  = float(mx_c)
                        joystick_curr_y  = float(my_c)
                    else:
                        aim_active  = True
                        aim_curr_x  = float(mx_c)
                        aim_curr_y  = float(my_c)
                        hold_start  = pygame.time.get_ticks() / 1000.0

                if event.type == pygame.MOUSEMOTION and event.buttons[0]:
                    mx_c, my_c = event.pos
                    if joystick_active and mx_c < HALF_WIDTH + 120:
                        joystick_curr_x = float(mx_c)
                        joystick_curr_y = float(my_c)
                    elif aim_active:
                        aim_curr_x = float(mx_c)
                        aim_curr_y = float(my_c)

                if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    if joystick_active:
                        joystick_active = False
                    if aim_active:
                        aim_active = False
                        held   = pygame.time.get_ticks()/1000.0 - hold_start
                        charge = min(held/max_hold, 1.0)
                        power  = 300 + charge*(MAX_POWER-300)
                        t_aim  = math.atan2(aim_curr_y-(player.y-44), aim_curr_x-player.x)
                        profile.record_shot(t_aim, power)
                        arrows.append(Arrow(player.x, player.y-44,
                                            math.cos(t_aim)*power, math.sin(t_aim)*power,
                                            NEON_BLUE, is_player=True))

            # ===== PARMAK DOKUNMA OLAYLARI =====
            if event.type == pygame.FINGERDOWN:
                fx, fy = finger_to_screen(event.x, event.y)
                fid = event.finger_id
                if not game_over and not round_over:
                    if fx < HALF_WIDTH:
                        # Sol yari: sanal joystick
                        joystick_active  = True
                        joystick_fid     = fid
                        joystick_start_x = fx
                        joystick_start_y = fy
                        joystick_curr_x  = fx
                        joystick_curr_y  = fy
                    else:
                        # Sag yari: nisan al + sarj baslat
                        aim_active  = True
                        aim_fid     = fid
                        aim_curr_x  = fx
                        aim_curr_y  = fy
                        hold_start  = pygame.time.get_ticks() / 1000.0

            if event.type == pygame.FINGERMOTION:
                fid = event.finger_id
                fx, fy = finger_to_screen(event.x, event.y)
                if fid == joystick_fid and joystick_active:
                    joystick_curr_x = fx
                    joystick_curr_y = fy
                    # Hizli yukari kaydirma = zipla
                    if event.dy < -0.04 and player.on_ground:
                        player.jump()
                elif fid == aim_fid and aim_active:
                    aim_curr_x = fx
                    aim_curr_y = fy

            if event.type == pygame.FINGERUP:
                fid = event.finger_id
                if fid == joystick_fid:
                    joystick_active = False
                    joystick_fid    = None
                elif fid == aim_fid and aim_active and not game_over and not round_over:
                    aim_active = False
                    aim_fid    = None
                    held   = pygame.time.get_ticks()/1000.0 - hold_start
                    charge = min(held/max_hold, 1.0)
                    power  = 300 + charge*(MAX_POWER-300)
                    t_aim  = math.atan2(aim_curr_y-(player.y-44), aim_curr_x-player.x)
                    profile.record_shot(t_aim, power)
                    arrows.append(Arrow(player.x, player.y-44,
                                        math.cos(t_aim)*power, math.sin(t_aim)*power,
                                        NEON_BLUE, is_player=True))

            if (game_over or round_over) and event.type == pygame.FINGERUP:
                fid = event.finger_id
                if fid == aim_fid:
                    aim_active = False; aim_fid = None
                if fid == joystick_fid:
                    joystick_active = False; joystick_fid = None
                if game_over:
                    blue_wins = red_wins = 0
                    game_over = False
                round_over = False; win_text = ""
                player, enemy, ai, column, arrows = new_round()
                difficulty = 1.0 + (blue_wins+red_wins)*0.15
                prev_ground = True; pos_timer = 0.0
                combo_count = 0;    combo_timer = 0.0

            if (game_over or round_over) and event.type == pygame.KEYDOWN and event.key == pygame.K_r:
                if game_over:
                    blue_wins = red_wins = 0
                    game_over = False
                round_over = False; win_text = ""
                player, enemy, ai, column, arrows = new_round()
                difficulty = 1.0 + (blue_wins+red_wins)*0.15
                prev_ground = True; pos_timer = 0.0
                combo_count = 0;    combo_timer = 0.0

        # ===== GUNCELLEME =====
        if not game_over and not round_over:
            keys = pygame.key.get_pressed()
            # Klavye hareketi
            if keys[pygame.K_a] or keys[pygame.K_LEFT]:  player.x -= player.speed*dt
            if keys[pygame.K_d] or keys[pygame.K_RIGHT]: player.x += player.speed*dt
            # Joystick hareketi
            if joystick_active:
                jdx = joystick_curr_x - joystick_start_x
                jdy = joystick_start_y - joystick_curr_y  # yukari pozitif
                if jdx < -22: player.x -= player.speed * dt
                if jdx >  22: player.x += player.speed * dt
                if jdy >  55 and player.on_ground: player.jump()

            col_l = column.rect.left
            col_r = column.rect.right
            player.update(dt, col_l, col_r)
            enemy.update(dt, col_r, col_r)
            column.update(dt)

            arrows = ai.update(dt, enemy, player, column, arrows, parts, wind, difficulty)

            for arr in list(arrows):
                hit = arr.update(dt, column, player.rect, enemy.rect, parts, wind)

                if hit in ("hit_enemy", "headshot"):
                    is_hs = (hit == "headshot")
                    dmg   = int(arr.damage() * (1.55 if is_hs else 1.0))
                    enemy.take_damage(dmg)
                    shake.add(0.45)
                    if is_hs:
                        spawn_big_hit(parts, arr.x, arr.y, NEON_YELLOW)
                        floats.append(FloatingText(arr.x, arr.y-35, "HEADSHOT!", NEON_YELLOW))
                    else:
                        spawn_hit(parts, arr.x, arr.y, NEON_RED)
                    combo_count += 1
                    combo_timer  = 2.5
                    if combo_count >= 2:
                        floats.append(FloatingText(arr.x, arr.y-65,
                            f"KOMBO x{combo_count}!", NEON_GREEN))

                elif hit in ("hit_player", "headshot_player"):
                    is_hs     = (hit == "headshot_player")
                    dmg       = int(arr.damage() * (1.55 if is_hs else 1.0))
                    player.take_damage(dmg)
                    shake.add(0.5)
                    
                    if is_hs:
                        spawn_big_hit(parts, arr.x, arr.y, NEON_RED)
                        floats.append(FloatingText(arr.x, arr.y-35, "HEADSHOT!", NEON_RED))
                    else:
                        spawn_hit(parts, arr.x, arr.y, NEON_BLUE)
                    combo_count = 0

            arrows  = [a for a in arrows if a.active or a.is_stuck]
            parts[:] = [p for p in parts if p.update(dt)]
            if len(parts) > 60:   # Mobil için parçacık sınırı
                parts[:] = parts[-60:]
            floats[:] = [f for f in floats if f.update(dt)]
            shake.update(dt)
            bg.update(dt, wind)

            # Tur bitti mi?
            if player.hp <= 0 or enemy.hp <= 0:
                round_over   = True
                player_won   = (enemy.hp <= 0)
                prev_n       = profile.n
                profile.finalize_round(player_won)

                if player_won:
                    blue_wins += 1
                    win_text   = "MAVI TURU ALDI"
                else:
                    red_wins += 1
                    win_text  = "KIRMIZI TURU ALDI"

                if profile.n > prev_n:
                    ai_flash = 3.8

                if player_won:
                    spawn_big_hit(parts, enemy.x, enemy.y-44, NEON_RED)
                else:
                    spawn_big_hit(parts, player.x, player.y-44, NEON_BLUE)

                shake.add(0.9)
                if blue_wins >= 2:  game_over=True; win_text="MAVI KAZANDI!"
                elif red_wins >= 2: game_over=True; win_text="KIRMIZI KAZANDI!"

        # ===== CIZIM =====
        ox, oy = shake.offset()
        bg.draw(ds)
        column.draw(ds)
        for a in arrows: a.draw(ds)
        for p in parts:  p.draw(ds)

        is_aim = aim_active and not game_over and not round_over
        player.draw(ds, px_aim, is_aim)
        enemy.draw(ds, ai.aim_angle, True)

        # Floating yazilar
        for ft in floats:
            ft.draw(ds, font_float)

        # Nisan Gostergesi: vektor ok + sarj cubugu
        if is_aim:
            held   = pygame.time.get_ticks()/1000.0 - hold_start
            charge = min(held/max_hold, 1.0)
            line_len = 70 + charge * 300
            tx = player.x + math.cos(px_aim) * line_len
            ty = (player.y-44) + math.sin(px_aim) * line_len
            pygame.draw.line(ds, (0, 150, 255), (int(player.x), int(player.y-44)),
                             (int(tx), int(ty)), max(2, int(charge*5)))
            pygame.draw.circle(ds, NEON_BLUE, (int(tx), int(ty)), 8)
            draw_charge_bar(ds, int(player.x), int(player.y-150), charge, NEON_GREEN)

        # Sanal Joystick Gorseli
        if joystick_active:
            pygame.draw.circle(ds, (255,255,255), (int(joystick_start_x), int(joystick_start_y)), 85, 2)
            pygame.draw.circle(ds, (180,220,255), (int(joystick_curr_x), int(joystick_curr_y)), 38)

        # Ekrani ikiye bolen kilavuz (ince)
        if not game_over and not round_over:
            guide_s = pygame.Surface((4, 110), pygame.SRCALPHA)
            guide_s.fill((255,255,255,18))
            ds.blit(guide_s, (HALF_WIDTH - 2, HEIGHT - 130))
            draw_text_centered(ds, "< HAREKET", font_tiny, (70,70,95), HALF_WIDTH - 160, HEIGHT - 48)
            draw_text_centered(ds, "NISAN AL >", font_tiny, (70,70,95), HALF_WIDTH + 160, HEIGHT - 48)

        # HP Barlari
        draw_health_bar(ds, 50, 30, max(0,player.hp), 100, NEON_BLUE)
        draw_health_bar(ds, WIDTH-420, 30, max(0,enemy.hp), 100, NEON_RED)
        ds.blit(font_tiny.render(f"{player.hp} HP", True, WHITE), (420, 36))
        ds.blit(font_tiny.render(f"{enemy.hp} HP", True, WHITE), (WIDTH-450, 36))

        # Sarj bari (aim aktif degilken de kucuk gosterge)
        if is_aim:
            pass  # Zaten yukarida cizildi

        # AI Uyum Bari
        draw_ai_bar(ds, WIDTH-180, HEIGHT-60, profile, font_tiny)

        # Ruzgar
        draw_wind(ds, WIDTH//2, 20, wind, font_small)

        # Skor
        score = font_med.render(f"MAVI {blue_wins}  :  {red_wins} KIRMIZI", True, WHITE)
        ds.blit(score, score.get_rect(center=(WIDTH//2, 52)))

        # AI Strateji Notu
        if strat_show > 0 and profile.n > 0:
            label = font_tiny.render(f"AI Stratejisi: {ai_strat_text}", True, NEON_RED)
            ds.blit(label, (WIDTH-label.get_width()-40, 110))

        # AI Ogrendi Flash
        if ai_flash > 0:
            t   = min(ai_flash / 1.0, 1.0)
            msg = font_small.render(
                f"** AI YENI STRATEJI OGRENDI! (Seviye {profile.n}/5) **",
                True, NEON_YELLOW)
            msg.set_alpha(int(220 * t))
            ds.blit(msg, msg.get_rect(center=(WIDTH//2, 130)))

        # Profil istatistikleri (Sag alt)
        if profile.rounds_played > 0:
            stats = [
                f"Turlar: {profile.rounds_played}  Ogrendi: {profile.n}",
                f"Ort.pos: {profile.wavg('avg_x',200):.0f}",
                f"Ritim: {profile.wavg('rhythm',2):.2f}s",
                f"Zipla/tur: {profile.wavg('jumps',0):.1f}",
            ]
            for i, line in enumerate(stats):
                s = font_tiny.render(line, True, (65,50,50))
                ds.blit(s, (WIDTH-320, HEIGHT-200+i*32))

        # Tur / Oyun Bitti Ekrani
        if round_over or game_over:
            ds.blit(ov, (0,0))
            draw_text_centered(ds, win_text, font_big, WHITE, WIDTH//2, HEIGHT//2-90, glow=True)
            if not game_over and profile.n > 0:
                hint = font_small.render(
                    f"Kirmizi AI Sonraki Turda: {profile.summary()}", True, NEON_RED)
                ds.blit(hint, hint.get_rect(center=(WIDTH//2, HEIGHT//2+14)))
            if ai_flash > 0 and not game_over:
                msg2 = font_small.render(
                    f"AI Artik Kayiplardan da Ogreniyor! (Uyum Seviyesi {profile.n}/5)",
                    True, NEON_YELLOW)
                ds.blit(msg2, msg2.get_rect(center=(WIDTH//2, HEIGHT//2+62)))
            r_txt = "Devam icin R veya Ekrana Dokun" if not game_over else "Yeniden baslatmak icin R veya Ekrana Dokun"
            draw_text_centered(ds, r_txt, font_small, NEON_YELLOW, WIDTH//2, HEIGHT//2+120)

        screen.fill(BLACK)
        screen.blit(ds, (int(ox), int(oy)))
        pygame.display.flip()
        await asyncio.sleep(0)

    pygame.quit()


asyncio.run(main())