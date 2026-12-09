"""Simple front-end example: a live reading window for the Digital Tape Measure.

Shows the newest distance, temperature and humidity from the MariaDB database
and refreshes once a second. A button switches between centimeters and inches.

Run on the Raspberry Pi (MariaDB running, tape_measure saving readings):
    export TM_GUI_PASSWORD='...'
    python3 live_reading.py
"""
import os
import tkinter as tk

import mariadb

REFRESH_MS = 1000  # how often to read the newest row


def newest_reading(conn):
    cur = conn.cursor()
    cur.execute(
        "SELECT distance_mm, temperature_c, humidity_pct "
        "FROM measurements ORDER BY id DESC LIMIT 1"
    )
    return cur.fetchone()


class LiveReading(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Live reading")
        self.conn = mariadb.connect(
            user=os.environ.get("TM_GUI_USER", "tm_gui"),
            password=os.environ["TM_GUI_PASSWORD"],
            database=os.environ.get("TM_DB_NAME", "measurement_data"),
            autocommit=True,
        )
        self.unit = "cm"

        self.distance = tk.Label(self, font=("DejaVu Sans", 48, "bold"))
        self.climate = tk.Label(self, font=("DejaVu Sans", 16))
        self.toggle = tk.Button(self, text="Show inches", command=self.switch_unit)
        self.distance.pack(padx=30, pady=(20, 4))
        self.climate.pack(pady=4)
        self.toggle.pack(pady=(8, 20))

        self.refresh()

    def switch_unit(self):
        self.unit = "in" if self.unit == "cm" else "cm"
        self.toggle.config(text="Show centimeters" if self.unit == "in" else "Show inches")
        self.refresh(reschedule=False)

    def refresh(self, reschedule=True):
        row = newest_reading(self.conn)
        if row:
            mm, temp_c, humidity = row
            value = mm / 25.4 if self.unit == "in" else mm / 10
            self.distance.config(text=f"{value:.1f} {self.unit}")
            self.climate.config(text=f"{float(temp_c):.1f} °C   {float(humidity):.0f} %RH")
        else:
            self.distance.config(text="No readings yet")
        if reschedule:
            # after() schedules the next refresh without blocking the window
            self.after(REFRESH_MS, self.refresh)


if __name__ == "__main__":
    LiveReading().mainloop()
