# APEx 2.0 — Autonomous Parts Expediter

**KUKA KR 6 R900-2 + Automation NTH FlexBase + TurtleBot 4**

APEx is the ENGR 4580 Senior Design I project in Mechatronics Engineering at Middle Tennessee State University. The intended system takes an operator's order, parks a TurtleBot 4 Standard at the guarded FLEXBASE, verifies the receiving pose and uses a KUKA arm to release a bagged part onto a gravity chute. A funnel guides the part onto the fixed receiving platform. At the delivery station the worker records each line as OK, damaged or missing. A separate hinged plate carries damaged parts to the disposal bin. The robot may resume work or return to charge once unloading and the plate's home position are confirmed.

**December 6 status.** The preliminary FLEXBASE layout is complete in CAD. Sprint 2 produced printed interface prototypes. The HMI, simulated cell and return controller have software evidence, and the team ran jobs on the physical TurtleBot with a simulated cell. Physical KUKA loading, automatic dumping and charging repeatability remain open. [Mechanical evidence](hardware/mechanical/README.md) · [Return controls](docs/TRANSFER_AND_RETURN.md) · [Physical runs](docs/ROBOT_TEST_PLAN.md)

**TurtleBot integration checklist:** [`docs/TURTLEBOT_STATUS.md`](docs/TURTLEBOT_STATUS.md).
**Room 101 - main path, three stations, routing, 20 cm stop, rerouting:** [`docs/ROUTE_LAYOUT.md`](docs/ROUTE_LAYOUT.md) -
the team's drawing turned into a route graph + zones (checkpoint 1 approved); the robot now routes on it to
**Station 1 / 2 / 3**, waits 15 s in the zone, docks and checks it is charging; eight scenarios pass headless (incl. damaged parts back to the drop-off)
(animations in [`docs/sim/`](docs/sim/)) and **in Gazebo + Nav2** (2026-11-30, [`docs/sim/gazebo/`](docs/sim/gazebo/)).
**Physical runs on December 1 and 2:** [test plan and results](docs/ROBOT_TEST_PLAN.md).
**Picking the project up again?** Start with [`docs/DEV_NOTES.md`](docs/DEV_NOTES.md) - working
rules, safety rules, where everything is, how to check a change, current state and open items.

> **Status (2026-11-27): Station HMI Upgrade built, awaiting checkpoint review; Learning-Based
> Navigation in progress (training environment built); the lab model now sits in the real
> Room 101 (walls from the building's CAD plan, first real map recorded).**
> The station HMI is in [`station/`](station/README.md) - it runs on any computer with a
> built-in simulation, or as a ROS 2 client of the orchestrator. The ROS 2 workspace, the
> Gazebo model of the lab, the simulated FlexBase cell, the PLC bridge and the orchestrator
> are in [`ros2_ws/`](ros2_ws/README.md). All tests and headless demos pass; the Gazebo + Nav2
> demos are ready to run on Ubuntu 24.04 + ROS 2 Jazzy ([`docs/SIMULATION.md`](docs/SIMULATION.md)).
>
> Stages ([roadmap](docs/ROADMAP.md)): Audit & Architecture ✅ → Simulation Bring-up ✅ →
> **Station HMI Upgrade** ✅ → Learning-Based Navigation → Integration Documentation.

**Mechanical development (2026-12-04).** The team rebuilt the optimized chute in native SolidWorks, demonstrated motion in the local KUKA assembly and photographed the installed FLEXBASE. [KUKA references](hardware/mechanical/REFERENCES/KUKA/) · [FLEXBASE references](hardware/mechanical/REFERENCES/FLEXBASE/)

The team has archived the SolidWorks platform assembly and parts, print meshes, Bambu Studio plates, and original sketches. The selected transfer design uses one 165 mm chute section. The December 6 layout places the arm, chute, funnel and clip. Physical transfer testing remains open. [Explore the mechanical design](#32-mechanical-system-design)

![Station HMI dashboard](docs/img/station_1_dashboard.png)

**Team decisions so far:** KUKA drops parts into a gravity chute + funnel onto the
TurtleBot (no conveyor) · damaged parts return on a motorised tilting tray into a
bin by the FlexBase · Ignition is the FlexBase HMI · RL navigation
policy approved · the lab is modelled in Gazebo for the TurtleBot · no work over
spring break. Full list: [`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md#answered).

APEx 2.0 replaces the team's earlier custom AGV (Raspberry Pi 5 + Arduino +
RPLIDAR + Pi camera). That design, with its full git history, is preserved in
[`archive/old_agv/`](archive/) and was audited module by module in
[`docs/AUDIT.md`](docs/AUDIT.md). **Its requirements are void**; only ideas
that still fit (the inventory GUI, multi-part ordering, damaged/missing
receiving, and the network command interface) are carried over.

---

## Contents

1. [How a delivery works](#1-how-a-delivery-works)
2. [System architecture](#2-system-architecture)
3. [Hardware](#3-hardware)
   - [3.1 Physical hardware and equipment](#31-physical-hardware-and-equipment)
   - [3.2 Mechanical system design](#32-mechanical-system-design)
   - [3.3 SolidWorks CAD design](#33-solidworks-cad-design)
   - [3.4 Additive manufacturing and print optimization](#34-additive-manufacturing-and-print-optimization)
   - [3.5 Engineering sketches and measurements](#35-engineering-sketches-and-measurements)
   - [3.6 Mechanical development status](#36-mechanical-development-status)
4. [Safety principles](#4-safety-principles)
5. [Lab layout](#5-lab-layout)
6. [Networking](#6-networking)
7. [Repository layout](#7-repository-layout)
8. [Getting started](#8-getting-started) - including [mapping the lab](#mapping-the-lab-with-the-real-turtlebot)
9. [Documents](#9-documents)
10. [Open questions and decisions](#10-open-questions-and-decisions)

---

## 1. How a delivery works

```mermaid
sequenceDiagram
    participant U as User (station GUI / laptop)
    participant S as Station PC<br/>(StationCore + orchestrator)
    participant P as GuardLogix PLC
    participant K as KR C4 + KR 6 arm
    participant X as Gravity chute + funnel
    participant T as TurtleBot 4
    U->>S: order (multi-part)
    S->>S: check + reserve stock, create job
    S->>P: Job_Request (part list)
    P-->>S: Job_Ack
    S->>T: undock, drive to transfer pose (outside the guarding)
    T-->>S: tray parked under the funnel
    S->>P: AGV_AtTransfer
    P-->>S: AGV_InPosition_Confirmed + Cell_ReadyForAGV
    S->>P: Load_Request
    loop each part
        P->>K: select + start KRL pick program (AUT EXT)
        K->>X: drop the part into the chute inlet (inside the guarding)
        X-->>P: part slides down, the funnel puts it on the tray, photoeye counts it
    end
    P-->>S: Load_Complete (Chute_PartCount)
    S->>T: drive to station A or B (shorter clear direction, reroute if blocked)
    U->>S: receipt: OK / damaged / missing per line
    alt damaged parts on the tray
        S->>T: drive beside the return bin by the FlexBase
        S->>T: tilt the tray (robot still) - parts slide into the bin, tray back flat
    end
    S->>S: book inventory (damaged → quarantine, missing → discrepancy)
    S->>T: next job, or dock if the queue is empty / battery low
```

The full state machine, with a timeout and a fault for every step, is in
[`docs/JOB_STATE_MACHINE.md`](docs/JOB_STATE_MACHINE.md).

## 2. System architecture

| Component | Runs on | Role |
|---|---|---|
| **Station GUI** (PySide6) + **StationCore** (SQLite) + **REST API** | Station PC | Inventory, multi-part orders, receiving, quarantine, job queue, robot status and a compact read-only cell summary; REST for the workstation laptop. Adapted from the old design. |
| **Ignition HMI** | Ignition gateway (lab network) | Operator HMI for the **FlexBase cell**: cell mode, chute count, KUKA status, alarms, read-only safety status. Same handshake tags as the station software. |
| **`apex_orchestrator`** (ROS 2) | Station PC | Turns orders into jobs, runs the job state machine, loop routing, timeouts and faults. Talks to Nav2 on the robot and to the PLC bridge. |
| **`apex_plc_bridge`** (ROS 2, `pycomm3`) | Station PC | EtherNet/IP tag reads and **allow-listed non-safety writes** to the GuardLogix. Never touches safety tags. |
| **Compact GuardLogix 5380** | FlexBase | Owns the cell: part count, robot-in-position check, KUKA program selection (AUT EXT over EtherNet/IP I/O), and in its **safety task** the PLd circuit and the KUKA safety interface (CIP Safety or X11). |
| **KR C4 compact + KR 6 R900-2** | FlexBase | Runs KRL pick programs started by the PLC. **Our Python code never commands the arm.** |
| **TurtleBot 4** | Mobile | Nav2 on a map of the lab (first generated from the Gazebo model, later a SLAM map), named poses from YAML, docking, battery reporting. Carries the tray with the **tilt motor** (`apex_tilt` node on the robot). An RL navigation policy is planned (Learning-Based Navigation stage). |
| **`apex_cell_sim`** | Station PC (simulation) | Imitates the PLC + KUKA + chute handshake with the **same tag names and timing**, so moving to hardware is a config change. |

Diagram and details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## 3. Hardware

### 3.1 Physical hardware and equipment

| Item | Key facts | Source |
|---|---|---|
| **KUKA KR 6 R900-2** | 6 axes, 901 mm reach, 6 kg rated payload, up to 6.7 kg only for a verified load case, ±0.02 mm repeatability, 208 × 208 mm footprint, ~55 kg. Physical nameplate confirmation pending. | [Model-specific KUKA data](hardware/mechanical/REFERENCES/KUKA/TECHNICAL_DATA.md) |
| **KR C4 compact** | Operating modes T1 (≤ 250 mm/s), T2, AUT, **AUT EXT** (PLC control). Safety via **X11** (discrete, dual-channel) **or** **X66** Ethernet safety (CIP Safety / PROFIsafe), never both. X66 = KLI to the plant network; X69 = KSI for the WorkVisual laptop. | KUKA KR C4 compact specification V10 |
| **Automation NTH FLEXBASE** (larger configuration likely) | Catalog envelope approximately 1830 × 1020 mm, maximum height approximately 2290 mm. Confirm the installed variant against drawings. Compact GuardLogix 5380, 1734 POINT I/O, PLd safety circuit, managed Ethernet switch, IFM IO-Link master, SMC EtherNet/IP valve bank, 3-segment stack light, Quickdraw conveyor option. The survey shows upper and lower conveyors and an end elevator. | [FLEXBASE survey and data](hardware/mechanical/REFERENCES/FLEXBASE/TECHNICAL_DATA.md) |
| **TurtleBot 4 (standard)** | Create® 3 base, Raspberry Pi 4B, RPLIDAR A1M8, OAK-D Pro, display. 342 × 339 × 351 mm, 3.9 kg, **max payload 9 kg**, 0.31 m/s (safe mode), 2.5–4 h runtime. Top plate 270 × 250 mm acrylic, 4 × M4 | [TurtleBot 4 user manual](https://turtlebot.github.io/turtlebot4-user-manual/overview/features.html) |
| **Gravity chute + funnel** (modeled, print files prepared) | **Transfer mode D (chosen 2026-11-19):** the KUKA drops each part into the chute inlet inside the guarding; the proposed transfer crosses the guard panel subject to laboratory review; a funnel guides the part onto the elevated platform; a photoeye at the funnel outlet counts it. No conveyor. | Team decision, [`TRANSFER_AND_RETURN.md`](docs/TRANSFER_AND_RETURN.md) |
| **Motor-driven return mechanism** (plate and support modeled) | The proposed motor, two limit switches and microcontroller operate the tipping section on the TurtleBot. The physical design targets 45–60° with a reversible 12 V linear actuator. The earlier software layout assumed approximately 35°. Robot never drives unless the tray is flat. | Team decision, [`TRANSFER_AND_RETURN.md`](docs/TRANSFER_AND_RETURN.md) |

Manuals are kept locally (copyright); see [`docs/manuals/README.md`](docs/manuals/README.md).

### 3.2 Mechanical system design

The intended physical delivery crosses the cell boundary in two stages. First, the TurtleBot parks outside the FLEXBASE guarding with its elevated receiving platform under the funnel. The PLC confirms the robot's position with its own sensor before initiating the KUKA pick. The arm retrieves one part from storage and places it in the short chute. Gravity carries the part to the funnel, whose mounting clip holds it at the outlet. A photoeye counts parts as they pass. The station software uses the PLC's load-complete signal before dispatching the delivery.

The platform frame raises the receiving surface toward the outlet. The fixed section receives good parts. The adjacent rejected-part plate rides back to the return bin, where a linear actuator tips it while the robot is stationary. A rounded support carries the tipping plate's load. The return sequence requires the mechanism to reach its flat position before the robot drives again.

| Physical design decision | Current status |
|---|---|
| Chute and funnel | **One nominal 165 mm chute section** supersedes the earlier three-section, 495 mm concept. The current funnel master uses a **10 mm gap**. |
| Chute support and arm placement | The planned support uses 2020 aluminum extrusion (20 × 20 mm nominal). The shorter chute calls for a closer KUKA placement. Chute inclination, extrusion lengths, brackets, connector quantities, mounting points and arm release pose still require assembly work. |
| Panel and receiving pose | The CAD opening is **100 mm wide × 150 mm tall**, subject to laboratory guarding and safety review. The TurtleBot stands clear of the panel. Its horizontal standoff still needs measurement. |
| Vertical drop | The December 6 target is **at most approximately 100 mm**. The December 1 sketch estimated 180 mm. Measure it at the final receiving pose and test representative parts for bounce-out and damage. |

Revision 2 records earlier sketch measurements. The December 6 mechanical baseline updates the transfer layout. The inlet, outlet and support coordinates in the software lab model describe the simulation. [Mechanical measurement reference](hardware/mechanical/MEASUREMENTS/APEx_Mechanical_Measurements.md) · [Simulation geometry](ros2_ws/src/apex_bringup/config/lab.yaml)

### 3.3 SolidWorks CAD design

SolidWorks part files (`.SLDPRT`) hold editable component geometry. An assembly (`.SLDASM`) brings referenced components together to study their fit and relative position. STL exports capture the surfaces as triangles for printing. Keep the native files together when resolving assembly references. [Browse the native CAD directory](hardware/mechanical/CAD/)

| Subsystem | Native models | Engineering purpose |
|---|---|---|
| TurtleBot assembly | [APEx2.0+.SLDASM](hardware/mechanical/CAD/APEx2.0%2B.SLDASM) | Preliminary assembly that brings the TurtleBot and custom platform components together. The separate December 6 FLEXBASE master is held locally. |
| Receiving platform frame | [Base Turtlebot Frame 1.SLDPRT](hardware/mechanical/CAD/Base%20Turtlebot%20Frame%201.SLDPRT) and [Base Turtlebot Frame 2.SLDPRT](hardware/mechanical/CAD/Base%20Turtlebot%20Frame%202.SLDPRT) | Two modeled frame components for the elevated platform. |
| Receiving and return plates | [Plate Base Turtle.SLDPRT](hardware/mechanical/CAD/Plate%20Base%20Turtle.SLDPRT), [Bad Plate.SLDPRT](hardware/mechanical/CAD/Bad%20Plate.SLDPRT) and [Bad Plate Tipping Support.SLDPRT](hardware/mechanical/CAD/Bad%20Plate%20Tipping%20Support.SLDPRT) | The plate base supports the receiving assembly. The rejected-part plate tips for unloading, and its dedicated support carries it through that motion. |
| Gravity chute | [APEx_Chute_Section_ORIGINAL.SLDPRT](hardware/mechanical/CAD/APEx_Chute_Section_ORIGINAL.SLDPRT) and [APEx_Chute_Connector.SLDPRT](hardware/mechanical/CAD/APEx_Chute_Connector.SLDPRT) | The section defines the original editable channel, and the connector models the interface at the chute ends. For cell assembly work use the [optimized native part](hardware/mechanical/CAD/APEx_Chute_Section_OPTIMIZED.SLDPRT), rebuilt with four gussets and two base-plate wedges. |
| Funnel | [APEx_Funnel_Master.SLDPRT](hardware/mechanical/CAD/APEx_Funnel_Master.SLDPRT), [APEx_Funnel_Body.SLDPRT](hardware/mechanical/CAD/APEx_Funnel_Body.SLDPRT) and [APEx_Funnel_Clip.SLDPRT](hardware/mechanical/CAD/APEx_Funnel_Clip.SLDPRT) | The master drives the design. The body guides the part and the clip mounts the funnel. Both now reference the 10 mm gap master, which superseded the 5.5 mm version. |

The saved APEx assembly references the original manufacturer TurtleBot assembly by filename. The team resolved that assembly's STEP reference locally. The standalone manufacturer files are excluded from the public CAD directory. A fresh checkout still requires the local dependencies and a full SolidWorks open and rebuild. See the mechanical guide for filenames, STEP provenance and the redistribution considerations for embedded manufacturer geometry. [CAD dependencies and provenance](hardware/mechanical/README.md)

### 3.4 Additive manufacturing and print optimization

The workflow starts with an editable SolidWorks part. The team exports an STL, revises the print mesh where needed, and arranges the parts on a build plate in Bambu Studio. Slicing produces printer-specific instructions. Fabrication, fit checks and physical transfer tests are separate steps.

| Record | How to use it |
|---|---|
| [Original chute and funnel STLs](hardware/mechanical/STL/Chute_Funnel/Original/) and [TurtleBot STLs](hardware/mechanical/STL/TurtleBot/) | CAD exports preserve the starting geometry. The supplied Frame 1 mesh has a known non-watertight condition to review before reuse. |
| [Optimized chute section](hardware/mechanical/STL/Chute_Funnel/Optimized/Chute_Section_P1S.stl) | Four 45° gussets under the mounting tabs reinforce the fins and reduce the need for slicer-generated supports. The source handoff records the before-and-after geometry and per-part print settings. [Optimization handoff](https://github.com/CDJ7/APEx-2.0/blob/3ccccf73fb128a5ed89513fa7dac803f69ad5357/hardware/chute_set_p1s/HANDOFF.md) |
| [As-printed reference STLs](hardware/mechanical/STL/Chute_Funnel/Reference_As_Printed/) | Historical reconstructions from earlier sliced geometry preserve the shapes used for comparison during optimization. |
| [New STL from optimized native CAD](hardware/mechanical/STL/Chute_Funnel/Optimized/APEx_Chute_Section_OPTIMIZED.STL) | The team reports a successful SolidWorks rebuild and geometry check. Verify orientation and slicing before printing, and check pin fit physically. |
| Editable 3MF projects | The [original chute and funnel plate](hardware/mechanical/3MF/Chute_Funnel/Original/APEx_Chute_Funnel_Original_Plate.3mf) preserves the original arrangement. The [optimized P1S plate](hardware/mechanical/3MF/Chute_Funnel/Optimized/APEx_chute_plate_P1S.3mf) and [X1E PETG project](hardware/mechanical/3MF/Chute_Funnel/Optimized/Chute_Section_X1E.3mf) retain configured plates. The X1E project prepared two extra sections before the design change. If printed, they can serve as spares. |
| Sliced G-code 3MF files | The [H2S sliced frame files](hardware/mechanical/3MF/TurtleBot/Sliced/) contain printer instructions and recorded bed-temperature warnings to review before reuse. The [editable Frame 2 project](hardware/mechanical/3MF/TurtleBot/Projects/Base%20Turtlebot%20Frame%202.3mf) retains its arrangement and settings. |

### 3.5 Engineering sketches and measurements

| Original sketch | What to look for |
|---|---|
| [TurtleBot receiving plate and tipping mechanism](hardware/mechanical/SKETCHES/TurtleBot/TurtleBot_Receiving_Plate_and_Tipping_Mechanism.jpeg) | Fixed receiving section, motor holder, shaft and rounded tipping support. |
| [FLEXBASE layout and drop-off zone](hardware/mechanical/SKETCHES/FLEXBASE/FLEXBASE_Layout_and_Dropoff_Zone.jpeg) | Station views, end elevators, proposed robot position and the datums used in early drop estimates. |
| [Chute and funnel integration](hardware/mechanical/SKETCHES/Chute_Funnel/APEx_Chute_Funnel_FLEXBASE_Integration.jpeg) | Arm mounting area, panel opening, clip and earlier long-chute support concept. |

The measurement reference separates current decisions from historical concepts, preliminary readings and physical checks still required. Several handwritten dimensions need their endpoints confirmed before use in detailed CAD. [Read the Revision 2 measurements](hardware/mechanical/MEASUREMENTS/APEx_Mechanical_Measurements.md)

### 3.6 Mechanical development status

**Completed and archived on main.** The team has organized the custom SolidWorks parts and preliminary assembly, original and optimized STL exports, historical reference meshes, available editable and sliced print files, original sketch photographs and the measurement reference. The print archive is partial. Additional SD card records remain to be recovered.

**Next assembly and test work.** Confirm mounting hardware, release pose, reach, interference and alignment against the installed cell. Measure outlet clearance and test representative bagged parts after guarding review. [Current layout and retained surveys](hardware/mechanical/README.md)

## 4. Safety principles

These rules are **non-negotiable** and apply to every stage:

1. **Hands off safety.** Our software never writes, bypasses, simulates around or jumpers safety tags, safety I/O, CIP Safety bits or the PLd circuit. It only **reads** safety state for display.
2. **Arm and robot never overlap.** The TurtleBot stays **outside the FlexBase guarding** at all times; the arm moves only when the PLC says the cell is safe.
3. **Single point of control.** The PLC alone selects and starts KUKA programs (AUT EXT). Nothing writes safety-relevant KUKA signals, and `$OV_PRO` is never written in T1/T2. New KRL programs are tested in **T1** first.
4. **Operator safety restart** uses a manual acknowledge button **outside the guarding**; no auto-acknowledge.
5. **Faults stop everything.** Every job step has a timeout and a fault state; faults show in the GUI and need an operator reset; reset never restarts motion by itself.
6. **Risk assessment.** Every hazard found is flagged **⚠ RA** and listed in [`docs/RISK_ASSESSMENT_POINTS.md`](docs/RISK_ASSESSMENT_POINTS.md). As system integrator, **the team is responsible for the risk assessment** (KUKA specification, chapter 5).

## 5. Lab layout (Room 101)

![Room 101 route layout](ros2_ws/src/apex_bringup/maps/apex_lab/apex_lab_labeled.png)

APEx runs in **Room 101**. The robot localises on the team's real map
(`apex_mapping/Connor_Room101/maps/room101_merged.yaml`: CAD walls + what the robot saw inside
the room) and drives a **main path** the team drew on it: a loop round the island of benches, with
spurs to **Station 1, 2 and 3**. The **FlexBase** is the east block of the island; its gravity
chute loads the robot at the **drop-off** (green) east of it, and the **dock** is on the east wall.
The path and zones are layers on top of the map (`ros2_ws/src/apex_bringup/maps/apex_lab/`:
`route_graph.yaml`, `zones.yaml`, a preferred-path mask with the FlexBase keepout); the map itself is
never edited. Everything about it - the drawing, clearances, routing, the 20 cm stop rule,
rerouting and the simulation results - is in [`docs/ROUTE_LAYOUT.md`](docs/ROUTE_LAYOUT.md).

![Top edge blocked: the robot reroutes round the bottom](docs/sim/blocked_top.gif)

The cell geometry (FlexBase 6 ft, chute, funnel, robot) still lives in
[`lab.yaml`](ros2_ws/src/apex_bringup/config/lab.yaml), now placed at the FlexBase's measured spot in
the room (`room.flexbase_in_room`). The original proposed loop round the FlexBase (stations A / B,
[`docs/LAB_LAYOUT.md`](docs/LAB_LAYOUT.md)) is kept as `site:=lab` for the RL training environment and
the old demos.

## 6. Networking

- **ROS 2 discovery:** FastDDS **Discovery Server** on the TurtleBot's Raspberry Pi, with the Create® 3 Wi-Fi off, as the TurtleBot 4 manual recommends for university networks where multicast fails.
- **Now (school Wi-Fi):** only the TurtleBot uses it, for internet and updates. If enterprise authentication or client isolation blocks ROS traffic, the **fallback** is updates over school Wi-Fi and ROS traffic over our router.
- **Later (lab router):** an isolated network with a **controls VLAN** (PLC, KR C4 X66) that has **no route to the internet**, and a **robot VLAN** (TurtleBot, station PC).
- **The PLC and KR C4 are never put on the school network.** Config profiles: `network_school.yaml` and `network_lab.yaml`.

Details: [`docs/ARCHITECTURE.md` §7](docs/ARCHITECTURE.md#7-network). Connecting to the real TurtleBot over the lab router: [`docs/TURTLEBOT_NETWORK.md`](docs/TURTLEBOT_NETWORK.md).

## 7. Repository layout

The physical transfer design uses one nominal 165 mm chute section. The mechanical guide identifies the models and print records, and Revision 2 records the physical design decisions and measurements still to verify. [Mechanical guide](hardware/mechanical/README.md) · [Measurement reference](hardware/mechanical/MEASUREMENTS/APEx_Mechanical_Measurements.md)

```
apex-2.0/
├── README.md                    ← you are here
├── CLAUDE.md                    pointer for Claude Code sessions → docs/DEV_NOTES.md
├── hardware/mechanical/         CAD, STL, 3MF, SKETCHES and MEASUREMENTS
├── docs/
│   ├── DEV_NOTES.md             START HERE when picking the project up: rules, state, open items
│   ├── ROUTE_LAYOUT.md          main path + zones in Room 101 (team drawing → route graph), checkpoints
│   ├── maps/                    the team's drawing + its measurement and overlays
│   ├── TURTLEBOT_STATUS.md      what is done / still to do for the TurtleBot (task ids)
│   ├── TRANSFER_AND_RETURN.md   chute + funnel loading, tilting return tray
│   ├── RL_NAVIGATION.md         Learning-Based Navigation: environment, results, how to train
│   ├── MAPPING_ON_ROBOT.md      recording a map with the real TurtleBot
│   ├── ROADMAP.md               stages, calendar, Learning-Based Navigation plan
│   ├── SIMULATION.md            how to run tests, headless demos and Gazebo + Nav2 demos
│   ├── TURTLEBOT_NETWORK.md     real TurtleBot on the lab router: quick start, sensors in the GUI, time sync, recovery
│   ├── evidence/                recorded demo runs
│   ├── AUDIT.md                 Keep / Adapt / Retire audit of the old design
│   ├── ARCHITECTURE.md          components, KUKA control path, network, safety rules
│   ├── JOB_STATE_MACHINE.md     job states, timeouts, faults, routing, inventory booking
│   ├── LAB_LAYOUT.md            room layout, named poses, Gazebo model of the lab
│   ├── OPEN_QUESTIONS.md        everything still needed from the team
│   ├── RISK_ASSESSMENT_POINTS.md hazards to assess (⚠ RA)
│   ├── img/lab_layout.png       generated by tools/draw_lab_layout.py
│   ├── img/lab_in_room.png      generated by layout_check (layout over the real Room 101 map)
│   └── manuals/README.md        which manuals go here (PDFs are git-ignored)
├── station/                     main station HMI + REST API (see station/README.md)
│   ├── apex_station/            core (database, inventory, orders, StationCore), links (sim / ROS), REST, Qt UI
│   ├── config/station.yaml
│   └── tests/
├── ros2_ws/                     ROS 2 Jazzy workspace (see ros2_ws/README.md)
│   ├── src/apex_interfaces/     messages + services
│   ├── src/apex_bringup/        lab.yaml, generated worlds + maps, configs, launch files
│   ├── src/apex_plc_bridge/     only connection to the PLC; write allow-list; network profiles
│   ├── src/apex_cell_sim/       simulated FlexBase cell (same tags as the real PLC)
│   ├── src/apex_orchestrator/   job state machine, loop router, Nav2 adapter, demos
│   ├── src/apex_tilt/           tilting return tray: controller, interlocks, robot node
│   ├── src/apex_rl/             RL training environment, baseline, evaluation, PPO
│   ├── src/apex_mapping/        mapping on the robot (from TourBot) + Connor_Room101 (CAD blueprint, real map)
│   ├── tests/                   pytest suite (no ROS needed)
│   └── requirements.txt
├── archive/
│   ├── README.md                why the old AGV was retired
│   └── old_agv/                 the old design with its git history (reference only)
├── tools/
│   ├── fetch_third_party.sh     clones the TurtleBot reference repos (jazzy)
│   └── draw_lab_layout.py       regenerates the layout figure from lab.yaml
└── third_party/                 (git-ignored) TurtleBot reference repos
```

**Learning-Based Navigation** (in progress): training environment built in `apex_rl`
([`docs/RL_NAVIGATION.md`](docs/RL_NAVIGATION.md)); real training run and Gazebo validation next.

## 8. Getting started

**Any computer (no ROS):** the station HMI with its built-in simulation, tests, headless demos.

```bash
git clone https://github.com/CDJ7/apex-2.0.git
cd apex-2.0
python3 -m pip install -r station/requirements.txt
(cd station && python3 -m apex_station.app)                         # station HMI, simulated system
(cd station && python3 -m apex_station.app --sensors ros)           # + live lidar/camera from the real TurtleBot
python3 -m pytest ros2_ws station/tests -q                          # all tests
cd ros2_ws && PYTHONPATH=$(ls -d src/apex_* | tr '\n' ':') python3 -m apex_orchestrator.demo all
```

**Ubuntu 24.04 + ROS 2 Jazzy + Gazebo Harmonic:** the full simulation.

```bash
sudo apt install ros-jazzy-turtlebot4-simulator ros-jazzy-irobot-create-nodes ros-jazzy-turtlebot4-navigation
source /opt/ros/jazzy/setup.bash
cd apex-2.0/ros2_ws && rosdep install --from-paths src --ignore-src -y
colcon build --symlink-install && source install/setup.bash
ros2 launch apex_bringup demo.launch.py scenario:=full       # (a) full order
ros2 launch apex_bringup demo.launch.py scenario:=reroute    # (b) blocked corridor -> reroute
ros2 launch apex_bringup demo.launch.py scenario:=return     # (c) damaged-part return
```

Step-by-step instructions, expected output and troubleshooting:
[`docs/SIMULATION.md`](docs/SIMULATION.md).

### Mapping the lab with the real TurtleBot

The robot builds a map of the room from its lidar while you drive it (SLAM with
`slam_toolbox`, running on the laptop). Nav2 uses that map later to drive itself to the
stations. Network and laptop setup: [`docs/TURTLEBOT_NETWORK.md`](docs/TURTLEBOT_NETWORK.md).

**1. Prepare the room (5 min)**
- Laptop cabled to a LAN port on the lab router; robot charged (above 40 %) and on Wi-Fi (its
  screen shows `192.168.0.3`).
- Put away bags, chairs and anything that moves. The map should only contain what stays:
  walls, benches, the FlexBase, the stations, the dock.
- Close doors that should count as walls. People walking through the room are fine, but keep
  them out of the robot's way.

**2. Start**

```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=0 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
. ~/apex-venv/bin/activate && cd ~/APEx-2.0/station
python -m apex_station.app --sensors ros
```

- **Sensors** tab: lidar and camera live, and *Clock offset* under 1 s (green).
- **Drive & Map** tab: press **Start mapping**. Within a few seconds the map appears with the
  robot as a blue dot. Then tick **Driving enabled**.

**3. Drive**
- **Start on the dock** and back off it with `S`. The dock is the robot's daily starting
  point, and the merge (step 5) uses it to line the map up with the CAD walls
  (`Connor_Room101/blueprint/room101_dock.yaml`: right end wall, about 2 m up from the
  bottom-right corner). For the GUI method this assumes the robot booted on its dock;
  `map_lab.sh room101` records the dock's pose itself and is the more reliable way.
- **Go slowly:** 0.15-0.2 m/s and gentle turns. Fast turns smear walls. Pause for a second
  after each turn.
- **The walls are already known** from the building's CAD drawing (Room 101 blueprint, step 5),
  windows and glass doors included. You map **what is in the room**: one slow lap about 1 m
  from the walls is enough for the map to line up with the blueprint - no need to trace every
  wall, and what the lidar sees through the windows is thrown away later.
- **Then the middle:** drive around the FlexBase, the island, the benches and tables - this is
  what the blueprint does not know.
- **Then the robot's own routes:** dock → transfer chute → each delivery station → return bin.
- **Watch the map as you go.** White is free space, black is walls, grey is not seen yet. Fill
  the grey gaps you care about.
- **Close the loop:** end where you started and drive over the start area again for a few
  seconds. When slam_toolbox recognizes the place, the map snaps straight; doubled or bent
  walls mean the loop is not closed yet.

**4. Save**
- Name it **`lab_real`** and press **Save map**. This writes `~/apex_maps/lab_real.yaml` +
  `.pgm` (the path the real-robot launch file expects) and a timestamped backup on every save.
  Save again whenever the map looks better.
- Then **Stop mapping**, and drive the robot back onto the dock.

**5. Merge it into the Room 101 blueprint (walls and glass from CAD)**
- **Good raw map:** straight, single walls, no ghost copies. If walls are doubled or the map is
  twisted, **Stop mapping** and start again, driving slower with more pauses.
- Run the merge (no ROS needed; details in
  [`ros2_ws/src/apex_mapping/Connor_Room101/README.md`](ros2_ws/src/apex_mapping/Connor_Room101/README.md)):

  ```bash
  ros2 run apex_bringup blueprint_merge --map ~/apex_maps/lab_real.yaml \
      --blueprint ros2_ws/src/apex_mapping/Connor_Room101/blueprint/room101_blueprint.yaml
  ```

  It lines your map up with the CAD walls, **anchored on the dock**, and writes `lab_real_merged.yaml`: the
  **walls, windows and doors from the drawing** (glass is a solid wall, doors are closed), plus
  only what your map saw **inside** the room. Everything seen through the glass is dropped -
  no GIMP editing needed. Check `lab_real_merge.png`: the red CAD outline must sit on your
  map's walls and the blue circle (the dock) on the right end wall. If it prints a WARNING,
  check the picture; `--dock-map x,y,deg` gives the dock's pose in your map if the robot did not
  boot on its dock.
- **Remove junk:** a forgotten chair can still be painted out of `lab_real_merged.pgm` in
  white.

**The current Room 101 map** is
[`ros2_ws/src/apex_mapping/Connor_Room101/maps/room101_merged.yaml`](ros2_ws/src/apex_mapping/Connor_Room101/maps/)
(recorded 2026-11-27 with `map_lab.sh room101`, merged into the CAD blueprint and anchored on the
dock). For a new one: dock power saver off (`ssh -t ubuntu@192.168.0.3 'sudo ~/power-saver-off.sh'`),
start on the dock, and follow [`Connor_Room101/README.md`](ros2_ws/src/apex_mapping/Connor_Room101/README.md).

**6. Next steps** (in [`docs/TURTLEBOT_STATUS.md`](docs/TURTLEBOT_STATUS.md), tasks M3-M4 and
N1): align the merged map to the `lab.yaml` frame (`align_map --map lab_real_merged.yaml
--pairs ...`), then navigate with
`ros2 launch apex_bringup robot.launch.py map:=$HOME/apex_maps/lab_real_merged_lab.yaml keepout:=true`. Maps stay in
`~/apex_maps` on the laptop. Copy the final, cleaned map into
`ros2_ws/src/apex_bringup/maps/` to share it through the repo.

**Reference material:**

```bash
tools/fetch_third_party.sh          # TurtleBot reference repos → third_party/ (jazzy)
# put the manuals into docs/manuals/ (see docs/manuals/README.md)
python3 tools/draw_lab_layout.py    # needs matplotlib; regenerates docs/img/lab_layout.png from lab.yaml
```

## 9. Documents

| Document | What's in it |
|---|---|
| [DEV_NOTES](docs/DEV_NOTES.md) | **Start here when picking the project up:** working + safety rules, where everything is, how to check a change, current state, open items |
| [Mechanical engineering guide](hardware/mechanical/README.md) | CAD dependencies, print revisions, source provenance and upcoming assembly work |
| [Mechanical measurement reference](hardware/mechanical/MEASUREMENTS/APEx_Mechanical_Measurements.md) | Revision 2 physical baseline, sketch measurements, historical concepts and verification items |
| [ROADMAP](docs/ROADMAP.md) | The stages, what each delivers, the calendar, the Learning-Based Navigation plan |
| [SIMULATION](docs/SIMULATION.md) | Running the tests, headless demos and Gazebo + Nav2 demos; how the simulation is built; what still needs testing |
| [TURTLEBOT_STATUS](docs/TURTLEBOT_STATUS.md) | **What is done and what still needs to be done for the TurtleBot**, in order |
| [RL_NAVIGATION](docs/RL_NAVIGATION.md) | Learning-Based Navigation: the training environment, baseline results, how to train and evaluate, next steps |
| [TRANSFER_AND_RETURN](docs/TRANSFER_AND_RETURN.md) | KUKA → gravity chute → funnel → tray, and the tilting return tray: sequence, dimensions, hardware, software, safety |
| [TURTLEBOT_NETWORK](docs/TURTLEBOT_NETWORK.md) | **Connecting to the real TurtleBot:** quick start, addresses, laptop setup, the station GUI's Sensors page, time sync chain, every change made on the robot, troubleshooting |
| [ros2_ws README](ros2_ws/README.md) | The ROS 2 packages, each with its own detailed README |
| [station README](station/README.md) | The station HMI: pages, order flow and inventory booking, safety notes, REST API, configuration |
| [AUDIT](docs/AUDIT.md) | Every old module classified Keep / Adapt / Retire, with reasons |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Block diagram; GUI, orchestrator, PLC bridge, KUKA path (AUT EXT, CIP Safety vs X11, SPOC), TurtleBot, chute + tilting tray; ROS packages; data ownership; network; safety rules |
| [JOB_STATE_MACHINE](docs/JOB_STATE_MACHINE.md) | Pickup → delivery → return → finish; timeout and fault for every step; loop routing; inventory booking |
| [ROUTE_LAYOUT](docs/ROUTE_LAYOUT.md) | **Main path, zones (drop-off, stations 1-3, dock) and stop poses in Room 101** from the team's drawing: registration, clearance report, preferred-path mask, open questions, plan for routing / 20 cm stop / vision / rerouting |
| [LAB_LAYOUT](docs/LAB_LAYOUT.md) | Map frame, FlexBase footprint, corridors, **the real room (Room 101 from CAD) and `layout_check`**, named poses, routing waypoints, obstacle demo positions, the Gazebo model of the lab |
| [MAPPING_ON_ROBOT](docs/MAPPING_ON_ROBOT.md) | Recording a map of the room with the real TurtleBot |
| [OPEN_QUESTIONS](docs/OPEN_QUESTIONS.md) | What we still need from the team, with current assumptions |
| [RISK_ASSESSMENT_POINTS](docs/RISK_ASSESSMENT_POINTS.md) | Hazards the team must assess before running |

## 10. Open questions and decisions

Current working assumptions, each listed in
[`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md) for confirmation:
- ROS 2 **Jazzy** on the TurtleBot.
- **Ubuntu 24.04** station PC, with a Windows laptop for Studio 5000 and WorkVisual.
- The tilting platform is **on the TurtleBot** (not at the bin), with separate fixed receiving and hinged damaged-parts plates.
- **Ignition** gateway on the lab network, with its own request bits (one writer per bit).
- The **RL policy** controls local driving only; routing stays rule-based.
- **CIP Safety** to the KUKA if the option is installed, otherwise X11.
- One TurtleBot.
