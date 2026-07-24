import tkinter as tk
from tkinter import messagebox, simpledialog, filedialog
from datetime import datetime
import json
import os
import csv
import urllib.parse
import webbrowser
import uuid

APP_VERSION = "2.0"


# =========================================================
# SHARED CALCULATION HELPERS
# (centralized so KDA / GP math can't drift between screens)
# =========================================================
def calc_kda(kills: int, deaths: int) -> float:
    """Numeric KDA. 0 deaths with kills > 0 returns kills (treated as
    an uncapped ratio) so sorting/averages still work correctly."""
    if deaths <= 0:
        return float(kills)
    return kills / deaths


def format_kda(kills: int, deaths: int) -> str:
    """Display string for KDA. Shows PERFECT instead of a misleading
    'kills-as-KDA' number when the player has never died."""
    if deaths <= 0:
        return "PERFECT" if kills > 0 else "0.00"
    return f"{calc_kda(kills, deaths):.2f}"


def format_gp(amount) -> str:
    amount = abs(amount)
    if amount >= 1_000_000_000:
        return f"{amount / 1_000_000_000:.2f}B"
    elif amount >= 1_000_000:
        return f"{amount / 1_000_000:.2f}M"
    elif amount >= 1_000:
        return f"{amount / 1_000:.1f}K"
    return str(int(amount))


def format_signed_gp(amount) -> str:
    return f"{'+' if amount >= 0 else '-'}{format_gp(amount)}"


class CommunityPvPHUD:
    def __init__(self, root):
        self.root = root

        # --- MODERN DARK PALETTE ---
        self.BG_COLOR = "#0d0d12"
        self.CARD_COLOR = "#1a1a22"
        self.CARD_HOVER = "#232330"
        self.BORDER_COLOR = "#2a2a36"
        self.BORDER_LIGHT = "#3d3d4d"
        self.ACCENT_COLOR = "#9575ff"
        self.ACCENT_HOVER = "#b39dff"
        self.ACCENT_DARK = "#6d28d9"
        self.TEXT_COLOR = "#eaeaf2"
        self.TEXT_MUTED = "#83839a"
        self.GREEN_COLOR = "#2ee878"
        self.GREEN_DARK = "#16a34a"
        self.RED_COLOR = "#ff5c73"
        self.RED_DARK = "#dc2626"
        self.YELLOW_COLOR = "#ffd84d"
        self.YELLOW_DARK = "#ca8a04"
        self.CYAN_COLOR = "#22d3ee"
        self.CYAN_DARK = "#0891b2"
        self.GOLD_COLOR = "#fbbf24"
        self.GOLD_DARK = "#d97706"

        self.WARNING_COLOR = self.GOLD_COLOR
        self.INFO_COLOR = self.CYAN_COLOR

        self.DATA_FILE = "pvp_history.json"
        self.SETTINGS_FILE = "user_settings.json"
        self.FIGHT_LOG_FILE = "fight_log.json"
        self.date_click_map = {}

        self.current_date = datetime.now().strftime("%m/%d/%Y")
        self.load_data()
        self.load_settings()
        self.load_fight_log()

        self.root.title("OSRS HUD Pro")
        self.root.geometry("360x980+5+5")
        self.root.minsize(320, 420)
        self.root.configure(bg=self.BG_COLOR)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", self.settings.get("always_on_top", True))
        self._last_size = "360x980"

        self.root.bind("<Button-1>", self.start_drag)
        self.root.bind("<B1-Motion>", self.do_drag)

        self.is_minimized = False
        self.create_layout()

        # Keep the day boundary correct even if the HUD is left open
        # overnight - this was the source of the "calculations are
        # wrong" bug (kills/deaths kept piling onto a stale date).
        self._schedule_date_check()

    # =====================================================
    # DATA PERSISTENCE
    # =====================================================
    def load_data(self):
        if os.path.exists(self.DATA_FILE):
            try:
                with open(self.DATA_FILE, "r") as f:
                    self.all_history = json.load(f)
                    if not isinstance(self.all_history, dict):
                        self.all_history = {}
            except (json.JSONDecodeError, OSError):
                self.all_history = {}
        else:
            self.all_history = {}
        self.reset_today_variables_locally()

    def reset_today_variables_locally(self):
        if self.current_date not in self.all_history:
            self.all_history[self.current_date] = {
                "kills": 0,
                "deaths": 0,
                "streak": 0,
                "highest_streak": 0,
                "gp_gained": 0,
                "gp_lost": 0
            }
        today = self.all_history[self.current_date]
        self.kills = today.get("kills", 0)
        self.deaths = today.get("deaths", 0)
        self.streak = today.get("streak", 0)
        self.highest_streak = today.get("highest_streak", 0)
        self.gp_gained = today.get("gp_gained", 0)
        self.gp_lost = today.get("gp_lost", 0)

    def save_data(self):
        self.all_history[self.current_date] = {
            "kills": self.kills,
            "deaths": self.deaths,
            "streak": self.streak,
            "highest_streak": self.highest_streak,
            "gp_gained": self.gp_gained,
            "gp_lost": self.gp_lost
        }
        try:
            with open(self.DATA_FILE, "w") as f:
                json.dump(self.all_history, f, indent=4)
        except OSError:
            pass

    def load_settings(self):
        if os.path.exists(self.SETTINGS_FILE):
            try:
                with open(self.SETTINGS_FILE, "r") as f:
                    self.settings = json.load(f)
            except (json.JSONDecodeError, OSError):
                self.settings = {}
        else:
            self.settings = {}

        if "username" not in self.settings:
            self.settings["username"] = f"PKer_{uuid.uuid4().hex[:6]}"
        if "user_id" not in self.settings:
            self.settings["user_id"] = uuid.uuid4().hex
        if "sound_enabled" not in self.settings:
            self.settings["sound_enabled"] = True
        if "always_on_top" not in self.settings:
            self.settings["always_on_top"] = True
        if "daily_goal" not in self.settings:
            self.settings["daily_goal"] = 10
        self.save_settings()

    def save_settings(self):
        try:
            with open(self.SETTINGS_FILE, "w") as f:
                json.dump(self.settings, f, indent=4)
        except OSError:
            pass

    def load_fight_log(self):
        if os.path.exists(self.FIGHT_LOG_FILE):
            try:
                with open(self.FIGHT_LOG_FILE, "r") as f:
                    self.fight_log = json.load(f)
                    if not isinstance(self.fight_log, list):
                        self.fight_log = []
            except (json.JSONDecodeError, OSError):
                self.fight_log = []
        else:
            self.fight_log = []

    def save_fight_log(self):
        try:
            with open(self.FIGHT_LOG_FILE, "w") as f:
                json.dump(self.fight_log, f, indent=4)
        except OSError:
            pass

    # =====================================================
    # DAY ROLLOVER (bugfix)
    # =====================================================
    def _schedule_date_check(self):
        """Poll once a minute so stats always land on the right day,
        even if the HUD stays open across midnight."""
        if self._check_date_rollover():
            self.update_hud()
        self.root.after(60_000, self._schedule_date_check)

    def _check_date_rollover(self) -> bool:
        today = datetime.now().strftime("%m/%d/%Y")
        if today == self.current_date:
            return False
        # persist whatever the previous day accrued, then start fresh
        self.save_data()
        self.current_date = today
        self.reset_today_variables_locally()
        self.save_data()
        return True

    # =====================================================
    # ALL-TIME TOTALS
    # =====================================================
    def get_all_time_totals(self):
        days = [d for d in self.all_history.values() if isinstance(d, dict)]
        total_kills = sum(d.get("kills", 0) for d in days)
        total_deaths = sum(d.get("deaths", 0) for d in days)
        total_gp_gained = sum(d.get("gp_gained", 0) for d in days)
        total_gp_lost = sum(d.get("gp_lost", 0) for d in days)
        total_net_gp = total_gp_gained - total_gp_lost
        total_days = len([d for d in days if d.get("kills", 0) > 0 or d.get("deaths", 0) > 0])
        best_streak = max((d.get("highest_streak", 0) for d in days), default=0)
        return {
            "kills": total_kills,
            "deaths": total_deaths,
            "kda": calc_kda(total_kills, total_deaths),
            "kda_display": format_kda(total_kills, total_deaths),
            "days": total_days,
            "best_streak": best_streak,
            "gp_gained": total_gp_gained,
            "gp_lost": total_gp_lost,
            "net_gp": total_net_gp
        }

    # =====================================================
    # GP SYSTEM
    # =====================================================
    def log_kill(self):
        self._check_date_rollover()
        self.kills += 1
        self.streak += 1
        if self.streak > self.highest_streak:
            self.highest_streak = self.streak
        self._update_current_fight(kill=True)
        self.save_data()
        self.save_fight_log()
        self.play_sound()
        self.update_hud()

    def log_death(self):
        self._check_date_rollover()
        self.deaths += 1
        self.streak = 0
        self._update_current_fight(kill=False)
        self.save_data()
        self.save_fight_log()
        self.play_sound()
        self.update_hud()

    def play_sound(self):
        if self.settings.get("sound_enabled", True):
            try:
                self.root.bell()
            except tk.TclError:
                pass

    def add_gp_gain(self):
        amount = simpledialog.askinteger(
            "GP Gained",
            "How much GP did you gain?",
            parent=self.root,
            minvalue=1,
            maxvalue=2_000_000_000
        )
        if amount is not None:
            self._check_date_rollover()
            self.gp_gained += amount
            self.save_data()
            self.update_hud()

    def add_gp_loss(self):
        amount = simpledialog.askinteger(
            "GP Lost",
            "How much GP did you lose?",
            parent=self.root,
            minvalue=1,
            maxvalue=2_000_000_000
        )
        if amount is not None:
            self._check_date_rollover()
            self.gp_lost += amount
            self.save_data()
            self.update_hud()

    def format_gp(self, amount):
        return format_gp(amount)

    # =====================================================
    # DATA EXPORT
    # =====================================================
    def export_data(self):
        path = filedialog.asksaveasfilename(
            title="Export PvP History",
            defaultextension=".csv",
            filetypes=[("CSV file", "*.csv")],
            initialfile="pvp_history_export.csv",
            parent=self.root
        )
        if not path:
            return
        try:
            with open(path, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["date", "kills", "deaths", "kda", "highest_streak", "gp_gained", "gp_lost", "net_gp"])
                for date_str, stats in sorted(
                    self.all_history.items(), key=lambda x: self._safe_parse_date(x[0])
                ):
                    if not isinstance(stats, dict):
                        continue
                    k = stats.get("kills", 0)
                    d = stats.get("deaths", 0)
                    writer.writerow([
                        date_str, k, d, f"{calc_kda(k, d):.2f}",
                        stats.get("highest_streak", 0),
                        stats.get("gp_gained", 0), stats.get("gp_lost", 0),
                        stats.get("gp_gained", 0) - stats.get("gp_lost", 0)
                    ])
            messagebox.showinfo("Exported", f"History exported to:\n{path}")
        except OSError as e:
            messagebox.showerror("Export Failed", str(e))

    # =====================================================
    # SETTINGS
    # =====================================================
    def show_settings(self):
        win = tk.Toplevel(self.root)
        win.title("Settings")
        win.geometry("300x340")
        win.configure(bg=self.BG_COLOR)
        win.attributes("-topmost", True)
        win.overrideredirect(True)

        x = self.root.winfo_x() + 370
        y = self.root.winfo_y()
        win.geometry(f"+{x}+{y}")

        border = tk.Frame(win, bg=self.BORDER_COLOR)
        border.pack(fill="both", expand=True, padx=1, pady=1)

        top = tk.Frame(border, bg=self.CARD_COLOR, height=42)
        top.pack(fill="x")
        top.pack_propagate(False)
        tk.Label(top, text="⚙  SETTINGS", font=("Segoe UI", 10, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_COLOR).pack(side="left", padx=14, pady=10)
        self._make_window_button(top, "✕", win.destroy, self.RED_COLOR).pack(side="right", padx=8, pady=8)

        content = tk.Frame(border, bg=self.BG_COLOR)
        content.pack(fill="both", expand=True, padx=14, pady=14)

        sound_var = tk.BooleanVar(value=self.settings.get("sound_enabled", True))
        aot_var = tk.BooleanVar(value=self.settings.get("always_on_top", True))

        def make_toggle_row(label_text, var):
            row = tk.Frame(content, bg=self.BG_COLOR)
            row.pack(fill="x", pady=6)
            tk.Label(row, text=label_text, font=("Segoe UI", 9),
                     bg=self.BG_COLOR, fg=self.TEXT_COLOR).pack(side="left")
            chk = tk.Checkbutton(
                row, variable=var, bg=self.BG_COLOR, activebackground=self.BG_COLOR,
                selectcolor=self.CARD_COLOR, fg=self.ACCENT_COLOR,
                highlightthickness=0, bd=0
            )
            chk.pack(side="right")
            return chk

        make_toggle_row("Sound on kill / death", sound_var)
        make_toggle_row("Always on top", aot_var)

        tk.Frame(content, bg=self.BORDER_COLOR, height=1).pack(fill="x", pady=10)

        tk.Label(content, text="DAILY KILL GOAL", font=("Segoe UI", 8, "bold"),
                 bg=self.BG_COLOR, fg=self.TEXT_MUTED).pack(anchor="w")
        goal_var = tk.StringVar(value=str(self.settings.get("daily_goal", 10)))
        goal_entry = tk.Entry(content, textvariable=goal_var, font=("Segoe UI", 10),
                              bg=self.CARD_COLOR, fg=self.TEXT_COLOR, insertbackground=self.TEXT_COLOR,
                              relief="flat", highlightthickness=1, highlightbackground=self.BORDER_COLOR)
        goal_entry.pack(fill="x", pady=(4, 10), ipady=4)

        def save_and_close():
            self.settings["sound_enabled"] = sound_var.get()
            self.settings["always_on_top"] = aot_var.get()
            try:
                goal = max(1, int(goal_var.get()))
            except ValueError:
                goal = self.settings.get("daily_goal", 10)
            self.settings["daily_goal"] = goal
            self.save_settings()
            self.root.attributes("-topmost", self.settings["always_on_top"])
            win.destroy()
            self.update_hud()

        self._make_utility_button(content, "Save Settings", self.GREEN_COLOR, self.GREEN_DARK,
                                  save_and_close).pack(fill="x", pady=(4, 6))
        self._make_utility_button(content, "About", self.ACCENT_COLOR, self.ACCENT_DARK,
                                  self.show_about).pack(fill="x")

    def show_about(self):
        messagebox.showinfo(
            "About OSRS HUD Pro",
            f"OSRS HUD Pro  v{APP_VERSION}\n\n"
            "Hotkeys:\n"
            "  F5 — Log kill\n"
            "  F6 — Log death\n\n"
            "Click your name to rename yourself.\n"
            "Click a date in the archive to reset that day.\n"
            "Drag anywhere on the HUD to move it."
        )

    # =====================================================
    # FIGHT SESSION TRACKING
    # =====================================================
    def _update_current_fight(self, kill=False):
        today_fights = [f for f in self.fight_log if f.get("date") == self.current_date]

        if kill:
            if today_fights and not today_fights[-1].get("ended_at"):
                today_fights[-1]["kills"] += 1
            else:
                fight = {
                    "date": self.current_date,
                    "fight_id": uuid.uuid4().hex[:8],
                    "kills": 1,
                    "deaths": 0,
                    "started_at": datetime.now().isoformat(),
                    "ended_at": None,
                    "result": "ongoing"
                }
                self.fight_log.append(fight)
        else:
            if today_fights and not today_fights[-1].get("ended_at"):
                today_fights[-1]["deaths"] += 1
                today_fights[-1]["ended_at"] = datetime.now().isoformat()
                fight = today_fights[-1]
                if fight["deaths"] > fight["kills"]:
                    fight["result"] = "loss"
                elif fight["kills"] > fight["deaths"]:
                    fight["result"] = "win"
                else:
                    fight["result"] = "draw"
            else:
                self.fight_log.append({
                    "date": self.current_date,
                    "fight_id": uuid.uuid4().hex[:8],
                    "kills": 0,
                    "deaths": 1,
                    "started_at": datetime.now().isoformat(),
                    "ended_at": datetime.now().isoformat(),
                    "result": "loss"
                })

    def _make_card(self, parent):
        card = tk.Frame(parent, bg=self.CARD_COLOR,
                        highlightthickness=1, highlightbackground=self.BORDER_COLOR)
        # thin accent strip along the top edge for a more modern feel
        tk.Frame(card, bg=self.ACCENT_DARK, height=2).pack(fill="x", side="top")
        return card

    def _make_stat_box(self, parent, label, value, color):
        box = tk.Frame(parent, bg=self.BG_COLOR)
        tk.Label(box, text=value, font=("Segoe UI", 16, "bold"),
                 bg=self.BG_COLOR, fg=color).pack(pady=(8, 0))
        tk.Label(box, text=label, font=("Segoe UI", 7, "bold"),
                 bg=self.BG_COLOR, fg=self.TEXT_MUTED).pack(pady=(0, 8))
        return box

    # =====================================================
    # UI LAYOUT
    # =====================================================
    def create_layout(self):
        self.border_frame = tk.Frame(self.root, bg=self.BORDER_COLOR, bd=0,
                                     highlightthickness=1, highlightbackground=self.BORDER_COLOR)
        self.border_frame.pack(fill="both", expand=True, padx=1, pady=1)

        top_bar = tk.Frame(self.border_frame, bg=self.CARD_COLOR, height=42)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        title_frame = tk.Frame(top_bar, bg=self.CARD_COLOR)
        title_frame.pack(side="left", padx=14, pady=10)

        tk.Label(title_frame, text="⚔", font=("Segoe UI", 12),
                 bg=self.CARD_COLOR, fg=self.ACCENT_COLOR).pack(side="left", padx=(0, 8))

        self.lbl_username = tk.Label(
            title_frame,
            text=self.settings["username"],
            font=("Segoe UI", 10, "bold"),
            bg=self.CARD_COLOR,
            fg=self.TEXT_COLOR,
            cursor="hand2"
        )
        self.lbl_username.pack(side="left")
        self.lbl_username.bind("<Button-1>", lambda e: self.change_username())
        self.lbl_username.bind("<Enter>", lambda e: self.lbl_username.config(fg=self.ACCENT_HOVER))
        self.lbl_username.bind("<Leave>", lambda e: self.lbl_username.config(fg=self.TEXT_COLOR))

        self.lbl_edit_hint = tk.Label(
            title_frame, text="✎", font=("Segoe UI", 8),
            bg=self.CARD_COLOR, fg=self.TEXT_MUTED, cursor="hand2"
        )
        self.lbl_edit_hint.pack(side="left", padx=(5, 0))
        self.lbl_edit_hint.bind("<Button-1>", lambda e: self.change_username())

        controls_frame = tk.Frame(top_bar, bg=self.CARD_COLOR)
        controls_frame.pack(side="right", padx=8, pady=8)

        self.btn_min = self._make_window_button(controls_frame, "─", self.toggle_minimize, hover_color=self.ACCENT_COLOR)
        self.btn_min.pack(side="left", padx=2)

        self._make_window_button(controls_frame, "⚙", self.show_settings, hover_color=self.ACCENT_COLOR).pack(side="left", padx=2)

        self._make_window_button(controls_frame, "✕", self.safely_close_app, hover_color=self.RED_COLOR).pack(side="left", padx=2)

        self.main_container = tk.Frame(self.border_frame, bg=self.BG_COLOR)
        self.main_container.pack(fill="both", expand=True, padx=14, pady=14)

        # TODAY'S STATS
        stats_card = self._make_card(self.main_container)
        stats_card.pack(fill="x", pady=(0, 10))

        self.lbl_kills = tk.Label(stats_card, text=str(self.kills),
                                  font=("Segoe UI", 38, "bold"),
                                  bg=self.CARD_COLOR, fg=self.GREEN_COLOR)
        self.lbl_kills.pack(pady=(18, 0))

        tk.Label(stats_card, text="KILLS TODAY",
                 font=("Segoe UI", 8, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack()

        goal_wrap = tk.Frame(stats_card, bg=self.CARD_COLOR)
        goal_wrap.pack(fill="x", padx=40, pady=(10, 0))

        self.goal_track = tk.Frame(goal_wrap, bg=self.BORDER_COLOR, height=6)
        self.goal_track.pack(fill="x")
        self.goal_fill = tk.Frame(self.goal_track, bg=self.ACCENT_COLOR, height=6)
        self.goal_fill.place(x=0, y=0, relheight=1, relwidth=0)

        self.lbl_goal = tk.Label(goal_wrap, text="", font=("Segoe UI", 7, "bold"),
                                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED)
        self.lbl_goal.pack(pady=(4, 0))

        tk.Frame(stats_card, bg=self.BORDER_COLOR, height=1).pack(fill="x", padx=24, pady=12)

        stats_row = tk.Frame(stats_card, bg=self.CARD_COLOR)
        stats_row.pack(fill="x", padx=24, pady=(0, 18))

        kda_col = tk.Frame(stats_row, bg=self.CARD_COLOR)
        kda_col.pack(side="left", expand=True)
        self.lbl_kda = tk.Label(kda_col, text="0.00", font=("Segoe UI", 15, "bold"),
                                bg=self.CARD_COLOR, fg=self.ACCENT_COLOR)
        self.lbl_kda.pack()
        tk.Label(kda_col, text="KDA", font=("Segoe UI", 7, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack()

        tk.Frame(stats_row, bg=self.BORDER_COLOR, width=1).pack(side="left", fill="y", padx=12)

        streak_col = tk.Frame(stats_row, bg=self.CARD_COLOR)
        streak_col.pack(side="left", expand=True)
        self.lbl_streak = tk.Label(streak_col, text="0", font=("Segoe UI", 15, "bold"),
                                   bg=self.CARD_COLOR, fg=self.YELLOW_COLOR)
        self.lbl_streak.pack()
        self.lbl_streak_sub = tk.Label(streak_col, text="MAX 0",
                                       font=("Segoe UI", 7, "bold"),
                                       bg=self.CARD_COLOR, fg=self.TEXT_MUTED)
        self.lbl_streak_sub.pack()

        # GP COUNTER
        gp_card = self._make_card(self.main_container)
        gp_card.pack(fill="x", pady=(0, 10))

        gp_header = tk.Frame(gp_card, bg=self.CARD_COLOR)
        gp_header.pack(fill="x", padx=16, pady=(10, 4))

        tk.Label(gp_header, text="💰  TODAY'S GP",
                 font=("Segoe UI", 8, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(side="left")

        net_gp = self.gp_gained - self.gp_lost
        net_color = self.GREEN_COLOR if net_gp >= 0 else self.RED_COLOR

        gp_display = tk.Frame(gp_card, bg=self.CARD_COLOR)
        gp_display.pack(fill="x", padx=16, pady=(0, 8))

        self.lbl_net_gp = tk.Label(gp_display, text=format_signed_gp(net_gp),
                                   font=("Segoe UI", 28, "bold"),
                                   bg=self.CARD_COLOR, fg=net_color)
        self.lbl_net_gp.pack()

        tk.Label(gp_display, text="NET GAINED",
                 font=("Segoe UI", 7, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack()

        gp_breakdown = tk.Frame(gp_card, bg=self.CARD_COLOR)
        gp_breakdown.pack(fill="x", padx=16, pady=(4, 12))

        gained_col = tk.Frame(gp_breakdown, bg=self.CARD_COLOR)
        gained_col.pack(side="left", expand=True)

        self.lbl_gp_gained = tk.Label(gained_col, text=f"+{format_gp(self.gp_gained)}",
                                      font=("Segoe UI", 12, "bold"),
                                      bg=self.CARD_COLOR, fg=self.GREEN_COLOR)
        self.lbl_gp_gained.pack()
        tk.Label(gained_col, text="GAINED", font=("Segoe UI", 7, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack()

        tk.Frame(gp_breakdown, bg=self.BORDER_COLOR, width=1).pack(side="left", fill="y", padx=12)

        lost_col = tk.Frame(gp_breakdown, bg=self.CARD_COLOR)
        lost_col.pack(side="left", expand=True)

        self.lbl_gp_lost = tk.Label(lost_col, text=f"-{format_gp(self.gp_lost)}",
                                    font=("Segoe UI", 12, "bold"),
                                    bg=self.CARD_COLOR, fg=self.RED_COLOR)
        self.lbl_gp_lost.pack()
        tk.Label(lost_col, text="LOST", font=("Segoe UI", 7, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack()

        tk.Frame(gp_breakdown, bg=self.BORDER_COLOR, width=1).pack(side="left", fill="y", padx=12)

        avg_col = tk.Frame(gp_breakdown, bg=self.CARD_COLOR)
        avg_col.pack(side="left", expand=True)

        avg_per_kill = self.gp_gained / self.kills if self.kills > 0 else 0
        self.lbl_gp_avg = tk.Label(avg_col, text=format_gp(avg_per_kill),
                                   font=("Segoe UI", 12, "bold"),
                                   bg=self.CARD_COLOR, fg=self.GOLD_COLOR)
        self.lbl_gp_avg.pack()
        tk.Label(avg_col, text="AVG/KILL", font=("Segoe UI", 7, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack()

        gp_btn_row = tk.Frame(gp_card, bg=self.CARD_COLOR)
        gp_btn_row.pack(fill="x", padx=16, pady=(0, 12))

        self._make_utility_button(gp_btn_row, "💰  +GP GAINED", self.GREEN_COLOR, self.GREEN_DARK,
                                  self.add_gp_gain).pack(side="left", expand=True, fill="x", padx=(0, 4))
        self._make_utility_button(gp_btn_row, "💸  -GP LOST", self.RED_COLOR, self.RED_DARK,
                                  self.add_gp_loss).pack(side="left", expand=True, fill="x", padx=(4, 0))

        # ALL-TIME TOTALS
        totals_card = self._make_card(self.main_container)
        totals_card.pack(fill="x", pady=(0, 10))

        totals_header = tk.Frame(totals_card, bg=self.CARD_COLOR)
        totals_header.pack(fill="x", padx=16, pady=(10, 4))

        tk.Label(totals_header, text="ALL-TIME",
                 font=("Segoe UI", 8, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(side="left")

        totals_row = tk.Frame(totals_card, bg=self.CARD_COLOR)
        totals_row.pack(fill="x", padx=16, pady=(0, 12))

        self.lbl_total_kills = tk.Label(totals_row, text="0", font=("Segoe UI", 12, "bold"),
                                        bg=self.CARD_COLOR, fg=self.GREEN_COLOR)
        self.lbl_total_kills.pack(side="left", expand=True)
        tk.Label(totals_row, text="K", font=("Segoe UI", 9, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(side="left", padx=(2, 16))

        self.lbl_total_deaths = tk.Label(totals_row, text="0", font=("Segoe UI", 12, "bold"),
                                         bg=self.CARD_COLOR, fg=self.RED_COLOR)
        self.lbl_total_deaths.pack(side="left", expand=True)
        tk.Label(totals_row, text="D", font=("Segoe UI", 9, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(side="left", padx=(2, 16))

        self.lbl_total_kda = tk.Label(totals_row, text="0.00", font=("Segoe UI", 12, "bold"),
                                      bg=self.CARD_COLOR, fg=self.ACCENT_COLOR)
        self.lbl_total_kda.pack(side="left", expand=True)
        tk.Label(totals_row, text="KDA", font=("Segoe UI", 9, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(side="left", padx=(2, 0))

        # ACTION BUTTONS
        action_frame = tk.Frame(self.main_container, bg=self.BG_COLOR)
        action_frame.pack(fill="x", pady=(0, 10))

        self.btn_kill = self._make_action_button(action_frame, "＋  KILL", self.GREEN_COLOR,
                                                 self.GREEN_DARK, self.log_kill)
        self.btn_kill.pack(side="left", expand=True, fill="x", padx=(0, 4))

        self.btn_death = self._make_action_button(action_frame, "－  DEATH", self.RED_COLOR,
                                                  self.RED_DARK, self.log_death)
        self.btn_death.pack(side="left", expand=True, fill="x", padx=(4, 0))

        # HISTORY
        history_card = self._make_card(self.main_container)
        history_card.pack(fill="both", expand=True, pady=(0, 10))

        history_header = tk.Frame(history_card, bg=self.CARD_COLOR)
        history_header.pack(fill="x", padx=16, pady=(12, 8))

        tk.Label(history_header, text="DAILY ARCHIVE",
                 font=("Segoe UI", 8, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(side="left")

        tk.Label(history_header, text="click date to edit",
                 font=("Segoe UI", 7),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(side="right")

        list_frame = tk.Frame(history_card, bg=self.BG_COLOR)
        list_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.history_box = tk.Text(list_frame, font=("Consolas", 9), bg=self.BG_COLOR,
                                   fg=self.TEXT_COLOR, bd=0, relief="flat", wrap="none",
                                   cursor="arrow", padx=8, pady=8, spacing1=2, spacing3=2)
        scrollbar = tk.Scrollbar(list_frame, command=self.history_box.yview,
                                 bg=self.CARD_COLOR, troughcolor=self.BG_COLOR,
                                 activebackground=self.ACCENT_COLOR, bd=0)
        self.history_box.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.history_box.pack(side="left", fill="both", expand=True)

        self.history_box.bind("<Button-1>", self._on_history_box_click)
        self.history_box.bind("<Motion>", self._on_history_hover)

        self.history_box.tag_configure("clickable_date", foreground=self.CYAN_COLOR, underline=True)
        self.history_box.tag_configure("hover_date", foreground=self.YELLOW_COLOR, underline=True)
        self.history_box.tag_bind("clickable_date", "<Enter>", lambda e: self.history_box.config(cursor="hand2"))
        self.history_box.tag_bind("clickable_date", "<Leave>", lambda e: self.history_box.config(cursor="arrow"))

        # BOTTOM ACTIONS
        bottom_frame = tk.Frame(self.main_container, bg=self.BG_COLOR)
        bottom_frame.pack(fill="x")

        self._make_utility_button(bottom_frame, "📢  SHARE STATS", self.INFO_COLOR, "#1d4ed8",
                                  self.share_to_community).pack(fill="x", pady=(0, 4))

        self._make_utility_button(bottom_frame, "📤  Export Data (CSV)", self.CYAN_COLOR, self.CYAN_DARK,
                                  self.export_data).pack(fill="x", pady=(0, 4))

        reset_row = tk.Frame(bottom_frame, bg=self.BG_COLOR)
        reset_row.pack(fill="x", pady=(0, 4))

        self._make_utility_button(reset_row, "Reset Today", self.WARNING_COLOR, self.GOLD_DARK,
                                  self.clear_today_data).pack(side="left", expand=True, fill="x", padx=(0, 2))
        self._make_utility_button(reset_row, "Reset All", self.RED_COLOR, self.RED_DARK,
                                  self.clear_all_data).pack(side="left", expand=True, fill="x", padx=(2, 0))

        self.root.bind_all("<F5>", lambda e: self.log_kill())
        self.root.bind_all("<F6>", lambda e: self.log_death())

        # Resize grip - overrideredirect windows have no native border to
        # drag, so this corner handle lets the user grow/shrink the HUD
        # (e.g. to see more of the Daily Archive at once).
        self.resize_grip = tk.Label(
            self.border_frame, text="⋰", font=("Segoe UI", 11, "bold"),
            bg=self.CARD_COLOR, fg=self.TEXT_MUTED, cursor="bottom_right_corner"
        )
        self.resize_grip.place(relx=1.0, rely=1.0, anchor="se", width=20, height=20)
        self.resize_grip.bind("<Button-1>", self.start_resize)
        self.resize_grip.bind("<B1-Motion>", self.do_resize)
        self.resize_grip.bind("<Enter>", lambda e: self.resize_grip.config(fg=self.ACCENT_COLOR))
        self.resize_grip.bind("<Leave>", lambda e: self.resize_grip.config(fg=self.TEXT_MUTED))

        self.update_hud()

    def change_username(self):
        new_name = simpledialog.askstring(
            "Change Username",
            "Enter new username:",
            initialvalue=self.settings["username"],
            parent=self.root
        )
        if new_name and new_name.strip():
            self.settings["username"] = new_name.strip()[:20]
            self.save_settings()
            self.lbl_username.config(text=self.settings["username"])

    def _make_window_button(self, parent, text, command, hover_color):
        btn = tk.Label(parent, text=text, font=("Segoe UI", 10),
                       bg=self.CARD_COLOR, fg=self.TEXT_MUTED,
                       width=3, cursor="hand2")
        btn.bind("<Button-1>", lambda e: command())
        btn.bind("<Enter>", lambda e: btn.config(bg=hover_color, fg="#ffffff"))
        btn.bind("<Leave>", lambda e: btn.config(bg=self.CARD_COLOR, fg=self.TEXT_MUTED))
        return btn

    def _make_action_button(self, parent, text, color, hover_color, command):
        btn = tk.Label(parent, text=text, font=("Segoe UI", 11, "bold"),
                       bg=color, fg="#ffffff", cursor="hand2",
                       pady=11, bd=0)
        btn.bind("<Button-1>", lambda e: command())
        btn.bind("<Enter>", lambda e: btn.config(bg=hover_color))
        btn.bind("<Leave>", lambda e: btn.config(bg=color))
        return btn

    def _make_utility_button(self, parent, text, color, hover_color, command):
        btn = tk.Label(parent, text=text, font=("Segoe UI", 8, "bold"),
                       bg=self.CARD_COLOR, fg=color, cursor="hand2",
                       pady=7, bd=0, highlightthickness=1,
                       highlightbackground=color)
        btn.bind("<Button-1>", lambda e: command())
        btn.bind("<Enter>", lambda e: btn.config(bg=color, fg="#ffffff"))
        btn.bind("<Leave>", lambda e: btn.config(bg=self.CARD_COLOR, fg=color))
        return btn

    def update_hud(self):
        if self.is_minimized:
            return

        self.lbl_kills.config(text=str(self.kills))
        self.lbl_kda.config(text=format_kda(self.kills, self.deaths))
        self.lbl_streak.config(text=str(self.streak))
        self.lbl_streak_sub.config(text=f"MAX {self.highest_streak}")

        goal = max(1, self.settings.get("daily_goal", 10))
        progress = min(1.0, self.kills / goal)
        self.goal_fill.place(relwidth=progress)
        self.goal_fill.config(bg=self.GREEN_COLOR if self.kills >= goal else self.ACCENT_COLOR)
        self.lbl_goal.config(text=f"{self.kills}/{goal} DAILY GOAL" + ("  ✓" if self.kills >= goal else ""))

        net_gp = self.gp_gained - self.gp_lost
        net_color = self.GREEN_COLOR if net_gp >= 0 else self.RED_COLOR

        self.lbl_net_gp.config(text=format_signed_gp(net_gp), fg=net_color)
        self.lbl_gp_gained.config(text=f"+{format_gp(self.gp_gained)}")
        self.lbl_gp_lost.config(text=f"-{format_gp(self.gp_lost)}")

        avg_per_kill = self.gp_gained / self.kills if self.kills > 0 else 0
        self.lbl_gp_avg.config(text=format_gp(avg_per_kill))

        totals = self.get_all_time_totals()
        self.lbl_total_kills.config(text=str(totals["kills"]))
        self.lbl_total_deaths.config(text=str(totals["deaths"]))
        self.lbl_total_kda.config(text=totals["kda_display"])

        self.date_click_map = {}
        self.history_box.config(state="normal")
        self.history_box.delete("1.0", tk.END)

        for date_str, stats in sorted(
            self.all_history.items(),
            key=lambda x: self._safe_parse_date(x[0]),
            reverse=True
        ):
            if not isinstance(stats, dict):
                continue
            k = stats.get("kills", 0)
            d = stats.get("deaths", 0)
            max_s = stats.get("highest_streak", 0)
            net = stats.get("gp_gained", 0) - stats.get("gp_lost", 0)

            self.history_box.insert(tk.END, "  ")
            date_start = self.history_box.index(tk.INSERT)
            self.history_box.insert(tk.END, date_str, ("clickable_date",))
            date_end = self.history_box.index(tk.INSERT)
            self.date_click_map[(date_start, date_end)] = date_str

            self.history_box.insert(
                tk.END,
                f"   {format_kda(k, d):>7}  •  {k}/{d}  •  💰{format_signed_gp(net)}  •  🔥{max_s}\n"
            )

        self.history_box.config(state="disabled")

    def _on_history_box_click(self, event):
        click_index = self.history_box.index(f"@{event.x},{event.y}")
        for (start, end), date_str in self.date_click_map.items():
            try:
                start_line, start_char = map(int, start.split('.'))
                end_line, end_char = map(int, end.split('.'))
                click_line, click_char = map(int, click_index.split('.'))
                if start_line == click_line and start_char <= click_char < end_char:
                    self._edit_day(date_str)
                    return "break"
            except (ValueError, AttributeError):
                continue

    def _on_history_hover(self, event):
        click_index = self.history_box.index(f"@{event.x},{event.y}")
        self.history_box.tag_remove("hover_date", "1.0", tk.END)
        for (start, end), date_str in self.date_click_map.items():
            try:
                start_line, start_char = map(int, start.split('.'))
                click_line, click_char = map(int, click_index.split('.'))
                if start_line == click_line and start_char <= click_char < int(end.split('.')[1]):
                    self.history_box.tag_add("hover_date", start, end)
                    break
            except (ValueError, AttributeError):
                continue

    def _safe_parse_date(self, date_str):
        try:
            return datetime.strptime(date_str, "%m/%d/%Y")
        except (ValueError, TypeError):
            return datetime.now()

    def toggle_minimize(self):
        if not self.is_minimized:
            w = self.root.winfo_width()
            h = self.root.winfo_height()
            self._last_size = f"{w}x{h}"
            self.main_container.pack_forget()
            self.root.geometry(f"{w}x40")
            self.btn_min.config(text="＋")
            self.is_minimized = True
        else:
            self.root.geometry(self._last_size)
            self.main_container.pack(fill="both", expand=True, padx=14, pady=14)
            self.btn_min.config(text="─")
            self.is_minimized = False
            self.update_hud()

    def start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def do_drag(self, event):
        x = self.root.winfo_x() + (event.x - self._drag_x)
        y = self.root.winfo_y() + (event.y - self._drag_y)
        self.root.geometry(f"+{x}+{y}")

    def start_resize(self, event):
        self._resize_start_x = event.x_root
        self._resize_start_y = event.y_root
        self._resize_start_w = self.root.winfo_width()
        self._resize_start_h = self.root.winfo_height()
        return "break"

    def do_resize(self, event):
        dx = event.x_root - self._resize_start_x
        dy = event.y_root - self._resize_start_y
        new_w = max(320, self._resize_start_w + dx)
        new_h = max(420, self._resize_start_h + dy)
        self.root.geometry(f"{new_w}x{new_h}")
        if not self.is_minimized:
            self._last_size = f"{new_w}x{new_h}"
        return "break"

    def clear_today_data(self):
        if messagebox.askyesno(
            "Reset Today",
            f"Reset today ({self.current_date})?\n"
            f"Current: {self.kills} kills / {self.deaths} deaths\n"
            f"GP: +{format_gp(self.gp_gained)} / -{format_gp(self.gp_lost)}"
        ):
            if self.current_date in self.all_history:
                del self.all_history[self.current_date]
            self.kills = 0
            self.deaths = 0
            self.streak = 0
            self.highest_streak = 0
            self.gp_gained = 0
            self.gp_lost = 0
            self.save_data()
            self.update_hud()

    def _edit_day(self, date_str):
        data = self.all_history.get(date_str, {})
        kills = data.get("kills", 0)
        deaths = data.get("deaths", 0)
        highest_streak = data.get("highest_streak", 0)
        gp_gained = data.get("gp_gained", 0)
        gp_lost = data.get("gp_lost", 0)

        win = tk.Toplevel(self.root)
        win.title(f"Edit {date_str}")
        win.geometry("300x420")
        win.configure(bg=self.BG_COLOR)
        win.attributes("-topmost", True)
        win.overrideredirect(True)

        x = self.root.winfo_x() + 370
        y = self.root.winfo_y()
        win.geometry(f"+{x}+{y}")

        border = tk.Frame(win, bg=self.BORDER_COLOR)
        border.pack(fill="both", expand=True, padx=1, pady=1)

        top = tk.Frame(border, bg=self.CARD_COLOR, height=42)
        top.pack(fill="x")
        top.pack_propagate(False)
        tk.Label(top, text=f"✎  EDIT {date_str}", font=("Segoe UI", 10, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_COLOR).pack(side="left", padx=14, pady=10)
        self._make_window_button(top, "✕", win.destroy, self.RED_COLOR).pack(side="right", padx=8, pady=8)

        content = tk.Frame(border, bg=self.BG_COLOR)
        content.pack(fill="both", expand=True, padx=14, pady=14)

        def make_field(label_text, value):
            tk.Label(content, text=label_text, font=("Segoe UI", 8, "bold"),
                     bg=self.BG_COLOR, fg=self.TEXT_MUTED).pack(anchor="w", pady=(6, 0))
            var = tk.StringVar(value=str(value))
            entry = tk.Entry(content, textvariable=var, font=("Segoe UI", 10),
                             bg=self.CARD_COLOR, fg=self.TEXT_COLOR, insertbackground=self.TEXT_COLOR,
                             relief="flat", highlightthickness=1, highlightbackground=self.BORDER_COLOR)
            entry.pack(fill="x", pady=(2, 0), ipady=4)
            return var

        kills_var = make_field("KILLS", kills)
        deaths_var = make_field("DEATHS", deaths)
        streak_var = make_field("HIGHEST STREAK", highest_streak)
        gp_gained_var = make_field("GP GAINED", gp_gained)
        gp_lost_var = make_field("GP LOST", gp_lost)

        def parse_nonneg_int(s, fallback):
            try:
                v = int(s)
                return v if v >= 0 else fallback
            except ValueError:
                return fallback

        def save_and_close():
            new_kills = parse_nonneg_int(kills_var.get(), kills)
            new_deaths = parse_nonneg_int(deaths_var.get(), deaths)
            new_streak = parse_nonneg_int(streak_var.get(), highest_streak)
            new_gp_gained = parse_nonneg_int(gp_gained_var.get(), gp_gained)
            new_gp_lost = parse_nonneg_int(gp_lost_var.get(), gp_lost)

            self.all_history[date_str] = {
                "kills": new_kills,
                "deaths": new_deaths,
                "streak": data.get("streak", 0),
                "highest_streak": new_streak,
                "gp_gained": new_gp_gained,
                "gp_lost": new_gp_lost
            }

            if date_str == self.current_date:
                self.reset_today_variables_locally()

            self.save_data()
            self.update_hud()
            win.destroy()

        def reset_day():
            win.destroy()
            self._reset_specific_day(date_str)

        self._make_utility_button(content, "Save Changes", self.GREEN_COLOR, self.GREEN_DARK,
                                  save_and_close).pack(fill="x", pady=(14, 6))
        self._make_utility_button(content, "Reset This Day", self.WARNING_COLOR, self.GOLD_DARK,
                                  reset_day).pack(fill="x")

    def _reset_specific_day(self, date_str):
        if messagebox.askyesno("Reset Day", f"Reset all stats for {date_str}?"):
            if date_str in self.all_history:
                del self.all_history[date_str]
            if date_str == self.current_date:
                self.kills = 0
                self.deaths = 0
                self.streak = 0
                self.highest_streak = 0
                self.gp_gained = 0
                self.gp_lost = 0
            self.save_data()
            self.update_hud()

    def clear_all_data(self):
        if messagebox.askyesno("Reset All", "Delete ALL data permanently?"):
            self.all_history = {}
            self.reset_today_variables_locally()
            self.save_data()
            self.update_hud()

    def safely_close_app(self):
        self.save_data()
        self.save_fight_log()
        self.save_settings()
        self.root.destroy()

    def share_to_community(self):
        net_gp = self.gp_gained - self.gp_lost
        totals = self.get_all_time_totals()

        share_msg = (
            f"OSRS NH PvP: {self.kills}K/{self.deaths}D ({format_kda(self.kills, self.deaths)} KDA) "
            f"| Today: {format_signed_gp(net_gp)} GP "
            f"| All-time: {totals['kills']}/{totals['deaths']} | "
            f"Net: {format_signed_gp(totals['net_gp'])} GP "
            f"| {self.settings['username']}"
        )

        share_win = tk.Toplevel(self.root)
        share_win.title("Share")
        share_win.geometry("280x180")
        share_win.configure(bg=self.BG_COLOR)
        share_win.attributes("-topmost", True)
        share_win.overrideredirect(True)

        x = self.root.winfo_x() + 370
        y = self.root.winfo_y() + 100
        share_win.geometry(f"+{x}+{y}")

        border = tk.Frame(share_win, bg=self.BORDER_COLOR)
        border.pack(fill="both", expand=True, padx=1, pady=1)
        content = tk.Frame(border, bg=self.CARD_COLOR)
        content.pack(fill="both", expand=True)

        tk.Label(content, text="SHARE STATS", font=("Segoe UI", 10, "bold"),
                 bg=self.CARD_COLOR, fg=self.TEXT_COLOR).pack(pady=(16, 8))
        tk.Label(content, text="Where to share?", font=("Segoe UI", 8),
                 bg=self.CARD_COLOR, fg=self.TEXT_MUTED).pack(pady=(0, 12))

        def open_link(platform):
            text_encoded = urllib.parse.quote(share_msg)
            if platform == 'reddit':
                url = f"https://www.reddit.com/submit?title={text_encoded}"
            else:
                url = f"https://twitter.com/intent/tweet?text={text_encoded}"
            webbrowser.open(url)
            share_win.destroy()

        btn_row = tk.Frame(content, bg=self.CARD_COLOR)
        btn_row.pack(fill="x", padx=20)

        self._make_utility_button(btn_row, "Reddit", self.WARNING_COLOR, self.GOLD_DARK,
                                  lambda: open_link('reddit')).pack(side="left", expand=True, fill="x", padx=(0, 4))
        self._make_utility_button(btn_row, "Twitter / X", self.INFO_COLOR, "#1d4ed8",
                                  lambda: open_link('twitter')).pack(side="left", expand=True, fill="x", padx=(4, 0))

        self._make_utility_button(content, "Cancel", self.TEXT_MUTED, self.BORDER_COLOR,
                                  share_win.destroy).pack(fill="x", padx=20, pady=(12, 16))


if __name__ == "__main__":
    root = tk.Tk()
    app = CommunityPvPHUD(root)
    root.mainloop()
