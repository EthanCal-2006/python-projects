# Advanced Front-End Development with Raspberry Pi and Python – code

Ethan Calhoun · SWE-310 honors addendum · December 2026

Two Tkinter front ends for the Digital Tape Measure. Both read the MariaDB
database that the C program (`tape_measure`) fills with sensor readings.

| File | What it shows |
|---|---|
| `live_reading.py` | The simple example (about 70 lines): newest distance, temperature and humidity, refreshed every second with `after()`, and a button that switches cm/in. |
| `tm_gui.py` | The full application: History tab (table, labels, delete, copy, CSV export), Analysis tab (statistics and embedded matplotlib graphs, saved reports) and a live alert banner. |

## Setup on Raspberry Pi OS (Debian 13, 64-bit)

```bash
sudo apt update
sudo apt install -y python3-tk python3-matplotlib python3-pil.imagetk mariadb-server libmariadb-dev
python3 -m venv --system-site-packages ~/tm
source ~/tm/bin/activate
pip install mariadb
```

The database and the `tm_gui` account are created by `db/setup.sql` in the
team repository (github.com/Ethan-Cal2006GCU/team-software).

## Run

```bash
export TM_GUI_PASSWORD='your-tm_gui-password'
python3 live_reading.py          # simple example
python3 -m tm_gui                # full application (run from this folder)
```

Optional settings: `TM_DB_NAME` (default `measurement_data`), `TM_GUI_USER`
(default `tm_gui`), `TM_DB_HOST` (default `localhost`, tm_gui.py only).
