"""
CoordinatorAgent.py
-------------------
Ficheiro de integração do grupo de passageiros.

Para produção (integração com outros grupos), apenas este ficheiro e o
PassengerAgent.py são necessários. Os blocos marcados com
    # === DUMMY: <nome> ===  ...  # === /DUMMY ===
são implementações locais para simulação isolada e devem ser removidos ou
substituídos pelos agentes reais dos outros grupos na integração final.

Agentes aqui definidos
──────────────────────
CoordinatorAgent        – orquestra arranque, cria passageiros, escuta a UI
VehicleCoordinatorAgent – recebe pedidos dos passageiros, faz CFP aos veículos,
                          agrega propostas e devolve-as ao passageiro
                          [ponto de integração com o grupo de veículos]

Dummy agents (simulação local)
──────────────────────────────
_DummyMapAgent          – responde a REQUEST_ROUTE com distância Manhattan
_DummySimulationAgent   – recebe POSITION_UPDATE e SEND_SATISFACTION da UI
_DummyTaxiAgent         – responde a CFP e ACCEPT/REJECT
_DummyUberAgent         – responde a CFP e ACCEPT/REJECT
_DummyBusAgent          – responde a CFP e ACCEPT/REJECT (com capacidade)

JIDs usados
───────────
  passenger_coordinator@localhost  – CoordinatorAgent
  vehicle_coordinator@localhost    – VehicleCoordinatorAgent
  map@localhost                    – _DummyMapAgent
  sim@localhost                    – _DummySimulationAgent
  taxi@localhost                   – _DummyTaxiAgent
  uber@localhost                   – _DummyUberAgent
  bus@localhost                    – _DummyBusAgent
"""

import asyncio
import json
import random

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

from protocol import (
    # mapa
    REQUEST_ROUTE, INFORM_ROUTE,
    # transporte
    CFP, PROPOSE, ACCEPT_PROPOSAL, REJECT_PROPOSAL,
    # bus
    CHECK_CAPACITY, BUS_AVAILABLE, BUS_FULL,
    # UI
    POSITION_UPDATE, SEND_SATISFACTION,
    # novos
    START_SIMULATION, VEHICLE_REQUEST, VEHICLE_PROPOSALS,
)

# JIDs dos veículos que o VehicleCoordinatorAgent conhece
# Na integração, esta lista passa a ser fornecida pelo grupo de veículos.
_VEHICLE_JIDS = [
    "taxi@localhost",
    "uber@localhost",
    "bus@localhost",
]


# ══════════════════════════════════════════════════════════════════════
# AGENTE PRINCIPAL — CoordinatorAgent
# ══════════════════════════════════════════════════════════════════════

class CoordinatorAgent(Agent):
    """
    Responsabilidades:
      1. Aguardar START_SIMULATION da UI com {"num_passengers": N}
      2. Criar e iniciar N PassengerAgents com os endereços corretos
      3. Não gerir veículos diretamente — isso é responsabilidade do
         VehicleCoordinatorAgent
    """

    class CoordinatorBehaviour(CyclicBehaviour):

        async def run(self):
            msg = await self.receive(timeout=1)
            if not msg:
                return

            performative = msg.get_metadata("performative")

            # ----------------------------------------------------------
            # START_SIMULATION  –  recebido da UI
            # ----------------------------------------------------------
            if performative == START_SIMULATION:
                data = json.loads(msg.body)
                num_passengers = int(data.get("num_passengers", 1))
                print(f"[COORDINATOR] START_SIMULATION received — {num_passengers} passenger(s)")
                await self.agent.spawn_passengers(num_passengers)

            else:
                print(f"[COORDINATOR] Unexpected performative: {performative}")

    async def spawn_passengers(self, num_passengers: int):
        """Cria e inicia os PassengerAgents com os endereços de integração."""
        from PassengerAgent import PassengerAgent

        self.passengers = []
        for i in range(num_passengers):
            p = PassengerAgent(
                f"passenger{i}@localhost",
                "password",
                verify_security=False,
            )
            # Injetar endereços antes de start()
            p.map_agent            = "map@localhost"
            p.vehicle_coordinator  = "vehicle_coordinator@localhost"
            p.ui_agent             = "sim@localhost"

            self.passengers.append(p)
            await p.start(auto_register=True)
            print(f"[COORDINATOR] Passenger {i} started")

    async def setup(self):
        print("[COORDINATOR] Agent STARTED!")
        self.passengers = []
        self.add_behaviour(self.CoordinatorBehaviour())


# ══════════════════════════════════════════════════════════════════════
# VehicleCoordinatorAgent
# ══════════════════════════════════════════════════════════════════════

class VehicleCoordinatorAgent(Agent):
    """
    Ponto de integração com o grupo de veículos.

    Fluxo:
      PassengerAgent  →  VEHICLE_REQUEST  →  VehicleCoordinatorAgent
      VehicleCoordinatorAgent  →  CFP  →  cada veículo
      veículo  →  PROPOSE  →  VehicleCoordinatorAgent
      VehicleCoordinatorAgent  →  VEHICLE_PROPOSALS  →  PassengerAgent
        (após timeout de 3 s ou quando todos os veículos responderam)
    """

    class VehicleCoordBehaviour(CyclicBehaviour):

        async def run(self):
            msg = await self.receive(timeout=1)
            if not msg:
                await self._check_timeouts()
                return

            performative = msg.get_metadata("performative")

            # ----------------------------------------------------------
            # VEHICLE_REQUEST — passageiro pede propostas
            # ----------------------------------------------------------
            if performative == VEHICLE_REQUEST:
                data       = json.loads(msg.body)
                request_id = data["request_id"]

                self.agent.pending[request_id] = {
                    "passenger":  str(msg.sender),
                    "proposals":  [],
                    "start_time": asyncio.get_event_loop().time(),
                    "sent":       False,
                    "expected":   len(_VEHICLE_JIDS),
                }

                print(f"[VEHICLE COORDINATOR] New request {request_id} from {msg.sender}")

                for vehicle_jid in _VEHICLE_JIDS:
                    cfp = Message(to=vehicle_jid)
                    cfp.set_metadata("performative", CFP)
                    cfp.body = json.dumps(data)
                    await self.send(cfp)
                    print(f"[VEHICLE COORDINATOR] CFP → {vehicle_jid}")

            # ----------------------------------------------------------
            # PROPOSE — veículo envia proposta
            # ----------------------------------------------------------
            elif performative == PROPOSE:
                proposal   = json.loads(msg.body)
                request_id = proposal.get("request_id")

                if request_id not in self.agent.pending:
                    return

                entry = self.agent.pending[request_id]
                if entry["sent"]:
                    return

                entry["proposals"].append(proposal)
                print(f"[VEHICLE COORDINATOR] Proposal received for {request_id} ({len(entry['proposals'])}/{entry['expected']})")

                # Enviar assim que todos os veículos tiverem respondido
                if len(entry["proposals"]) >= entry["expected"]:
                    await self._send_proposals(request_id)

            else:
                print(f"[VEHICLE COORDINATOR] Unexpected performative: {performative}")

        async def _check_timeouts(self):
            now = asyncio.get_event_loop().time()
            for request_id, entry in list(self.agent.pending.items()):
                if entry["sent"]:
                    continue
                if now - entry["start_time"] >= 3:
                    print(f"[VEHICLE COORDINATOR] Timeout for {request_id} — sending available proposals")
                    await self._send_proposals(request_id)

        async def _send_proposals(self, request_id: str):
            entry = self.agent.pending[request_id]
            if entry["sent"]:
                return
            entry["sent"] = True

            reply = Message(to=entry["passenger"])
            reply.set_metadata("performative", VEHICLE_PROPOSALS)
            reply.body = json.dumps({
                "request_id": request_id,
                "proposals":  entry["proposals"],
            })
            await self.send(reply)
            print(f"[VEHICLE COORDINATOR] Proposals sent to {entry['passenger']}")

    async def setup(self):
        print("[VEHICLE COORDINATOR] Agent STARTED!")
        self.pending = {}
        self.add_behaviour(self.VehicleCoordBehaviour())


# ══════════════════════════════════════════════════════════════════════
# === DUMMY: MapAgent ===
# Substituir pelo agente real do grupo de mapas na integração.
# ══════════════════════════════════════════════════════════════════════

class _DummyMapAgent(Agent):

    class _Behaviour(CyclicBehaviour):
        async def run(self):
            msg = await self.receive(timeout=5)
            if not msg:
                return
            if msg.get_metadata("performative") != REQUEST_ROUTE:
                return

            data = json.loads(msg.body)
            ox, oy = data["x_origin"],      data["y_origin"]
            dx, dy = data["x_destination"], data["y_destination"]
            distance    = abs(ox - dx) + abs(oy - dy)
            travel_time = distance / 2.0

            reply = Message(to=str(msg.sender))
            reply.set_metadata("performative", INFORM_ROUTE)
            reply.body = json.dumps({
                "distance":    distance,
                "travel_time": travel_time,
                "path":        [[ox, oy], [dx, dy]],
            })
            await self.send(reply)
            print(f"[DUMMY MAP] Route sent to {msg.sender}")

    async def setup(self):
        print("[DUMMY MAP] Agent STARTED!")
        self.add_behaviour(self._Behaviour())

# === /DUMMY ===


# ══════════════════════════════════════════════════════════════════════
# === DUMMY: SimulationAgent (UI) ===
# Substituir pelo agente real da interface na integração.
# ══════════════════════════════════════════════════════════════════════

class _DummySimulationAgent(Agent):

    class _Behaviour(CyclicBehaviour):
        async def run(self):
            msg = await self.receive(timeout=5)
            if not msg:
                return
            performative = msg.get_metadata("performative")

            if performative == POSITION_UPDATE:
                data = json.loads(msg.body)
                print(f"[DUMMY SIM] Position: passenger={data['passenger']}  "
                      f"x={data['x']} y={data['y']}  status={data['status']}")

            elif performative == SEND_SATISFACTION:
                data = json.loads(msg.body)
                print(f"[DUMMY SIM] Stats for {data['passenger']}:  "
                      f"travel_time={data['travel_time']}  "
                      f"comfort={data['comfort']:.2f}  "
                      f"satisfaction={data['satisfaction']:.2f}")
            else:
                print(f"[DUMMY SIM] Unknown performative: {performative}")

    async def setup(self):
        print("[DUMMY SIM] Agent STARTED!")
        self.add_behaviour(self._Behaviour())

# === /DUMMY ===


# ══════════════════════════════════════════════════════════════════════
# === DUMMY: TaxiAgent ===
# ══════════════════════════════════════════════════════════════════════

class _DummyTaxiAgent(Agent):

    async def setup(self):
        print("[DUMMY TAXI] Agent STARTED!")
        self.available = True
        self.x = random.randint(0, 31)
        self.y = random.randint(0, 31)
        self.add_behaviour(self._Behaviour())

    class _Behaviour(CyclicBehaviour):
        async def run(self):
            msg = await self.receive(timeout=1)
            if not msg:
                return
            perf = msg.get_metadata("performative")

            if perf == CFP:
                if not self.agent.available:
                    return
                data       = json.loads(msg.body)
                request_id = data["request_id"]
                ox, oy     = data["x_origin"],      data["y_origin"]
                dx, dy     = data["x_destination"], data["y_destination"]
                distance   = abs(ox - dx) + abs(oy - dy)
                eta        = abs(self.agent.x - ox) + abs(self.agent.y - oy)
                cost       = round(5 + distance * 0.8, 2)

                reply = Message(to=str(msg.sender))
                reply.set_metadata("performative", PROPOSE)
                reply.body = json.dumps({
                    "request_id":   request_id,
                    "vehicle":      str(self.agent.jid),
                    "vehicle_type": "taxi",
                    "cost":         cost,
                    "eta":          eta,
                })
                await self.send(reply)
                print("[DUMMY TAXI] Proposal sent")

            elif perf == ACCEPT_PROPOSAL:
                self.agent.available = False
                print("[DUMMY TAXI] Proposal accepted")

            elif perf == REJECT_PROPOSAL:
                print("[DUMMY TAXI] Proposal rejected")

# === /DUMMY ===


# ══════════════════════════════════════════════════════════════════════
# === DUMMY: UberAgent ===
# ══════════════════════════════════════════════════════════════════════

class _DummyUberAgent(Agent):

    async def setup(self):
        print("[DUMMY UBER] Agent STARTED!")
        self.available = True
        self.x = random.randint(0, 31)
        self.y = random.randint(0, 31)
        self.add_behaviour(self._Behaviour())

    class _Behaviour(CyclicBehaviour):
        async def run(self):
            msg = await self.receive(timeout=1)
            if not msg:
                return
            perf = msg.get_metadata("performative")

            if perf == CFP:
                if not self.agent.available:
                    return
                data       = json.loads(msg.body)
                request_id = data["request_id"]
                ox, oy     = data["x_origin"],      data["y_origin"]
                dx, dy     = data["x_destination"], data["y_destination"]
                distance   = abs(ox - dx) + abs(oy - dy)
                eta        = abs(self.agent.x - ox) + abs(self.agent.y - oy)
                cost       = round(4 + distance * 0.6, 2)

                reply = Message(to=str(msg.sender))
                reply.set_metadata("performative", PROPOSE)
                reply.body = json.dumps({
                    "request_id":   request_id,
                    "vehicle":      str(self.agent.jid),
                    "vehicle_type": "uber",
                    "cost":         cost,
                    "eta":          eta,
                })
                await self.send(reply)
                print("[DUMMY UBER] Proposal sent")

            elif perf == ACCEPT_PROPOSAL:
                self.agent.available = False
                print("[DUMMY UBER] Proposal accepted")

            elif perf == REJECT_PROPOSAL:
                print("[DUMMY UBER] Proposal rejected")

# === /DUMMY ===


# ══════════════════════════════════════════════════════════════════════
# === DUMMY: BusAgent ===
# ══════════════════════════════════════════════════════════════════════

class _DummyBusAgent(Agent):

    async def setup(self):
        print("[DUMMY BUS] Agent STARTED!")
        self.capacity           = 20
        self.current_passengers = 0
        self.x = random.randint(0, 31)
        self.y = random.randint(0, 31)
        self.add_behaviour(self._Behaviour())

    class _Behaviour(CyclicBehaviour):
        async def run(self):
            msg = await self.receive(timeout=1)
            if not msg:
                return
            perf = msg.get_metadata("performative")

            if perf == CHECK_CAPACITY:
                reply = Message(to=str(msg.sender))
                reply.set_metadata(
                    "performative",
                    BUS_AVAILABLE if self.agent.current_passengers < self.agent.capacity
                    else BUS_FULL,
                )
                await self.send(reply)

            elif perf == CFP:
                data       = json.loads(msg.body)
                request_id = data["request_id"]
                ox, oy     = data["x_origin"],      data["y_origin"]
                dx, dy     = data["x_destination"], data["y_destination"]
                distance   = abs(ox - dx) + abs(oy - dy)
                cost       = round(1 + distance * 0.2, 2)

                reply = Message(to=str(msg.sender))
                reply.set_metadata("performative", PROPOSE)
                reply.body = json.dumps({
                    "request_id":      request_id,
                    "vehicle":         str(self.agent.jid),
                    "vehicle_type":    "bus",
                    "cost":            cost,
                    "eta":             distance,
                    "available_seats": self.agent.capacity - self.agent.current_passengers,
                })
                await self.send(reply)
                print("[DUMMY BUS] Proposal sent")

            elif perf == ACCEPT_PROPOSAL:
                self.agent.current_passengers += 1
                print("[DUMMY BUS] Passenger added")

# === /DUMMY ===
