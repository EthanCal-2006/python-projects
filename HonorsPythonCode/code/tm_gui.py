"""
tm-gui: desktop window for reviewing saved tape-measure readings.

Run on the Pi (with a display), from the folder this file is in:
    python3 -m tm_gui

History tab (Tech Spec FR-16 to FR-21):
  - Lists the newest 500 readings, newest first, refreshed every 2 s
  - Shows date and local time, value, unit, temperature, label, and a
    "not verified" flag when the Pi's clock wasn't synced
  - cm / in switch (remembered in the settings table)
  - Edit a label (max 40 characters), delete readings (with confirmation)
  - Copy selected rows to the clipboard; export selected or all rows to CSV

Analysis tab:
  - Graphs of distance, temperature and humidity over a chosen time range
  - Summary statistics (min / max / mean / median / spread, tare presses,
    readings per minute, temperature and humidity)
  - Save a report (text summary + graph image)

Alerts (banner at the top, checked every 2 s):
  - No new readings for 15 s (tape_measure not running?)
  - Temperature or humidity outside the DHT11's rated range
  - Pi clock not synchronised (timestamps may be wrong)

Database connection settings come from environment variables:
    TM_DB_NAME        (default: measurement_data)
    TM_GUI_USER       (default: tm_gui)
    TM_GUI_PASSWORD   (default: empty)
    TM_DB_HOST        (default: localhost)
"""

import csv
import os
import statistics
import tkinter as tk
from datetime import datetime, timedelta, timezone
from tkinter import filedialog, messagebox, ttk

DB_NAME = os.environ.get("TM_DB_NAME", "measurement_data")
DB_USER = os.environ.get("TM_GUI_USER", "tm_gui")
DB_PASSWORD = os.environ.get("TM_GUI_PASSWORD", "")
DB_HOST = os.environ.get("TM_DB_HOST", "localhost")

REFRESH_MS = 2000
LIST_LIMIT = 500
LABEL_MAX = 40
UNITS = ("cm", "in")

ANALYSIS_REFRESH_MS = 10000
ANALYSIS_MAX_ROWS = 20000  # most recent rows used for one analysis
PLOT_MAX_POINTS = 2000  # thin out the graph above this many points
PLOT_GAP_SECONDS = 10  # break the line where no readings were saved for longer
STALE_SECONDS = 15  # alert if the newest reading is older than this
DHT11_TEMP_RANGE = (0.0, 50.0)  # DHT11 rated range, deg C
DHT11_HUMIDITY_RANGE = (20.0, 90.0)  # DHT11 rated range, %RH

RANGES = {
    "Last 5 minutes": timedelta(minutes=5),
    "Last hour": timedelta(hours=1),
    "Last 24 hours": timedelta(hours=24),
    "Last 7 days": timedelta(days=7),
    "All readings": None,
}

SELECT_COLS = (
    "id, measured_at_utc, time_valid, distance_mm, tare, "
    "temperature_c, humidity_pct, label"
)


# ---------------------------------------------------------------- formatting


def format_value(distance_mm, unit):
    """Stored value is always mm. cm: 1 decimal; in: 2 decimals (NFR-19)."""
    if unit == "in":
        return f"{distance_mm / 25.4:.2f}"
    return f"{distance_mm / 10:.1f}"


def break_gaps(times, values, gap):
    """Insert a blank point wherever readings stop for longer than `gap`,
    so the graph shows a break instead of a line across the missing time."""
    xs, ys = [], []
    for k, (t, v) in enumerate(zip(times, values)):
        if k and t - times[k - 1] > gap:
            xs.append(times[k - 1] + (t - times[k - 1]) / 2)
            ys.append(float("nan"))
        xs.append(t)
        ys.append(v)
    return xs, ys


def to_local(utc_naive):
    """measured_at_utc has no time zone: treat it as UTC and show local time."""
    return utc_naive.replace(tzinfo=timezone.utc).astimezone()


def csv_safe(text):
    """Stop spreadsheet apps from running a label as a formula (NFR-30)."""
    if text and text[0] in "=+-@":
        return "'" + text
    return text


def row_fields(row, unit):
    """One database row -> the values shown in the list, copied, and exported."""
    rid, at_utc, time_valid, mm, tare, temp_c, hum, label = row
    local = to_local(at_utc)
    return {
        "id": rid,
        "date": local.strftime("%Y-%m-%d"),
        "time": local.strftime("%I:%M:%S %p").lstrip("0"),
        "value": format_value(mm, unit),
        "unit": unit,
        "temp": f"{float(temp_c):.1f}",
        "label": label or "",
        "tare": "tare" if tare else "",
        "clock": "" if time_valid else "not verified",
    }


# ---------------------------------------------------------------- database


class Store:
    """All database access for the GUI, through the tm_gui account."""

    def __init__(self):
        self.conn = None

    def connect(self):
        import mariadb

        self.conn = mariadb.connect(
            user=DB_USER, password=DB_PASSWORD, host=DB_HOST, database=DB_NAME
        )
        self.conn.autocommit = True

    def _cur(self):
        if self.conn is None:
            self.connect()
        return self.conn.cursor()

    def _run(self, sql, params=(), fetch=False):
        """Run one query; on a lost connection, reconnect once and retry."""
        for attempt in (1, 2):
            try:
                cur = self._cur()
                cur.execute(sql, params)
                return cur.fetchall() if fetch else cur.rowcount
            except Exception:
                try:
                    if self.conn is not None:
                        self.conn.close()
                except Exception:
                    pass
                self.conn = None
                if attempt == 2:
                    raise

    def newest(self, limit=LIST_LIMIT):
        return self._run(
            f"SELECT {SELECT_COLS} FROM measurements "
            "ORDER BY measured_at_utc DESC, id DESC LIMIT ?",
            (limit,),
            fetch=True,
        )

    def by_ids(self, ids):
        marks = ",".join("?" * len(ids))
        return self._run(
            f"SELECT {SELECT_COLS} FROM measurements WHERE id IN ({marks}) "
            "ORDER BY measured_at_utc DESC, id DESC",
            tuple(ids),
            fetch=True,
        )

    def all_rows(self):
        return self._run(
            f"SELECT {SELECT_COLS} FROM measurements "
            "ORDER BY measured_at_utc DESC, id DESC",
            fetch=True,
        )

    def since(self, since_utc, limit=ANALYSIS_MAX_ROWS):
        """Readings for analysis, oldest first.

        Each row: (time_utc, distance_mm, temp, humidity, tare, time_valid)
        """
        cols = ("measured_at_utc, distance_mm, temperature_c, humidity_pct, "
                "tare, time_valid")
        if since_utc is None:
            rows = self._run(
                f"SELECT {cols} FROM measurements "
                "ORDER BY measured_at_utc DESC LIMIT ?",
                (limit,),
                fetch=True,
            )
        else:
            rows = self._run(
                f"SELECT {cols} FROM measurements WHERE measured_at_utc >= ? "
                "ORDER BY measured_at_utc DESC LIMIT ?",
                (since_utc, limit),
                fetch=True,
            )
        return list(reversed(rows))

    def count(self):
        return self._run("SELECT COUNT(*) FROM measurements", fetch=True)[0][0]

    def set_label(self, rid, label):
        self._run(
            "UPDATE measurements SET label = ? WHERE id = ?", (label or None, rid)
        )

    def delete(self, ids):
        marks = ",".join("?" * len(ids))
        return self._run(f"DELETE FROM measurements WHERE id IN ({marks})", tuple(ids))

    def get_unit(self):
        rows = self._run(
            "SELECT setting_value FROM settings WHERE setting_key = 'display_unit'",
            fetch=True,
        )
        return rows[0][0] if rows and rows[0][0] in UNITS else "cm"

    def set_unit(self, unit):
        self._run(
            "UPDATE settings SET setting_value = ? WHERE setting_key = 'display_unit'",
            (unit,),
        )


# ---------------------------------------------------------------- analysis


def summarize(rows, unit):
    """Statistics for rows of (time_utc, distance_mm, temp, humidity, tare, time_valid)."""
    if not rows:
        return None
    mm = [r[1] for r in rows]
    temps = [float(r[2]) for r in rows]
    hums = [float(r[3]) for r in rows]
    first, last = to_local(rows[0][0]), to_local(rows[-1][0])
    minutes = max((last - first).total_seconds() / 60.0, 1 / 60.0)
    spread = statistics.stdev(mm) if len(mm) > 1 else 0.0
    return {
        "Readings": f"{len(rows):,}",
        "From": first.strftime("%Y-%m-%d %I:%M:%S %p"),
        "To": last.strftime("%Y-%m-%d %I:%M:%S %p"),
        "Readings per minute": f"{len(rows) / minutes:.1f}",
        "Tare presses": str(sum(1 for r in rows if r[4])),
        f"Distance min ({unit})": format_value(min(mm), unit),
        f"Distance max ({unit})": format_value(max(mm), unit),
        f"Distance mean ({unit})": format_value(statistics.fmean(mm), unit),
        f"Distance median ({unit})": format_value(statistics.median(mm), unit),
        f"Distance spread, std dev ({unit})": format_value(spread, unit),
        "Temperature avg / min / max (°C)": (
            f"{statistics.fmean(temps):.1f} / {min(temps):.1f} / {max(temps):.1f}"
        ),
        "Humidity avg (%RH)": f"{statistics.fmean(hums):.1f}",
        "Clock-verified readings": (
            f"{100 * sum(1 for r in rows if r[5]) / len(rows):.0f}%"
        ),
    }


def check_alerts(newest_row, now_utc=None):
    """Alert messages for the newest reading (a history row); [] when all is well."""
    if newest_row is None:
        return ["No readings saved yet. Start the device with start.sh."]
    now_utc = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
    _, at_utc, time_valid, _, _, temp_c, hum, _ = newest_row
    alerts = []
    age = (now_utc - at_utc).total_seconds()
    if age > STALE_SECONDS:
        mins = age / 60
        when = f"{mins:.0f} min" if mins >= 1 else f"{age:.0f} s"
        alerts.append(f"No new readings for {when} – is the device running?")
    t, h = float(temp_c), float(hum)
    t_lo, t_hi = DHT11_TEMP_RANGE
    h_lo, h_hi = DHT11_HUMIDITY_RANGE
    if not t_lo <= t <= t_hi:
        alerts.append(
            f"Temperature {t:.1f} °C is outside the sensor's "
            f"{t_lo:.0f}–{t_hi:.0f} °C range; distances may be less accurate."
        )
    if not h_lo <= h <= h_hi:
        alerts.append(
            f"Humidity {h:.0f} % is outside the sensor's "
            f"{h_lo:.0f}–{h_hi:.0f} % range."
        )
    if not time_valid:
        alerts.append("Pi clock is not synchronised – saved times may be wrong.")
    return alerts


def write_report(path, range_name, unit, stats, alerts):
    """Plain-text report of an analysis."""
    lines = [
        "Digital Tape Measure – Measurement Report",
        f"Created: {datetime.now():%Y-%m-%d %I:%M %p}",
        f"Range: {range_name}",
        "",
    ]
    if stats is None:
        lines.append("No readings in this range.")
    else:
        width = max(len(k) for k in stats)
        lines += [f"{k.ljust(width)}  {v}" for k, v in stats.items()]
    lines += ["", "Alerts:"] + ([f"  - {a}" for a in alerts] or ["  none"])
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------- window

COLUMNS = [
    ("id", "#", 60, "e"),
    ("date", "Date", 95, "w"),
    ("time", "Time", 95, "w"),
    ("value", "Value", 80, "e"),
    ("unit", "Unit", 45, "w"),
    ("temp", "Temp °C", 70, "e"),
    ("tare", "Tare", 50, "w"),
    ("label", "Label", 260, "w"),
    ("clock", "Clock", 95, "w"),
]


class App(tk.Tk):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.title("Tape Measure – Measurements")
        self.geometry("1040x620")
        self.minsize(760, 360)
        self.rows = []  # last rows fetched from the DB
        self.shown_key = None  # what's currently drawn, to skip redundant redraws
        self.unit = tk.StringVar(value="cm")
        self.status = tk.StringVar(value="Connecting…")
        self._build()
        self._bind_keys()
        self._load_unit()
        self.refresh()
        self.after(ANALYSIS_REFRESH_MS, self._auto_analysis)

    # -- layout
    def _build(self):
        # alert banner (only shown when there is something to report)
        self.alert_text = tk.StringVar()
        self.banner = tk.Label(
            self,
            textvariable=self.alert_text,
            bg="#fff4d6",
            fg="#7a4b00",
            anchor="w",
            justify="left",
            padx=10,
            pady=6,
        )

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=6, pady=(6, 0))
        history = ttk.Frame(self.tabs)
        analysis = ttk.Frame(self.tabs)
        self.tabs.add(history, text="History")
        self.tabs.add(analysis, text="Analysis")
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._on_tab())

        bar = ttk.Frame(history, padding=(8, 8, 8, 4))
        bar.pack(fill="x")
        ttk.Button(bar, text="Edit label", command=self.edit_label).pack(side="left")
        ttk.Button(bar, text="Delete", command=self.delete_selected).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(bar, text="Copy", command=self.copy_selected).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(
            bar, text="Export selected", command=lambda: self.export(selected_only=True)
        ).pack(side="left", padx=(18, 0))
        ttk.Button(
            bar, text="Export all", command=lambda: self.export(selected_only=False)
        ).pack(side="left", padx=(6, 0))
        units = ttk.Frame(bar)
        units.pack(side="right")
        ttk.Label(units, text="Unit:").pack(side="left", padx=(0, 4))
        for u in UNITS:
            ttk.Radiobutton(
                units, text=u, value=u, variable=self.unit, command=self.change_unit
            ).pack(side="left")

        body = ttk.Frame(history, padding=(8, 0, 8, 8))
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            body,
            columns=[c[0] for c in COLUMNS],
            show="headings",
            selectmode="extended",
        )
        for key, title, width, anchor in COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor=anchor, stretch=(key == "label"))
        self.tree.tag_configure("unverified", foreground="#a15c00")
        self.tree.tag_configure("tare", background="#eef4ff")
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.edit_label())

        self._build_analysis(analysis)
        ttk.Label(self, textvariable=self.status, padding=(10, 4), anchor="w").pack(
            fill="x", side="bottom"
        )

    def _build_analysis(self, frame):
        self.range_name = tk.StringVar(value="Last hour")
        self.last_stats = None
        self.last_alerts = []
        top = ttk.Frame(frame, padding=(8, 8, 8, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Range:").pack(side="left")
        box = ttk.Combobox(
            top,
            textvariable=self.range_name,
            values=list(RANGES),
            state="readonly",
            width=16,
        )
        box.pack(side="left", padx=(4, 0))
        box.bind("<<ComboboxSelected>>", lambda e: self.refresh_analysis())
        ttk.Button(top, text="Refresh", command=self.refresh_analysis).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(top, text="Save report", command=self.save_report).pack(side="right")

        body = ttk.Frame(frame, padding=(8, 0, 8, 8))
        body.pack(fill="both", expand=True)
        stats_box = ttk.LabelFrame(body, text="Summary", padding=8)
        stats_box.pack(side="left", fill="y")
        self.stats_frame = ttk.Frame(stats_box)
        self.stats_frame.pack(fill="both")

        chart_box = ttk.Frame(body)
        chart_box.pack(side="left", fill="both", expand=True, padx=(8, 0))
        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure

            self.figure = Figure(figsize=(6.4, 4.2), dpi=100)
            self.ax_dist = self.figure.add_subplot(211)
            self.ax_env = self.figure.add_subplot(212, sharex=self.ax_dist)
            self.ax_hum = self.ax_env.twinx()
            self.canvas = FigureCanvasTkAgg(self.figure, master=chart_box)
            self.canvas.get_tk_widget().pack(fill="both", expand=True)
        except ImportError:
            self.figure = None
            ttk.Label(
                chart_box,
                text="Install matplotlib to see graphs:\nsudo apt install python3-matplotlib",
                justify="center",
            ).pack(expand=True)

    def _bind_keys(self):
        self.bind("<Delete>", lambda e: self.delete_selected())
        self.bind("<Control-c>", lambda e: self.copy_selected())
        self.bind("<Control-e>", lambda e: self.edit_label())
        self.bind(
            "<Control-a>", lambda e: self.tree.selection_set(self.tree.get_children())
        )

    # -- data
    def _load_unit(self):
        try:
            self.unit.set(self.store.get_unit())
        except Exception:
            pass

    def refresh(self):
        try:
            self.rows = self.store.newest()
            total = self.store.count()
            self._draw()
            now = datetime.now().strftime("%I:%M:%S %p").lstrip("0")
            shown = len(self.rows)
            extra = f" (newest {shown} shown)" if total > shown else ""
            self.status.set(f"{total} readings saved{extra} · updated {now}")
            self._show_alerts(check_alerts(self.rows[0] if self.rows else None))
        except Exception as e:
            self.status.set(f"Database unavailable – retrying ({e})")
        self.after(REFRESH_MS, self.refresh)

    # -- alerts
    def _show_alerts(self, alerts):
        self.last_alerts = alerts
        if alerts:
            self.alert_text.set("⚠  " + "\n⚠  ".join(alerts))
            if not self.banner.winfo_ismapped():
                self.banner.pack(fill="x", before=self.tabs)
        elif self.banner.winfo_ismapped():
            self.banner.pack_forget()

    # -- analysis
    def _on_tab(self):
        if self.tabs.index("current") == 1:
            self.refresh_analysis()

    def _auto_analysis(self):
        if self.tabs.index("current") == 1:
            self.refresh_analysis()
        self.after(ANALYSIS_REFRESH_MS, self._auto_analysis)

    def refresh_analysis(self):
        span = RANGES[self.range_name.get()]
        since = (
            None
            if span is None
            else datetime.now(timezone.utc).replace(tzinfo=None) - span
        )
        try:
            rows = self.store.since(since)
        except Exception as e:
            self.status.set(f"Database unavailable – retrying ({e})")
            return
        unit = self.unit.get()
        self.last_stats = summarize(rows, unit)
        for w in self.stats_frame.winfo_children():
            w.destroy()
        if self.last_stats is None:
            ttk.Label(self.stats_frame, text="No readings in this range.").grid(
                row=0, column=0, sticky="w"
            )
        else:
            for i, (k, v) in enumerate(self.last_stats.items()):
                ttk.Label(self.stats_frame, text=k).grid(
                    row=i, column=0, sticky="w", pady=1
                )
                ttk.Label(
                    self.stats_frame, text=v, font=("TkDefaultFont", 10, "bold")
                ).grid(row=i, column=1, sticky="e", padx=(12, 0), pady=1)
        if len(rows) == ANALYSIS_MAX_ROWS:
            ttk.Label(
                self.stats_frame,
                text=f"(newest {ANALYSIS_MAX_ROWS:,} readings in range)",
                foreground="#666",
            ).grid(row=99, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._draw_chart(rows, unit)

    def _draw_chart(self, rows, unit):
        if self.figure is None:
            return
        for ax in (self.ax_dist, self.ax_env, self.ax_hum):
            ax.clear()
        if rows:
            step = max(1, len(rows) // PLOT_MAX_POINTS)
            pts = rows[::step]
            times = [to_local(r[0]).replace(tzinfo=None) for r in pts]
            scale = 25.4 if unit == "in" else 10.0
            gap = timedelta(seconds=PLOT_GAP_SECONDS * step)
            self.ax_dist.plot(
                *break_gaps(times, [r[1] / scale for r in pts], gap),
                color="#2563eb",
                linewidth=1.2,
            )
            tares = [r for r in rows if r[4]]
            if tares:
                self.ax_dist.scatter(
                    [to_local(r[0]).replace(tzinfo=None) for r in tares],
                    [r[1] / scale for r in tares],
                    color="#dc2626",
                    s=18,
                    zorder=3,
                    label="tare",
                )
                self.ax_dist.legend(loc="best", fontsize=8, frameon=False)
            self.ax_env.plot(
                *break_gaps(times, [float(r[2]) for r in pts], gap),
                color="#ea580c",
                linewidth=1.2,
                label="°C",
            )
            self.ax_hum.plot(
                *break_gaps(times, [float(r[3]) for r in pts], gap),
                color="#0d9488",
                linewidth=1.0,
                linestyle="--",
                label="%RH",
            )
            from matplotlib.dates import AutoDateLocator, ConciseDateFormatter

            loc = AutoDateLocator()
            self.ax_env.xaxis.set_major_locator(loc)
            self.ax_env.xaxis.set_major_formatter(ConciseDateFormatter(loc))
        self.ax_dist.set_ylabel(f"Distance ({unit})")
        self.ax_dist.set_title("Distance over time", fontsize=10, loc="left")
        self.ax_dist.grid(alpha=0.3)
        self.ax_dist.tick_params(labelbottom=False)
        self.ax_env.set_ylabel("Temp (°C)", color="#ea580c")
        self.ax_hum.yaxis.tick_right()
        self.ax_hum.yaxis.set_label_position("right")
        self.ax_hum.set_ylabel("Humidity (%RH)", color="#0d9488")
        self.ax_env.set_title("Temperature and humidity", fontsize=10, loc="left")
        self.ax_env.grid(alpha=0.3)
        self.figure.tight_layout()
        self.canvas.draw_idle()

    def save_report(self):
        self.refresh_analysis()
        default = f"report_{datetime.now():%Y%m%d_%H%M%S}.txt"
        path = filedialog.asksaveasfilename(
            title="Save report",
            defaultextension=".txt",
            initialfile=default,
            filetypes=[("Text report", "*.txt")],
        )
        if not path:
            return
        try:
            write_report(
                path,
                self.range_name.get(),
                self.unit.get(),
                self.last_stats,
                self.last_alerts,
            )
            msg = f"Report saved to {path}"
            if self.figure is not None:
                png = os.path.splitext(path)[0] + ".png"
                self.figure.savefig(png, dpi=150)
                msg += f" (graph: {png})"
            self.status.set(msg)
        except OSError as e:
            messagebox.showerror(
                "Report not saved", f"Could not write the report:\n{e}"
            )

    def _draw(self):
        unit = self.unit.get()
        key = (unit, tuple((r[0], r[7]) for r in self.rows))
        if key == self.shown_key:
            return
        selected = set(self.tree.selection())
        top = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        for r in self.rows:
            f = row_fields(r, unit)
            tags = []
            if f["clock"]:
                tags.append("unverified")
            if f["tare"]:
                tags.append("tare")
            iid = str(f["id"])
            self.tree.insert(
                "", "end", iid=iid, values=[f[c[0]] for c in COLUMNS], tags=tags
            )
            if iid in selected:
                self.tree.selection_add(iid)
        if top > 0:
            self.tree.yview_moveto(top)
        self.shown_key = key

    def selected_ids(self):
        return [int(i) for i in self.tree.selection()]

    # -- actions
    def change_unit(self):
        try:
            self.store.set_unit(self.unit.get())
        except Exception as e:
            messagebox.showerror(
                "Unit not saved",
                f"The unit changed on screen but could not be saved:\n{e}",
            )
        self._draw()
        if self.tabs.index("current") == 1:
            self.refresh_analysis()

    def edit_label(self):
        ids = self.selected_ids()
        if len(ids) != 1:
            messagebox.showinfo("Edit label", "Select one reading to label.")
            return
        rid = ids[0]
        current = next((r[7] or "" for r in self.rows if r[0] == rid), "")
        LabelDialog(self, rid, current, self._save_label)

    def _save_label(self, rid, text):
        try:
            self.store.set_label(rid, text.strip())
            self.shown_key = None
            self.refresh_now()
        except Exception as e:
            messagebox.showerror("Label not saved", f"Could not save the label:\n{e}")

    def delete_selected(self):
        ids = self.selected_ids()
        if not ids:
            messagebox.showinfo("Delete", "Select the readings to delete.")
            return
        noun = "reading" if len(ids) == 1 else "readings"
        if not messagebox.askyesno(
            "Delete readings",
            f"Delete {len(ids)} selected {noun}?\nThis cannot be undone.",
            icon="warning",
            default="no",
        ):
            return
        try:
            n = self.store.delete(ids)
            self.status.set(f"Deleted {n} {noun}.")
            self.shown_key = None
            self.refresh_now()
        except Exception as e:
            messagebox.showerror("Delete failed", f"Could not delete:\n{e}")

    def copy_selected(self):
        ids = set(self.selected_ids())
        if not ids:
            return
        unit = self.unit.get()
        lines = ["\t".join(["ID", "Date", "Time", "Value", "Unit", "Label"])]
        for r in self.rows:
            if r[0] in ids:
                f = row_fields(r, unit)
                lines.append(
                    "\t".join(
                        str(f[k])
                        for k in ("id", "date", "time", "value", "unit", "label")
                    )
                )
        self.clipboard_clear()
        self.clipboard_append("\n".join(lines))
        self.status.set(f"Copied {len(lines) - 1} rows to the clipboard.")

    def export(self, selected_only):
        try:
            if selected_only:
                ids = self.selected_ids()
                if not ids:
                    messagebox.showinfo(
                        "Export selected", "Select the readings to export."
                    )
                    return
                rows = self.store.by_ids(ids)
            else:
                rows = self.store.all_rows()
        except Exception as e:
            messagebox.showerror("Export failed", f"Could not read the database:\n{e}")
            return
        default = f"measurements_{datetime.now():%Y%m%d_%H%M%S}.csv"
        path = filedialog.asksaveasfilename(
            title="Export to CSV",
            defaultextension=".csv",
            initialfile=default,
            filetypes=[("CSV files", "*.csv")],
        )
        if not path:
            return
        try:
            write_csv(path, rows, self.unit.get())
            self.status.set(f"Exported {len(rows)} rows to {path}")
        except OSError as e:
            messagebox.showerror("Export failed", f"Could not write the file:\n{e}")

    def refresh_now(self):
        try:
            self.rows = self.store.newest()
            self._draw()
        except Exception:
            pass


def write_csv(path, rows, unit):
    """UTF-8 with BOM so Excel opens it correctly (NFR-27)."""
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["ID", "Date", "Time", "Value", "Unit", "Label"])
        for r in rows:
            f = row_fields(r, unit)
            w.writerow(
                [
                    f["id"],
                    f["date"],
                    f["time"],
                    f["value"],
                    f["unit"],
                    csv_safe(f["label"]),
                ]
            )


class LabelDialog(tk.Toplevel):
    """Small window for typing a label; blocks more than 40 characters (FR-17.2)."""

    def __init__(self, parent, rid, current, on_save):
        super().__init__(parent)
        self.title(f"Label for reading #{rid}")
        self.resizable(False, False)
        self.transient(parent)
        self.rid, self.on_save = rid, on_save
        self.text = tk.StringVar(value=current)
        self.msg = tk.StringVar()

        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both")
        ttk.Label(frm, text=f"Label (up to {LABEL_MAX} characters):").pack(anchor="w")
        entry = ttk.Entry(frm, textvariable=self.text, width=44)
        entry.pack(fill="x", pady=(4, 2))
        ttk.Label(frm, textvariable=self.msg, foreground="#b00020").pack(anchor="w")
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(6, 0))
        ttk.Button(btns, text="Save", command=self.save).pack(side="right")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(
            side="right", padx=(0, 6)
        )

        self.text.trace_add("write", self._check)
        self._check()
        entry.focus_set()
        entry.select_range(0, "end")
        self.bind("<Return>", lambda e: self.save())
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def _check(self, *_):
        n = len(self.text.get())
        self.msg.set(
            f"Label must be {LABEL_MAX} characters or fewer ({n} now)."
            if n > LABEL_MAX
            else f"{n}/{LABEL_MAX}"
        )

    def save(self):
        if len(self.text.get()) > LABEL_MAX:
            self.bell()
            return
        self.on_save(self.rid, self.text.get())
        self.destroy()


if __name__ == "__main__":
    App(Store()).mainloop()
