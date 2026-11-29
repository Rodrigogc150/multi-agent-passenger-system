"""
PassengerAgent.py
-----------------
Responsabilidade: lógica interna de cada passageiro.
Não conhece os agentes de infraestrutura diretamente — comunica sempre
através dos endereços que recebe em 'setup()' (injetados pelo CoordinatorAgent).

Endereços externos que usa:
  - MAP_AGENT              : pedir rota
  - VEHICLE_COORDINATOR    : pedir propostas de transporte
  - UI_AGENT               : enviar posição durante a viagem e métricas no fim
"""

import random
import asyncio
import json
import uuid

from spade.agent import Agent
from spade.behaviour import FSMBehaviour, State
from spade.message import Message

from protocol import (
    REQUEST_ROUTE, INFORM_ROUTE,
    VEHICLE_REQUEST, VEHICLE_PROPOSALS,
    ACCEPT_PROPOSAL, REJECT_PROPOSAL,
    POSITION_UPDATE, SEND_SATISFACTION,
)

# Limites da grelha (partilhados com o mapa)
MIN_X, MAX_X = 0, 31
MIN_Y, MAX_Y = 0, 31

# Estados da FSM
STATE_IDLE   = "IDLE"
STATE_DECIDE = "DECIDE"
STATE_WAIT   = "WAIT"
STATE_TRAVEL = "TRAVEL"
STATE_DONE   = "DONE"


class PassengerAgent(Agent):
    """
    Parâmetros injetados pelo CoordinatorAgent antes de start():
        self.map_agent           : JID do MapAgent
        self.vehicle_coordinator : JID do VehicleCoordinatorAgent
        self.ui_agent            : JID do SimulationAgent (UI)
    """

    # ------------------------------------------------------------------
    # Helpers de movimento (chamados pelos estados com 'behaviour=self')
    # ------------------------------------------------------------------

    async def send_position_update(self, behaviour, x, y, status="walking"):
        """Envia posição e estado atual para a interface."""
        msg = Message(to=self.ui_agent)
        msg.set_metadata("performative", POSITION_UPDATE)
        msg.body = json.dumps({
            "passenger": str(self.jid),
            "x": x,
            "y": y,
            "status": status   # "walking" | "in_taxi" | "in_uber" | "in_bus"
        })
        await behaviour.send(msg)
        print(f"[UI] {self.jid} -> ({x},{y}) | {status}")

    async def move_step_by_step(self, behaviour, sx, sy, dx, dy, vehicle_type=None):
        """Move o passageiro célula a célula, emitindo POSITION_UPDATE a cada passo."""
        status = "walking" if not vehicle_type else f"in_{vehicle_type}"
        x, y = sx, sy
        await self.send_position_update(behaviour, x, y, status)
        while x != dx:
            x += 1 if x < dx else -1
            await asyncio.sleep(0.5)
            await self.send_position_update(behaviour, x, y, status)
        while y != dy:
            y += 1 if y < dy else -1
            await asyncio.sleep(0.5)
            await self.send_position_update(behaviour, x, y, status)

    # ------------------------------------------------------------------
    # FSM
    # ------------------------------------------------------------------

    class PassengerFSM(FSMBehaviour):
        async def on_start(self):
            print(f"[PASSENGER {self.agent.jid}] FSM started")
            await asyncio.sleep(1)

    # ---- IDLE : pedir rota ao MapAgent --------------------------------

    class IdleState(State):
        async def run(self):
            print(f"[PASSENGER {self.agent.jid}] State: IDLE")
            msg = Message(to=self.agent.map_agent)
            msg.set_metadata("performative", REQUEST_ROUTE)
            msg.body = json.dumps({
                "x_origin":      self.agent.x_origin,
                "y_origin":      self.agent.y_origin,
                "x_destination": self.agent.x_dest,
                "y_destination": self.agent.y_dest,
            })
            await self.send(msg)
            self.set_next_state(STATE_DECIDE)

    # ---- DECIDE : analisar distância e decidir se vai a pé ou pede transporte

    class DecideState(State):
        async def run(self):
            print(f"[PASSENGER {self.agent.jid}] State: DECIDE")
            msg = await self.receive(timeout=5)

            if msg and msg.get_metadata("performative") == INFORM_ROUTE:
                data = json.loads(msg.body)
                self.agent.distance = data["distance"]
                print(f"[PASSENGER {self.agent.jid}] Distance: {self.agent.distance}")

                if self.agent.distance < self.agent.distance_threshold:
                    print(f"[PASSENGER {self.agent.jid}] Decision: walk (short distance)")
                    self.agent.walking = True
                    self.set_next_state(STATE_TRAVEL)
                    return

                # Pedir propostas ao coordenador de veículos
                req = Message(to=self.agent.vehicle_coordinator)
                req.set_metadata("performative", VEHICLE_REQUEST)
                req.body = json.dumps({
                    "request_id":    self.agent.request_id,
                    "x_origin":      self.agent.x_origin,
                    "y_origin":      self.agent.y_origin,
                    "x_destination": self.agent.x_dest,
                    "y_destination": self.agent.y_dest,
                })
                await self.send(req)
                self.set_next_state(STATE_WAIT)

            else:
                print(f"[PASSENGER {self.agent.jid}] No map reply — walking by default")
                self.agent.walking = True
                self.set_next_state(STATE_TRAVEL)

    # ---- WAIT : aguardar propostas agregadas do VehicleCoordinator ----

    class WaitState(State):
        async def run(self):
            print(f"[PASSENGER {self.agent.jid}] State: WAIT")
            proposals = None
            start = asyncio.get_event_loop().time()

            while asyncio.get_event_loop().time() - start < 10:
                msg = await self.receive(timeout=2)
                if msg and msg.get_metadata("performative") == VEHICLE_PROPOSALS:
                    data = json.loads(msg.body)
                    if data.get("request_id") == self.agent.request_id:
                        proposals = data.get("proposals")
                        break

            if not proposals:
                print(f"[PASSENGER {self.agent.jid}] No proposals — walking")
                self.agent.walking = True
                self.set_next_state(STATE_TRAVEL)
                return

            # Escolher melhor proposta (custo 70 % + ETA 30 %)
            best = min(proposals, key=lambda p: p["cost"] * 0.7 + p["eta"] * 0.3)
            print(f"[PASSENGER {self.agent.jid}] Best proposal: {best['vehicle']} (cost={best['cost']})")

            if best["cost"] > self.agent.cost_threshold:
                print(f"[PASSENGER {self.agent.jid}] Cost above threshold — walking")
                self.agent.walking = True
                self.set_next_state(STATE_TRAVEL)
                return

            # Aceitar/rejeitar cada proposta diretamente nos veículos
            for prop in proposals:
                reply = Message(to=prop["vehicle"])
                if prop["vehicle"] == best["vehicle"]:
                    reply.set_metadata("performative", ACCEPT_PROPOSAL)
                    self.agent.selected_vehicle = prop["vehicle"]
                    self.agent.vehicle_type     = prop["vehicle_type"]
                    self.agent.selected_cost    = prop["cost"]
                else:
                    reply.set_metadata("performative", REJECT_PROPOSAL)
                await self.send(reply)

            self.set_next_state(STATE_TRAVEL)

    # ---- TRAVEL : mover passo a passo ---------------------------------

    class TravelState(State):
        async def run(self):
            print(f"[PASSENGER {self.agent.jid}] State: TRAVEL")
            await self.agent.move_step_by_step(
                self,
                self.agent.x_origin, self.agent.y_origin,
                self.agent.x_dest,   self.agent.y_dest,
                None if self.agent.walking else self.agent.vehicle_type,
            )
            self.agent.travel_time = self.agent.distance
            self.set_next_state(STATE_DONE)

    # ---- DONE : calcular satisfação e enviar métricas -----------------

    class DoneState(State):
        async def run(self):
            print(f"[PASSENGER {self.agent.jid}] State: DONE")

            if not self.agent.walking:
                expected_time = random.randint(400, 1500)
                penalty = self.agent.travel_time - expected_time
                if self.agent.vehicle_type == "bus":
                    comfort = random.uniform(0.3, 0.5)
                elif self.agent.vehicle_type == "uber":
                    comfort = random.uniform(0.8, 1.0)
                else:
                    comfort = random.uniform(0.6, 0.8)
                satisfaction = max(0, 1 - (penalty / 1000)) * 0.7 + comfort * 0.3
            else:
                expected_time = None
                comfort       = random.uniform(0.3, 0.6)
                satisfaction  = comfort

            print(f"[PASSENGER {self.agent.jid}] Satisfaction: {satisfaction:.2f}")

            msg = Message(to=self.agent.ui_agent)
            msg.set_metadata("performative", SEND_SATISFACTION)
            msg.body = json.dumps({
                "passenger":     str(self.agent.jid),
                "expected_time": expected_time,
                "travel_time":   self.agent.travel_time,
                "comfort":       comfort,
                "satisfaction":  satisfaction,
            })
            await self.send(msg)
            self.agent.finished = True

    # ------------------------------------------------------------------
    # setup
    # ------------------------------------------------------------------

    async def setup(self):
        print(f"[PASSENGER {self.jid}] Agent started")

        # Endereços injetados pelo CoordinatorAgent (devem ser definidos antes de start())
        if not hasattr(self, "map_agent"):
            self.map_agent = "map@localhost"
        if not hasattr(self, "vehicle_coordinator"):
            self.vehicle_coordinator = "vehicle_coordinator@localhost"
        if not hasattr(self, "ui_agent"):
            self.ui_agent = "sim@localhost"

        self.request_id         = str(uuid.uuid4())
        self.distance_threshold = random.randint(1, 2)
        self.cost_threshold     = random.randint(1000, 2000)
        self.walking            = False
        self.finished           = False
        self.selected_vehicle   = None
        self.vehicle_type       = None
        self.selected_cost      = None
        self.travel_time        = 0
        self.distance           = 0

        self.x_origin = random.randint(MIN_X, MAX_X)
        self.y_origin = random.randint(MIN_Y, MAX_Y)
        self.x_dest   = random.randint(MIN_X, MAX_X)
        self.y_dest   = random.randint(MIN_Y, MAX_Y)

        print(f"[PASSENGER {self.jid}] Origin=({self.x_origin},{self.y_origin})  Dest=({self.x_dest},{self.y_dest})")
        print(f"[PASSENGER {self.jid}] dist_threshold={self.distance_threshold}  cost_threshold={self.cost_threshold}")

        fsm = self.PassengerFSM()
        fsm.add_state(STATE_IDLE,   self.IdleState(),   initial=True)
        fsm.add_state(STATE_DECIDE, self.DecideState())
        fsm.add_state(STATE_WAIT,   self.WaitState())
        fsm.add_state(STATE_TRAVEL, self.TravelState())
        fsm.add_state(STATE_DONE,   self.DoneState())

        fsm.add_transition(STATE_IDLE,   STATE_DECIDE)
        fsm.add_transition(STATE_DECIDE, STATE_WAIT)
        fsm.add_transition(STATE_DECIDE, STATE_TRAVEL)
        fsm.add_transition(STATE_WAIT,   STATE_TRAVEL)
        fsm.add_transition(STATE_TRAVEL, STATE_DONE)

        self.add_behaviour(fsm)
