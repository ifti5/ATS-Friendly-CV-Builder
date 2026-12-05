import tkinter as tk
from tkinter import ttk
import pyodbc
import json
import datetime
import tkinter.messagebox as messagebox
import threading
import time

# Import winsound for the audio alarm (Windows only)
try:
    import winsound
    HAS_SOUND = True
except ImportError:
    HAS_SOUND = False

# ==========================================
# 1. CONFIGURATION & ALLOWED STATIONS
# ==========================================
REFRESH_RATE_MS = 5000  # Auto-refresh every 5 seconds

# Explicitly defining all allowed starting stations
ALLOWED_STARTS = {
    'CCTWS1', 'CCTWS2', 'CCTWS3', 'CCTWS4',
    'CCTWS01', 'CCTWS02', 'CCTWS03', 'CCTWS04', 'CCTWS05',
    'INWS01', 'INWS0101', 'INWS0102', 'INWS0201', 'INWS0202', 
    'INWS0301', 'INWS0302', 'INWS0401', 'INWS0402', 'INWS0501', 'INWS0502', 
    'INWS0601', 'INWS0602', 'INWS0701', 'INWS0702', 'INWS0801', 'INWS0802', 
    'INWS0901', 'INWS0902', 'INWS1001', 'INWS1002'
}

# ==========================================
# 2. GUI APPLICATION CLASS
# ==========================================
class AGVMonitorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        
        self.title("Trolley Trap")
        
        # Start maximized
        try:
            self.state('zoomed')
        except:
            self.attributes('-zoomed', True)
            
        self.geometry("1200x800")
        
        # --- MODERN DARK THEME COLORS ---
        self.bg_main = "#0B0F19"       # Very dark navy/black
        self.bg_card = "#111827"       # Dark slate
        self.text_main = "#F3F4F6"     # Off-white
        self.text_muted = "#9CA3AF"    # Gray
        self.accent_blue = "#3B82F6"   # Bright blue
        
        self.configure(bg=self.bg_main)
        
        # State variables
        self.logged_alarms = set()
        self.active_alarms_count = 0
        self.is_pulsing = False
        
        # Smooth Animation Gradient (Bright Red to Dark Red)
        self.pulse_colors = [
            "#FF1A1A", "#E61717", "#CC1414", "#B31212", "#990F0F", 
            "#800D0D", "#990F0F", "#B31212", "#CC1414", "#E61717"
        ]
        self.pulse_index = 0
        
        # Database Connection
        self.conn = None
        self.connect_to_db()
        
        self.setup_ui()
        self.update_clock()
        self.auto_refresh()

    def connect_to_db(self):
        """Establishes connection to the MESDB SQL Server."""
        try:
            conn_str = (
                "DRIVER={SQL Server};"
                "SERVER=192.168.192.74;"
                "DATABASE=MESDB;"
                "UID=abluiftekhar;"
                "PWD=Crystal@123"
            )
            self.conn = pyodbc.connect(conn_str)
            print("Successfully connected to database.")
        except Exception as e:
            messagebox.showerror("Database Connection Error", f"Could not connect to database:\n{e}")
            self.conn = None

    def setup_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        
        # --- STYLES ---
        style.configure("Header.TLabel", background=self.bg_main, foreground=self.accent_blue, font=("Segoe UI", 22, "bold"), padding=15)
        style.configure("Clock.TLabel", background=self.bg_main, foreground=self.text_muted, font=("Segoe UI", 14, "bold"))
        style.configure("Status.TLabel", background=self.bg_main, foreground=self.text_muted, font=("Segoe UI", 10), padding=10)
        
        style.configure("Modern.TButton", font=("Segoe UI", 10, "bold"), padding=8, background="#1F2937", foreground=self.text_main, borderwidth=0)
        style.map("Modern.TButton", background=[('active', '#374151')])

        # Treeview (Table) Dark Style
        style.configure("Treeview", 
                        background=self.bg_card, 
                        foreground=self.text_main, 
                        rowheight=45, 
                        fieldbackground=self.bg_card, 
                        borderwidth=0, 
                        font=("Segoe UI", 12))
        
        style.configure("Treeview.Heading", 
                        background="#1F2937", 
                        foreground=self.accent_blue, 
                        font=("Segoe UI", 12, "bold"), 
                        borderwidth=0, 
                        padding=12)
                        
        style.map("Treeview", background=[('selected', '#1E3A8A')], foreground=[('selected', '#FFFFFF')])
        style.map("Treeview.Heading", background=[('active', '#374151')])

        # --- LAYOUT ---
        # Header Frame (Title + Clock)
        self.header_frame = tk.Frame(self, bg=self.bg_main)
        self.header_frame.pack(fill=tk.X, padx=20, pady=(10, 0))
        
        ttk.Label(self.header_frame, text="Traolley Trap", style="Header.TLabel").pack(side=tk.LEFT)
        self.clock_label = ttk.Label(self.header_frame, text="00:00:00", style="Clock.TLabel")
        self.clock_label.pack(side=tk.RIGHT, padx=20, pady=20)

        # Animated Alarm Banner (Using tk.Label for color animation support)
        self.alarm_label = tk.Label(self, text="", bg="#FF1A1A", fg="#FFFFFF", font=("Segoe UI", 16, "bold"), pady=12)

        # Main Content Container
        main_container = tk.Frame(self, bg=self.bg_main)
        main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=15)

        paned_window = ttk.PanedWindow(main_container, orient=tk.VERTICAL)
        paned_window.pack(fill=tk.BOTH, expand=True)

        # --- TOP CARD: LIVE MONITOR ---
        live_card = tk.Frame(paned_window, bg=self.bg_card, bd=0, highlightbackground="#1F2937", highlightthickness=2)
        paned_window.add(live_card, weight=3)

        live_header = tk.Frame(live_card, bg=self.bg_card)
        live_header.pack(fill=tk.X, padx=20, pady=15)
        tk.Label(live_header, text="🟢 LIVE MONITORED ROUTES", bg=self.bg_card, fg=self.text_main, font=("Segoe UI", 13, "bold")).pack(side=tk.LEFT)

        columns_live = ("trolley", "first_station", "last_station")
        self.tree_live = ttk.Treeview(live_card, columns=columns_live, show="headings", style="Treeview")
        self.tree_live.heading("trolley", text="Trolley Number")
        self.tree_live.heading("first_station", text="Origin Station")
        self.tree_live.heading("last_station", text="Destination Station")
        
        for col in columns_live:
            self.tree_live.column(col, width=300, anchor="center")
        
        scroll_live = ttk.Scrollbar(live_card, orient=tk.VERTICAL, command=self.tree_live.yview)
        self.tree_live.configure(yscroll=scroll_live.set)
        self.tree_live.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(20, 0), pady=(0, 20))
        scroll_live.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 20), pady=(0, 20))

        # --- BOTTOM CARD: ALARM HISTORY ---
        history_card = tk.Frame(paned_window, bg=self.bg_card, bd=0, highlightbackground="#1F2937", highlightthickness=2)
        paned_window.add(history_card, weight=2)

        hist_header = tk.Frame(history_card, bg=self.bg_card)
        hist_header.pack(fill=tk.X, padx=20, pady=15)
        tk.Label(hist_header, text="🕒 ALARM HISTORY LOG", bg=self.bg_card, fg=self.text_main, font=("Segoe UI", 13, "bold")).pack(side=tk.LEFT)
        ttk.Button(hist_header, text="🗑️ Clear History", style="Modern.TButton", command=self.clear_history).pack(side=tk.RIGHT)

        columns_hist = ("timestamp", "trolley", "first_station", "last_station")
        self.tree_hist = ttk.Treeview(history_card, columns=columns_hist, show="headings", style="Treeview")
        self.tree_hist.heading("timestamp", text="Time Detected")
        self.tree_hist.heading("trolley", text="Trolley Number")
        self.tree_hist.heading("first_station", text="Origin Station")
        self.tree_hist.heading("last_station", text="Destination Station")
        
        for col in columns_hist:
            self.tree_hist.column(col, width=250, anchor="center")
        
        scroll_hist = ttk.Scrollbar(history_card, orient=tk.VERTICAL, command=self.tree_hist.yview)
        self.tree_hist.configure(yscroll=scroll_hist.set)
        self.tree_hist.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(20, 0), pady=(0, 20))
        scroll_hist.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 20), pady=(0, 20))

        # --- ROW COLORS (Dark Mode Optimized) ---
        self.tree_live.tag_configure('oddrow', background="#111827")
        self.tree_live.tag_configure('evenrow', background="#1F2937")
        self.tree_live.tag_configure('alarmrow', background="#450A0A", foreground="#FCA5A5") # Deep Red bg, Light Red text
        self.tree_hist.tag_configure('histrow', background="#422006", foreground="#FDE047") # Deep Amber bg, Yellow text

        # Footer Status Bar
        self.status_label = ttk.Label(self, text="🔄 Initializing system...", style="Status.TLabel")
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X)

    def update_clock(self):
        """Updates the digital clock in the header every second."""
        now = datetime.datetime.now().strftime("%H:%M:%S | %Y-%m-%d")
        self.clock_label.config(text=now)
        self.after(1000, self.update_clock)

    def clear_history(self):
        """Clears the alarm history log."""
        for item in self.tree_hist.get_children():
            self.tree_hist.delete(item)
        self.logged_alarms.clear()

    def fetch_data(self):
        """Executes the SQL query, processes JSON, and determines alarm status."""
        if not self.conn:
            return []
        try:
            cursor = self.conn.cursor()
            query = "SELECT podCode, positionCodePath FROM AGV_QUEUE WHERE taskTyp='CutTAA01'"
            cursor.execute(query)
            rows = cursor.fetchall()
            
            processed_data = []
            for row in rows:
                trolley_num = row.podCode
                path_json_str = row.positionCodePath
                
                if not path_json_str:
                    continue
                try:
                    path_data = json.loads(path_json_str)
                    if not path_data or len(path_data) < 1:
                        continue
                        
                    first_station = path_data[0].get("PositionCode", "")
                    last_station = path_data[-1].get("PositionCode", "")
                    
                    if first_station in ALLOWED_STARTS:
                        
                        is_alarm = True
                        
                        # --- ALARM EXCEPTIONS ---
                        # 1. Ignore if it starts with INWS and goes to RECUTWIP
                        if first_station.startswith("INWS") and last_station.upper() == "RECUTWIP":
                            is_alarm = False
                        # 2. Ignore if destination is VAPWIP
                        elif last_station.upper() == "VAPWIP":
                            is_alarm = False
                        # 3. Ignore if it starts at CCTWS4 and goes to RECUT
                        elif first_station.upper() == "CCTWS4" and last_station.upper() == "RECUT":
                            is_alarm = False
                        # 4. Ignore if destination is SUBWIP
                        elif last_station.upper() == "SUBWIP":
                            is_alarm = False
                            
                        processed_data.append((trolley_num, first_station, last_station, is_alarm))
                except json.JSONDecodeError:
                    continue
            return processed_data
        except pyodbc.Error as e:
            print(f"Database query error: {e}")
            return []

    def play_ecg_sound(self):
        """Plays a hospital ECG double-beep in a background thread to prevent UI freezing."""
        if HAS_SOUND:
            # 800Hz for 150ms mimics a medical monitor beep
            winsound.Beep(800, 150)
            time.sleep(0.1)
            winsound.Beep(800, 150)

    def animate_banner(self):
        """Smoothly pulses the alarm banner color at 60fps."""
        if self.active_alarms_count > 0:
            color = self.pulse_colors[self.pulse_index]
            self.alarm_label.config(bg=color)
            self.pulse_index = (self.pulse_index + 1) % len(self.pulse_colors)
            self.after(50, self.animate_banner) # 50ms = ~20fps smooth pulse
        else:
            self.is_pulsing = False

    def update_ui(self):
        """Updates the Treeviews and handles alarm logic."""
        if not self.conn:
            self.status_label.config(text="❌ Database connection failed. Retrying...")
            self.connect_to_db()
            return

        data = self.fetch_data()
        
        for item in self.tree_live.get_children():
            self.tree_live.delete(item)
            
        self.active_alarms_count = 0
        
        for index, record in enumerate(data):
            trolley, first, last, is_alarm = record
            
            if is_alarm:
                self.active_alarms_count += 1
                tag = 'alarmrow'
                
                history_key = (trolley, first, last)
                if history_key not in self.logged_alarms:
                    self.logged_alarms.add(history_key)
                    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
                    self.tree_hist.insert("", 0, values=(timestamp, trolley, first, last), tags=('histrow',))
            else:
                tag = 'evenrow' if index % 2 == 0 else 'oddrow'
                
            self.tree_live.insert("", tk.END, values=(trolley, first, last), tags=(tag,))
            
        # Handle visual/audio alarm banner
        if self.active_alarms_count > 0:
            self.alarm_label.config(text=f"⚠️ CRITICAL ALARM: {self.active_alarms_count} ACTIONABLE TROLLEY(S) DETECTED ⚠️")
            self.alarm_label.pack(fill=tk.X, after=self.header_frame)
            
            # Trigger ECG Sound in background thread
            threading.Thread(target=self.play_ecg_sound, daemon=True).start()
            
            # Start smooth pulsing animation if not already running
            if not self.is_pulsing:
                self.is_pulsing = True
                self.animate_banner()
        else:
            self.alarm_label.pack_forget()
            self.is_pulsing = False
            
        self.status_label.config(text=f"✅ System Active   |   📊 Monitoring {len(data)} active routes")

    def auto_refresh(self):
        """Automatically refreshes the UI every REFRESH_RATE_MS milliseconds."""
        self.update_ui()
        self.after(REFRESH_RATE_MS, self.auto_refresh)

# ==========================================
# 3. MAIN EXECUTION
# ==========================================
if __name__ == "__main__":
    app = AGVMonitorApp()
    app.mainloop()
