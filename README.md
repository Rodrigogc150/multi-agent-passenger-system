# Multi-Agent Passenger Management System for Urban Mobility Simulation

![Multi-agent passenger system](assets/cover.png)

**SMA.GP:** a multi-agent system in which autonomous **passenger agents** decide how to travel across a simulated smart city, either walking or requesting an autonomous vehicle. They negotiate rides with the vehicle fleet and report how satisfied they were with each trip.

The system is one part of a **distributed society of simulation systems** built by several teams: maps, autonomous vehicles, UI and passengers. All of them communicate through **JSON messages over XMPP**.

## Architecture

```mermaid
flowchart LR
    UI["UI / Simulation agent<br/>(other team)"] -- START_SIMULATION --> PC
    subgraph SMA.GP["Passenger management system (this project)"]
        PC["Passenger Coordinator<br/>spawns N passengers"]
        P1["Passenger agent"]
        P2["Passenger agent"]
        VC["Vehicle Coordinator<br/>(call for proposals)"]
        PC --> P1 & P2
    end
    P1 -- route / distance request --> MAP["Map agent<br/>(other team)"]
    P1 -- VEHICLE_REQUEST --> VC
    VC -- CFP --> VA["Autonomous vehicles<br/>(other team)"]
    VA -- PROPOSE --> VC
    VC -- VEHICLE_PROPOSALS --> P1
    P1 -- POSITION_UPDATE / SATISFACTION --> UI
```

## How a passenger decides

Each passenger is a **finite-state machine** built with SPADE behaviours:

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> DECIDE : origin and destination assigned
    DECIDE --> TRAVEL : distance below personal threshold, walk
    DECIDE --> WAIT : request a vehicle
    WAIT --> TRAVEL : best proposal within cost threshold
    WAIT --> TRAVEL : no proposals or too expensive, walk
    TRAVEL --> DONE
    DONE --> [*] : satisfaction sent to the UI
```

- **Heterogeneous behaviour:** each agent gets its own walking-distance and cost thresholds, so the population does not act identically.
- **Negotiation:** the vehicle coordinator runs a Contract-Net-style call for proposals. The passenger picks the offer with the lowest weighted score (70% cost, 30% estimated arrival time) and falls back to walking when no offer is acceptable.
- **Satisfaction metric:** computed after each trip from the time and cost penalties plus a comfort component, and reported to the UI for decentralised evaluation of the mobility service.

The paper also discusses utility-based modal choice (multinomial logit) and passenger-satisfaction models as the theoretical background.

## Repository structure

```
├── local-simulation/   # runs everything locally, with dummy map, vehicle and UI agents
├── integration/        # runs only the passenger agents, connected to the other teams' systems
└── docs/
    ├── paper_pt.pdf         # scientific paper (Portuguese)
    └── presentation_pt.pdf  # final presentation
```

## How to run

**Requirements:** Python 3.10 or later, [SPADE](https://spade-mas.readthedocs.io/), and an XMPP server. The team used Prosody under WSL.

```bash
pip install spade

# Fully local simulation (all agents on localhost)
cd local-simulation && python main.py

# Integration with the other teams' agents
export XMPP_HOST=<shared XMPP server>
cd integration && python main.py
```

Agents register automatically on the XMPP server (`auto_register=True`). The passwords in the code are local development placeholders.

## Tech stack

Python · SPADE · XMPP (Prosody) · asyncio · finite-state machines · Contract Net negotiation

## Context

*Multi-Agent Systems*, MSc in Data Science and Engineering, Universidade de Trás-os-Montes e Alto Douro (UTAD), 2025/2026. Group 5.

**Authors:** Carlos Filho, Inês Cardoso, Ricardo Cunha and Rodrigo Cardoso
