# station - APEx 2.0 main station HMI

**Stage: Station HMI Upgrade.** The operator application for the main station PC:
inventory, multi-part orders, receiving (OK / damaged / missing), quarantine and
discrepancies, a live map of the lab with the TurtleBot, the job state, a **read-only**
FlexBase / KUKA summary, and the operator controls (STOP, Reset, Resume). A REST API serves
the workstation laptop.

It is adapted from the old APEX station (`archive/old_agv/station_gui/`, see
[`docs/AUDIT.md`](../docs/AUDIT.md)): the database, inventory, orders, receiving, the
industrial dark theme, widgets, Qt threading bridge, logs page and REST security are carried
over; the vehicle link, the phone-QR loading flow and the Modbus/PLC servers are replaced by
the job link to the ROS 2 orchestrator.

> **The FlexBase has its own HMI: Ignition.** This station never controls the cell, the KUKA
> or any safety function. It shows a small read-only mirror of the PLC's status tags, and the
> only things it can ask for are jobs and operator decisions - through the orchestrator, which
> asks the PLC, which decides.

![Dashboard](../docs/img/station_1_dashboard.png)

---

## 1. Run it

### Any computer - built-in simulation (no ROS)

```bash
cd apex-2.0
python -m pip install -r station/requirements.txt
cd station
python -m apex_station.app                       # Windows: py -m apex_station.app
```

The default `config/station.yaml` uses the **built-in simulation**: the real job state
machine, the real cell simulator (same PLC tags, handshake and fault codes as the FlexBase)
and a simulated TurtleBot run inside the station process, 4x faster than real time. Demo
parts are loaded into an empty database. Everything is labelled **SIMULATION** /
**SIMULATED SAFETY**. The *Robot & Cell* page has a simulation panel to inject cell faults
(lost part, failed pick, no PLC ack, robot not detected) and to block a corridor.

Useful options: `--db /tmp/test.db` (throw-away database), `--no-rest`, `--time-scale 10`,
`--ui classic` (the previous sidebar window; `ui.style` in `station.yaml`, default `hmi`).

### Testing the restyled HMI (no robot, no ROS)

```bash
cd apex-2.0/station
python -m apex_station.app --db /tmp/hmi.db --no-rest --time-scale 8
```

1. **Order / Receive → Order**: pick a station, click **Add** on two or three parts (or double-click a card),
   adjust the steppers, press **Send order** (Ctrl+Enter). Send two or three orders to different stations.
2. **Home**: the robot leaves the dock, loads at the drop-off and drives; the queue shows each order with
   an approximate wait (`≈`), the status panel the robot's state, battery, speed and job.
3. **Testing → Robot & cell → simulation panel**: tick *barrier top* while the robot drives to Station 2 -
   Home shows the top path dashed red with "Blocked · static object", the obstacle, a red ring and the
   banner "Top path blocked by a static object - rerouting via the bottom path" (*History* lists all
   reroutes; the banner clears when the blockage expires).
4. With `link.receipt_mode: station` (or a fault injected), the amber / red **needs you** strip above the
   status offers the action (Receive, Reset fault, Resume, send / cancel a shortfall).
   **Receive** opens *Order / Receive → Receive*: set Damaged / Missing per line (OK follows), press
   **Part Received** - the robot leaves; damaged parts go to the return bin, missing ones become a
   discrepancy. *History* shows the order with its lines, discrepancies and timeline; *Reorder* refills the
   cart.
5. Click **Operator** in the top bar, enter the admin PIN (`hmi.admin_pin`, default `2580` - change it):
   part cards get a pencil to change the part's icon and category.
6. Resize the window to a laptop size (1366 × 768): the right column hides the connections block (they
   are in the top bar) and scrolls.

Design mock-up of all three tabs with sample data (no simulation): `QT_QPA_PLATFORM=offscreen python
tools/mockup.py [out_dir]`.

### With ROS 2 (Gazebo or the real robot)

```bash
# terminal 1 (Ubuntu 24.04 + Jazzy, see docs/SIMULATION.md)
ros2 launch apex_bringup demo.launch.py scenario:=full gazebo:=true   # or sim.launch.py + apex.launch.py
# terminal 2
source ~/apex-2.0/ros2_ws/install/setup.bash
cd ~/apex-2.0/station
python3 -m apex_station.app --link ros
```

In ROS mode the station is a client of `apex_orchestrator` (services `/apex/submit_job`,
`/apex/confirm_receipt`, `/apex/confirm_return`, `/apex/resolve_shortfall`, `/apex/operator`;
topics `/apex/job_status`, `/apex/job_events`) and reads the cell summary from
`apex_plc_bridge` (`/apex/cell_status`, `/apex/arm_status`). It never opens a PLC connection.
Do not run the demo client and the station GUI against the same orchestrator at the same
time - both would answer receipts.

### Live lidar + camera from the real TurtleBot (Sensors page)

```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=0 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
. ~/apex-venv/bin/activate                     # venv made with --system-site-packages (sees rclpy)
cd ~/APEx-2.0/station
python -m apex_station.app --sensors ros       # works with the built-in simulation link too
```

The camera is subscribed only while the Sensors page is open (raw images are heavy on Wi-Fi).
The laptop must be on the lab router with the robot on Wi-Fi - see
[`docs/TURTLEBOT_NETWORK.md`](../docs/TURTLEBOT_NETWORK.md) for setup, the time sync and
troubleshooting. The sensor feed is independent of the job link and needs no orchestrator.

---

### Room 101 (default site)

The built-in simulation and the live map use the **Room 101 route layout** (team drawing,
2026-11-29): destinations **Station 1, 2, 3**, the drop-off (gravity chute) and the dock, on the
team's real map ([`docs/ROUTE_LAYOUT.md`](../docs/ROUTE_LAYOUT.md)). `link.sim_site: lab` in
`config/station.yaml` brings back the original lab.yaml loop (stations A / B).

* **Auto receipt:** there are no laptops at the stations yet, so the robot waits 15 s in the station
  zone and the parts are booked as delivered OK (`receipt_mode: auto` in `job_timeouts.yaml`; the
  order log says "auto receipt"). The Receiving page still works when the mode is `station`.
* **Robot & Cell map:** the real map, main path (blocked edges red), zones, FlexBase keepout, robot,
  route. Simulation panel: test obstacles from `scenarios.yaml` and a "charger broken" switch.

## 2. Window and pages

**Restyled HMI (default, Station HMI Upgrade - in progress).** ISA-101 style: calm near-black / navy
surfaces, colour only for status (green OK, amber warning, red alarm, grey offline) and electric blue for
primary actions, the robot and its path. All colours, sizes and fonts are tokens in
`apex_station/ui/hmi/tokens.py`. A fixed **top bar** shows Robot, PLC, KUKA and Network status,
SIMULATION / REAL ROBOT, the active-alarm count (click for the list), the user, the clock and the software
**STOP** (F12, not an E-stop). Three tabs (Ctrl+1..3):

| Tab | State | What it shows |
|---|---|---|
| **Home** | **new, live** | Vector map of Room 101 (CAD walls, faint furniture from the scan, FlexBase keepout, zones in their colours, route graph), robot with heading and its remaining path, blocked edges with the reason, test obstacles labelled (simulation: static / person; real robot: "not classified" until vision runs), reroute banner + history, pan / zoom / fit and layer toggles. Right: **needs you** strip, status (state, battery, dock, speed, job, connections, delivered today, quarantine, alarms), **order queue** (delivering now, next, later) with approximate waits |
| **Order / Receive** | **new, live** | **Order**: searchable parts grid (Ctrl+F) with drawn icons, categories, stock bar (low / out of stock / manual pick), quantity steppers; cart with destination chips (defaults to `hmi.default_destination`, else the station used last here), PLC limits (`station.max_lines_per_order` lines, `max_units_per_order` parts per trip - Send is blocked over them), priority, requester (remembered), note; recent orders with **Reorder**. **Receive** (count on the tab): deliveries (robot here / waiting / on the way), OK = loaded − damaged − missing per line, **Part Received** (Ctrl+Enter; sent in the background - in ROS mode it is a service call). **History**: search, filters (open / closed / cancelled / discrepancies), lines, discrepancies, job timeline in plain words, Approve / Cancel / Reorder. **Inventory** and **Quarantine**: the existing pages |
| *(admin)* | **new** | The user chip asks for the admin PIN (`hmi.admin_pin` in station.yaml; an accident lock, not security). Admin: change a part's icon and category (stored in `parts.icon` / `parts.category`; empty = guessed from the part number); station editing follows |
| **Testing** | existing pages for now | Robot & cell (with the simulation panel), Sensors, Drive & Map, Logs; Nav2 test controls, scenarios and mock cell come with station editing |

**Wait estimate** (`ui/hmi/wait_estimate.py`, shown as `≈`): route length along the route graph ÷ robot
speed (measured while moving, else `hmi.wait.speed_mps`) + `load_s_per_part` × parts still to load +
`station_dwell_s` at each station; each later order adds station → drop-off, loading and drop-off →
station. Once three orders have closed, the median measured / modelled drop-off → station time (clamped
0.5-2) scales the driving terms.

**Classic window** (`--ui classic`) - the previous sidebar window with these pages:

| Page | What it is for |
|---|---|
| **Dashboard** | KPIs (open orders, robot step + battery, cell mode, open discrepancies), live lab map, **Action required** (everything the job is waiting on a person for, with the buttons), activity feed, low stock |
| **Orders** | *New order*: pick parts (only parts with a PLC part code - i.e. stored in the FlexBase), quantities, destination, priority; stock is reserved at once. *Orders & jobs*: every order with status, job id, lines (ordered / not loaded / OK / damaged / missing) and the full job timeline from the orchestrator; approve / cancel |
| **Receiving** | The worker's condition report at the station: OK + damaged + missing must equal what was **loaded** for each line. Confirming sends the receipt to the orchestrator (the robot may leave) and then books it. A second confirmation asks that hands are out of the bin (RA-10) |
| **Robot & Cell** | Live map, job step with chute count, queue and fault text, **STOP / Reset / Resume**, TurtleBot battery / dock / pose, **return-tray state + Tray flat button**, the read-only FlexBase + KUKA summary, simulation panel (built-in simulation only: cell faults, tray jam, corridor barriers) |
| **Drive & Map** | Manual driving of the real TurtleBot with **W A S D** (hold to drive, release = stop; off until *Driving enabled*; blocked while a job runs) and **SLAM mapping**: Start mapping (slam_toolbox on this computer), live map with the robot's pose, Save map (`~/apex_maps/<name>.yaml/.pgm`), Stop mapping. Camera and lidar alongside. See `docs/TURTLEBOT_NETWORK.md` |
| **Sensors** | Read-only live view of the real TurtleBot (`--sensors ros`): OAK-D RGB preview and a top-down lidar plot (front up, range rings), with rate, age, **clock offset** (flags a wrong robot clock), point count and nearest obstacle. **Start lidar / Start camera** buttons (the robot stops both on the dock); nothing here moves the robot |
| **Inventory** | Parts master data: slot, **PLC part code** (selects the KRL pick program; 0 = not in the cell), on hand, quarantine, reorder threshold; add / edit / audited stock adjustment / delete; CSV import & export (columns include `category` and `icon` for the restyled parts grid) |
| **Quarantine** | Discrepancies - *Damaged*, *Missing* (at delivery), *NotLoaded* (chute short count), *ReturnMismatch* - resolved with a note; not-loaded / missing parts that turn up can be restocked. Quarantine stock (damaged units, never restocked) with disposal |
| **Logs** | Audit log (who, from where - `gui`, `rest:<ip>`, `orchestrator`), job events, live application log |

Screenshots: `docs/img/station_*.png` (regenerate with `QT_QPA_PLATFORM=offscreen python station/tools/screenshots.py`).

---

## 3. How an order flows

```
Pending ─approve─► Approved ─submit─► Queued ─plc_ack─► Loading ─load_complete / shortfall send─► InTransit
   │                  │                  │                 │                                         │
   └──────────────────┴──── cancel ──────┴─────────────────┘                     robot at station ──► Delivered
                                                                                  receipt confirmed ──► Closed
```

StationCore is the **only writer** of the database. It hands approved orders to the
orchestrator (`JobLink.submit`) and books every orchestrator event (`docs/JOB_STATE_MACHINE.md`
section 5):

| Event | Booking |
|---|---|
| order created | stock **reserved** |
| `plc_ack` | order → Loading |
| `load_shortfall` | not-loaded count per line recorded; **Action required: send or cancel** |
| `load_complete` / operator *send* | order → InTransit; not-loaded units → *NotLoaded* discrepancies |
| robot waiting for the receipt (`AWAIT_RECEIPT`) | order → Delivered; **Action required: receipt** |
| receipt | damaged → *Damaged* (return pending), missing → *Missing*; order → Closed |
| `return_dumped` - the robot's tray tilted the damaged parts into the return bin | damaged units → **quarantine** automatically ("count not verified"). With `return_mode: manual` instead: **Action required: count the return bin**, shortfall → *ReturnMismatch* |
| tray fault (`TRAY_NOT_FLAT`, `TILT_FAILED`, ...) | **Action required: Tray flat**, then Reset, then Resume |
| cancel before loading | reservation released |
| cancel at a shortfall | counted units back to stock, uncounted → *NotLoaded* |
| `fault` | error toast, order shows the fault; **Action required: Reset**, then **Resume** |

People's decisions go to the orchestrator **first** and are booked only when it accepted them,
so the database never says something the robot did not do.

---

## 4. Safety notes

* **STOP is a software stop**, not an emergency stop. It faults the job: the orchestrator
  cancels navigation and tells the PLC (`Job_Fault_Station`). Anyone at risk → the hardware
  E-stop. (Header button, Robot & Cell page, key **F12**.)
* **Reset never restarts motion.** Resume is a separate, deliberate action.
* The cell panel is a **mirror**: values come from `APEX_ToStation` through apex_plc_bridge.
  There is no button, REST endpoint or code path here that writes a PLC tag, a safety value,
  a KUKA mode or an override (a test checks the REST routes).
* In the built-in simulation, `Safety_Simulated` is always true and the page says so in a
  yellow banner. Never take a simulated "Safety OK" for the real thing.
* Risk-assessment items: RA-10 (hands in the bin), RA-17 (two HMIs), RA-19 (software STOP
  mistaken for an E-stop) in [`docs/RISK_ASSESSMENT_POINTS.md`](../docs/RISK_ASSESSMENT_POINTS.md).

---

## 5. REST API (workstation laptop)

FastAPI on `rest.host:rest.port` (default `0.0.0.0:8000`), Swagger UI at `/docs`.
Every endpoint except `/api/health` needs the header `X-API-Key` (`rest.api_key` in
`station.yaml` - **change it**); `rest.allowed_ips` restricts source addresses; every call is
logged with the source IP and every change is audited as `rest:<ip>`.

| Method + path | Purpose |
|---|---|
| `GET /api/health` | liveness (no key) |
| `GET /api/status` | job, robot, read-only cell / KUKA summary |
| `GET /api/kpis`, `GET /api/destinations`, `GET /api/job-events?order_id=` | overview |
| `GET /api/parts`, `GET /api/parts/{part_number}` | inventory |
| `GET/POST /api/orders`, `GET /api/orders/{id}` | list / create / read orders |
| `POST /api/orders/{id}/approve`, `/cancel` | order actions |
| `POST /api/orders/{id}/receive` | receipt `{"lines": [{"line_id", "ok", "damaged", "missing", "notes"}], "receiver"}` |
| `POST /api/orders/{id}/return` | return-bin count `{"count": n}` (only with `return_mode: manual`) |
| `POST /api/orders/{id}/shortfall` | `{"action": "send" \| "cancel"}` |
| `GET /api/discrepancies`, `GET /api/discrepancies.csv`, `POST /api/discrepancies/{id}/resolve` | discrepancies |
| `POST /api/operator/{stop\|reset\|resume\|tray_home}` | operator controls |

Example:

```bash
curl -H "X-API-Key: change-me-apex-2" http://station:8000/api/status
curl -H "X-API-Key: change-me-apex-2" -H "Content-Type: application/json" -X POST http://station:8000/api/orders \
     -d '{"requester":"bench 2","destination":"Station B","lines":[{"part_number":"NUT-M8","quantity":4}]}'
```

---

## 6. Configuration (`config/station.yaml`)

| Key | Meaning |
|---|---|
| `station.db_path` | SQLite file (git-ignored `station/data/`) |
| `station.operator` | default name in the audit log |
| `station.auto_approve` | new orders go straight to the job queue |
| `station.seed_demo_data` | load demo parts into an empty database |
| `station.max_lines_per_order` | = PLC array size in `plc_tags.yaml` (10) |
| `station.max_units_per_order` | parts per trip `[TBD]` - bin size / 9 kg payload (Q-S4) |
| `destinations` | display name → pose name in `lab.yaml` |
| `link.mode` | `sim` (built-in simulation) or `ros` |
| `link.sim_time_scale`, `link.ros_timeout_s` | simulation speed, service timeout |
| `sensors.mode` | `"off"` (default) or `"ros"` - live lidar + camera on the Sensors page; quote `"off"` (plain `off` is a YAML boolean) |
| `sensors.scan_topic`, `sensors.image_topic` | `/scan`, `/oakd/rgb/preview/image_raw` |
| `sensors.lidar_start_service`, `sensors.camera_start_service` | `/start_motor` (Empty), `/oakd/start_camera` (Trigger) |
| `sensors.base_frame`, `sensors.lidar_yaw_deg` | robot frame and lidar mount yaw used until `/tf_static` arrives (TurtleBot 4: 90) |
| `rest.*` | enabled, host, port, api_key, allowed_ips |
| `logging.*` | log folder (rotating `station.log`) and level |

---

## 7. Code layout

```
station/
├── apex_station/
│   ├── app.py               entry point (python -m apex_station.app)
│   ├── config.py            station.yaml loader
│   ├── paths.py             makes ros2_ws/src/apex_* importable without ROS
│   ├── core/
│   │   ├── database.py      SQLite schema (parts, orders, lines, discrepancies, audit, job events)
│   │   ├── inventory.py     parts, part codes, quarantine, CSV
│   │   ├── orders.py        order lifecycle + inventory booking rules
│   │   ├── station.py       StationCore: business API, job submission, event booking
│   │   ├── states.py        OrderStatus, PartStatus, DiscrepancyKind
│   │   └── events.py        thread-safe event bus
│   ├── links/
│   │   ├── base.py          JobLink interface + status schema
│   │   ├── local_link.py    built-in simulation (job machine + cell model + kinematic robot)
│   │   └── ros_link.py      ROS 2 client of apex_orchestrator / apex_plc_bridge
│   ├── sensors/
│   │   ├── feed.py          sensor frames, scan geometry, rate meter, "off" + sample feeds (no Qt, no ROS)
│   │   ├── ros_feed.py      ROS 2 node: /scan, camera, /map + pose, /cmd_vel (own rclpy context and thread)
│   │   └── mapping.py       start / stop slam_toolbox, save the map (map_saver_cli)
│   ├── net/rest_api.py      FastAPI for the workstation laptop
│   └── ui/                  theme, widgets, bridge, map_view, actions, main_window, pages/*
│       └── hmi/             restyled HMI: tokens (theme), icons (drawn line icons), components,
│                            map_geometry + map_canvas (vector map), topbar, toast, home (+ home_controller,
│                            live_model, wait_estimate), order_receive (+ order_controller, part_style),
│                            admin (PIN), testing (mock-up views), window
├── config/station.yaml
├── tests/                   pytest: flow, REST, GUI (offscreen), ROS link (rclpy stand-in)
└── tools/
    ├── screenshots.py       renders docs/img/station_*.png
    ├── mockup.py            renders the restyled HMI design mock-up (sample data)
    └── teleop_wasd.py       drive the real TurtleBot from the laptop keyboard (W A S D) - see
                             docs/TURTLEBOT_NETWORK.md, "Driving with the keyboard"
```

## 8. Tests

```bash
python -m pytest station/tests -q        # 69 tests, ~20 s; GUI tests run offscreen
```

* `test_station_flow.py` - full order, receipt rules, damaged return to quarantine, shortfall
  send / cancel, cancel rules, fault Reset → Resume, operator STOP, validation, reroute.
* `test_rest_api.py` - API key, IP allow-list, full order over HTTP, no PLC/safety endpoints.
* `test_gui.py` - every page builds; receiving page closes an order; Robot & Cell shows a fault.
* `test_hmi_home.py` - restyled HMI: wait estimates (queue position, loading, time scale, history factor),
  route / reroute wording, alarms from the snapshot, map regression (robot at 90° blanked the map), the
  live window following a delivery that reroutes round a blocked top path, top bar.
* `test_hmi_order.py` - restyled HMI Order / Receive: an old database gains `category` / `icon` (data kept),
  icon guess and validation, admin PIN; the cart follows stock and the PLC limits; sending stores station,
  requester, note and lines and reserves stock; Reorder; search and categories; **Part Received** books
  OK / damaged / missing and the discrepancies (damaged + missing can never exceed what was loaded), the
  history filter and timeline; cancel returns stock; icon editing needs admin.
* `test_sensors.py` - scan geometry and lidar mount yaw, rate meter, config modes; the Sensors
  page with sample data (live values, wrong-clock warning, no-feed notice, start buttons).
* `test_drive.py` - keys -> velocity, the deadman gate, map rendering and zoom, mapping commands;
  the Drive & Map page drives only when enabled, stops on release / Space / focus loss / hide.
* `test_teleop_wasd.py` - keyboard teleop: key directions, hold-to-drive stop, space/Esc, speed limits.
* `test_ros_link.py` - the station's ROS link against the **real** orchestrator and PLC-bridge
  nodes (rclpy stand-in from `ros2_ws/tests/ros_fakes.py`, real cell simulator over TCP).

## 9. Needs testing with ROS / hardware

* `RosJobLink` against a real ROS 2 graph (only tested with the rclpy stand-in so far).
* `RosSensorFeed` (Sensors page) was verified with the real TurtleBot on 2026-11-18: camera
  10.0 fps, lidar 7.6 Hz, clock offsets under 0.1 s, 0% ping loss while streaming. The Start
  buttons have only been exercised against the sample feed and the robot's services by CLI.
* The station GUI next to Gazebo (`--link ros`) for demos (a)-(c).
* Touch-screen use at the station PC (button sizes), and the workstation laptop over the lab
  network with `rest.allowed_ips` set.
